#!/usr/bin/env python3
"""Resident JSON-lines runtime for Replica's voice and agent engine."""

import atexit
import json
import re
import logging
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import time
import threading

from context_broker import ContextBroker
from system_observer import SystemObserver
from tts_engine import TTSEngine
import voice_worker


VALID_STATES = {"idle", "listening", "processing", "thinking_hard", "speaking", "awaiting_confirmation", "cancelling", "error"}
MAX_COMMAND_BYTES = 65_536
MAX_CLIENTS = 16


def default_socket_path() -> Path:
    configured = os.environ.get("REPLICA_RUNTIME_SOCKET")
    if configured:
        return Path(configured).expanduser()
    state_directory = os.environ.get("REPLICA_STATE_DIR")
    if state_directory:
        return Path(state_directory).expanduser() / "runtime.sock"
    state_home = Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state").expanduser()
    return state_home / "replica" / "runtime.sock"


class ReplicaRuntime:
    def __init__(self, socket_path: Path):
        self.socket_path = socket_path
        self.clients: set[socket.socket] = set()
        self.clients_lock = threading.Lock()
        self.send_lock = threading.Lock()
        self.command_lock = threading.Lock()
        self.request_thread: threading.Thread | None = None
        self.cancel_event = threading.Event()
        voice_worker.set_cancel_event(self.cancel_event)
        self.state = "idle"
        self.awaiting_confirmation = False
        self.context_label = ""
        self.active_request_id: str | None = None
        self.listener: socket.socket | None = None
        self.running = True
        self.context_broker = ContextBroker()
        self.capability_broker = voice_worker.capability_broker
        self.tts_enabled = True
        self.text_mode_active = False
        self.active_job_id: str | None = None
        self.active_thread_id = "default"
        self.active_model = os.environ.get("REPLICA_GEMINI_MODEL", "Auto")
        self.active_mode = "Chat"
        self.models = self._model_catalog()
        self.modes = ["Chat", "Code", "Plan", "Review", "Computer Use"]
        self.tts = TTSEngine(self._on_speaking_change)
        self.observer = SystemObserver(
            on_event=self._on_observer_event,
            state_provider=lambda: self.state,
        )

    def payload(self, event: str, request_id: str | None = None, **data) -> dict:
        next_state = data.pop("state", None)
        if next_state is not None:
            if next_state in VALID_STATES:
                self.state = next_state
            else:
                data["debug"] = {"invalid_state": next_state}

        payload = {
            "event": event,
            "state": self.state,
            "request_id": request_id if request_id is not None else self.active_request_id,
            "level": None,
            "result": None,
            "error": None,
            "debug": None,
            "awaiting_confirmation": self.awaiting_confirmation,
            "context_label": self.context_label,
        }
        if event == "level":
            payload["level"] = data.get("value")
        elif event == "result":
            payload["result"] = data
        elif event == "error":
            payload["error"] = data.get("error") or data.get("message") or "Unknown runtime error"
        elif event == "debug":
            payload["debug"] = data

        payload.update(data)
        if event in {"state", "result"}:
            payload.setdefault("models", getattr(self, "models", ["gemini-4-helium", "gemini-3-flash-preview", "gemini-3.1-flash-lite"]))
            payload.setdefault("modes", getattr(self, "modes", ["Chat", "Code", "Plan", "Review", "Computer Use"]))
            payload.setdefault("active_model", getattr(self, "active_model", "Auto"))
            payload.setdefault("active_mode", getattr(self, "active_mode", "Chat"))
        return payload

    @staticmethod
    def _model_catalog() -> list[str]:
        raw = os.environ.get("REPLICA_GEMINI_MODELS", "")
        values = [item.strip() for item in raw.split(",") if item.strip()]
        return list(dict.fromkeys(values or ["gemini-4-helium", "gemini-3-flash-preview", "gemini-3.1-flash-lite"]))

    @staticmethod
    def _attachment_dir() -> Path:
        state = Path(os.environ.get("REPLICA_STATE_DIR") or Path("~/.local/state/replica").expanduser())
        target = state / "chat_attachments"
        target.mkdir(parents=True, exist_ok=True, mode=0o700)
        return target

    def _capture_attachment(self, kind: str) -> dict:
        target = self._attachment_dir() / f"capture-{time.time_ns()}-{os.getpid()}.png"
        if kind == "clipboard":
            command = ["wl-paste", "--type", "image/png"]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5, check=True)
            target.write_bytes(result.stdout)
        else:
            grim = "grim"
            if kind == "area":
                geometry = subprocess.run(["slurp", "-f", "%x %y %w %h"], capture_output=True, text=True, timeout=30, check=True).stdout.strip()
                x, y, width, height = geometry.split()
                subprocess.run([grim, "-g", f"{x},{y} {width}x{height}", str(target)], check=True, timeout=10)
            else:
                subprocess.run([grim, str(target)], check=True, timeout=10)
        data = target.read_bytes()
        if not data or len(data) > 16 * 1024 * 1024:
            target.unlink(missing_ok=True)
            raise RuntimeError("Image attachment is empty or too large")
        return {"path": str(target), "name": target.name, "mime": "image/png", "size": len(data), "preview": "file://" + str(target)}

    def send(self, client: socket.socket, payload: dict) -> bool:
        try:
            encoded = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            with self.send_lock:
                # Disconnect a stalled reader before it can hold up audio or cancellation.
                view = memoryview(encoded)
                while view:
                    sent = client.send(view, socket.MSG_DONTWAIT | socket.MSG_NOSIGNAL)
                    if sent <= 0:
                        return False
                    view = view[sent:]
            return True
        except OSError:
            return False

    def publish(self, event: str, request_id: str | None = None, **data) -> None:
        payload = self.payload(event, request_id, **data)
        with self.clients_lock:
            clients = list(self.clients)
        failed = [client for client in clients if not self.send(client, payload)]
        if failed:
            with self.clients_lock:
                for client in failed:
                    self.clients.discard(client)
                    try:
                        client.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    client.close()

    def voice_event(self, event: str, **data) -> None:
        if self.cancel_event.is_set():
            return
        data.setdefault("thread_id", self.active_thread_id)
        if event == "context":
            self.context_label = str(data.get("label") or "")
        elif event == "confirmation_required":
            self.awaiting_confirmation = bool(data.get("awaiting_confirmation"))
        if event == "state" and data.get("state") == "idle":
            data["state"] = self.resting_state()
        if event == "result":
            if data.get("intent") == "tts":
                self.set_tts_enabled(bool(data.get("enabled")), data.get("text"))
            elif data.get("intent") == "loopback_mic":
                raw_enabled = data.get("enabled")
                enabled = (not getattr(self.tts, "use_loopback", False)) if raw_enabled is None else bool(raw_enabled)
                ok = self.tts.set_loopback_enabled(enabled)
                if ok:
                    default_text = "Виртуальный микрофон включён." if enabled else "Виртуальный микрофон выключен."
                    text = default_text if raw_enabled is None else (data.get("text") or default_text)
                else:
                    text = "Не удалось переключить виртуальный микрофон."
                self.publish("result", text=text, intent="reply")
                if self.tts_enabled and not getattr(self, "text_mode_active", False) and isinstance(text, str):
                    self.tts.speak(text)
                return
            elif data.get("intent") == "observer_status":
                text = self.observer.status_report()
                self.publish("result", text=text, intent="reply", observer="status")
                if self.tts_enabled:
                    self.tts.speak(text)
                return
            elif data.get("intent") == "observer_quiet":
                enabled = bool(data.get("enabled", True))
                self.observer.set_quiet_mode(enabled)
                text = "Тихий режим включён." if enabled else "Тихий режим выключен."
                self.publish("result", text=text, intent="reply", observer="quiet_mode")
                if self.tts_enabled:
                    self.tts.speak(text)
                return
            else:
                if self.cancel_event.is_set():
                    return
                executed, error = self.capability_broker.execute(data)
                if not executed:
                    self.publish("error", error=f"Не удалось выполнить действие: {error}")
                    self.tts.play_signal("error")
                    return
                text = data.get("text")
                if not (self.tts_enabled and not getattr(self, "text_mode_active", False) and isinstance(text, str) and self.tts.speak(text)):
                    self.tts.play_signal("accepted")
        if event == "progress":
            self.publish("progress", **data)
            return
        if event == "job":
            if data.get("state") in {"done", "error", "cancelled"} and data.get("job_id") == getattr(self, "active_job_id", None):
                self.active_job_id = None
            self.publish("job", **data)
            return
        if event == "error":
            self.tts.play_signal("error")
            self.publish("state", state="error")
        self.publish(event, **data)

    def resting_state(self) -> str:
        if self.tts.is_active():
            return "speaking"
        return "awaiting_confirmation" if self.awaiting_confirmation else "idle"

    def _on_speaking_change(self, speaking: bool) -> None:
        if self.state in {"idle", "awaiting_confirmation", "speaking"}:
            self.publish("state", state=self.resting_state())

    def _on_observer_event(self, event: dict) -> None:
        text = event.get("text")
        self.publish("proactive", **event)
        if self.tts_enabled and self.state == "idle" and isinstance(text, str):
            self.tts.speak(text)

    def set_tts_enabled(self, enabled: bool, text: object = None) -> None:
        self.tts_enabled = enabled
        if not enabled:
            self.tts.stop_speaking()
        self.publish("debug", tts_enabled=enabled)
        if enabled and isinstance(text, str):
            self.tts.speak(text)

    def report_error(self, request_id: str | None, message: str, **debug) -> None:
        self.publish("error", request_id, error=message, debug=debug or None)

    def start_recording(self, request_id: str | None) -> None:
        self.start_request(request_id)

    def start_request(self, request_id: str | None, text: str | None = None, selected_quote: str = "", thread_id: str = "default", thread_context: list | None = None, attachments: list | None = None, model: str = "Auto", mode: str = "Chat") -> None:
        with self.command_lock:
            if self.request_thread and self.request_thread.is_alive():
                self.report_error(request_id, "Runtime is busy", current_state=self.state)
                return
            self.tts.stop_speaking()
            self.cancel_event.clear()
            self.active_request_id = request_id
            self.active_thread_id = str(thread_id or "default")
            self.text_mode_active = text is not None
            self.context_label = ""
            voice_worker.is_recording = text is None
            if text is None:
                self.tts.play_signal("listening")
            self.publish("state", request_id, state="listening" if text is None else "processing")
            self.request_thread = threading.Thread(
                target=self._run_recording,
                args=(request_id, text, selected_quote, thread_id, thread_context, attachments or [], model, mode),
                name="replica-request",
                daemon=True,
            )
            self.request_thread.start()

    def try_fast_busy_request(self, request_id: str, text: str, selected_quote: str = "", thread_id: str = "default", thread_context: list | None = None, attachments: list | None = None, model: str = "Auto", mode: str = "Chat") -> bool:
        """Run a deterministic fast route while a cloud request is still active."""
        if selected_quote or attachments:
            return False
        voice_worker.activate_thread(thread_id, thread_context)
        result = voice_worker.parse_deterministic_fast_intent(text)
        if not result:
            return False
        self.voice_event("result", request_id=request_id, **result)
        return True

    def _run_recording(self, my_request_id: str | None, text: str | None = None, selected_quote: str = "", thread_id: str = "default", thread_context: list | None = None, attachments: list | None = None, model: str = "Auto", mode: str = "Chat") -> None:
        try:
            voice_worker.activate_thread(thread_id, thread_context)
            if text is None:
                voice_worker.listen_and_transcribe()
            else:
                voice_worker.handle_user_text(text, selected_quote=selected_quote, attachments=attachments or [], model=model, mode=mode)
            voice_worker.persist_active_thread()
        except Exception as error:
            self.voice_event("error", message=str(error))
        finally:
            with self.command_lock:
                if self.active_request_id == my_request_id:
                    if self.cancel_event.is_set():
                        voice_worker.pending_item = None
                        voice_worker.reset_interview()
                        self.awaiting_confirmation = False
                    self.active_request_id = None
                    self.text_mode_active = False
                    self.publish("state", my_request_id, state=self.resting_state())
                self.request_thread = None

    def handle_command(self, command: dict) -> None:
        request_id = command.get("id")
        cmd = command.get("cmd")
        if not isinstance(request_id, str) or not request_id:
            self.report_error(None, "Command requires a non-empty string id")
            return
        if not isinstance(cmd, str) or cmd not in {
            "start", "stop", "cancel", "llm_on", "llm_off", "tts_on", "tts_off",
            "status", "quiet_on", "quiet_off", "ping", "text_input", "job_hint", "job_status", "job_cancel", "job_pause", "job_resume", "approve_patch", "confirm_action", "delete_thread",
            "clipboard_image", "screenshot", "screenshot_area", "wake",
        }:
            self.report_error(request_id, "Unknown command", cmd=cmd)
            return

        if cmd == "start":
            self.start_recording(request_id)
        elif cmd == "stop":
            voice_worker.stop_current_recording()
            self.publish("debug", request_id, command=cmd, accepted=True)
        elif cmd == "cancel":
            with self.command_lock:
                busy_chat = self.request_thread is not None and self.request_thread.is_alive()
                voice_worker.cancel_current_request()
                if not busy_chat and getattr(self, "active_job_id", None):
                    voice_worker.cancel_background_job(self.active_job_id)
                    self.active_job_id = None
                self.tts.stop_speaking()
                self.awaiting_confirmation = False
                self.context_label = ""
                busy = self.request_thread is not None
                self.publish("state", request_id, state="cancelling" if busy else "idle")
                self.publish("result", request_id, intent="reply", text="Запрос отменён")
        elif cmd == "job_hint":
            job_id = str(command.get("job_id") or "")
            hint = str(command.get("hint") or command.get("text") or "")
            ok = voice_worker.append_job_hint(job_id, hint)
            self.publish("result", request_id, intent="reply", text="Корректировка добавлена." if ok else "Не удалось добавить корректировку.", job_id=job_id)
        elif cmd == "job_cancel":
            job_id = str(command.get("job_id") or "")
            ok = voice_worker.cancel_background_job(job_id)
            self.publish("result", request_id, intent="reply", text="Отмена задачи запрошена." if ok else "Задача не найдена.", job_id=job_id)
        elif cmd in {"job_pause", "job_resume"}:
            job_id = str(command.get("job_id") or "")
            fn = voice_worker.pause_background_job if cmd == "job_pause" else voice_worker.resume_background_job
            ok = fn(job_id)
            self.publish("result", request_id, intent="reply", text=("Task paused." if cmd == "job_pause" else "Task resumed.") if ok else "Task not found.", job_id=job_id)
        elif cmd == "approve_patch":
            files = command.get("files") if isinstance(command.get("files"), list) else []
            ok = voice_worker.select_pending_changes(files)
            self.publish("debug", request_id, stage="approve_patch", ok=ok, text="Patch selection saved." if ok else "No pending patch.")
        elif cmd == "confirm_action":
            approved = bool(command.get("approved", True))
            files = command.get("files") if isinstance(command.get("files"), list) else []
            self.publish("confirmation_required", request_id, awaiting_confirmation=False)
            def _run_confirm() -> None:
                ok, msg_text = voice_worker.resolve_pending_confirmation(approved, files)
                self.publish("debug", request_id, stage="confirm_action", ok=ok, approved=approved, text=msg_text)
            threading.Thread(target=_run_confirm, daemon=True).start()
        elif cmd == "delete_thread":
            tid = str(command.get("thread_id") or "")
            ok = voice_worker.delete_thread_memory(tid)
            self.publish("debug", request_id, stage="delete_thread", ok=ok, thread_id=tid)
        elif cmd == "job_status":
            jobs = voice_worker.list_background_jobs()[:8]
            self.publish("result", request_id, intent="reply", text=json.dumps(jobs, ensure_ascii=False), jobs=jobs)
        elif cmd in {"clipboard_image", "screenshot", "screenshot_area"}:
            try:
                kind = "clipboard" if cmd == "clipboard_image" else ("area" if cmd == "screenshot_area" else "screen")
                self.publish("result", request_id, intent="attachment", attachment=self._capture_attachment(kind))
            except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as error:
                if cmd == "clipboard_image":
                    self.publish("debug", request_id, attachment_error=str(error))
                else:
                    self.report_error(request_id, f"Could not capture image: {error}")
        elif cmd == "llm_on":
            voice_worker.llm_enabled = True
            self.publish("debug", request_id, command=cmd, accepted=True)
        elif cmd == "llm_off":
            voice_worker.llm_enabled = False
            self.publish("debug", request_id, command=cmd, accepted=True)
        elif cmd in {"tts_on", "tts_off"}:
            self.set_tts_enabled(cmd == "tts_on")
            self.publish("debug", request_id, command=cmd, accepted=True)
        elif cmd == "status":
            text = self.observer.status_report()
            self.publish("result", request_id, intent="reply", text=text, observer="status")
            if self.tts_enabled and self.state in {"idle", "speaking"}:
                self.tts.speak(text)
        elif cmd in {"quiet_on", "quiet_off"}:
            enabled = cmd == "quiet_on"
            self.observer.set_quiet_mode(enabled)
            text = "Тихий режим включён." if enabled else "Тихий режим выключен."
            self.publish("result", request_id, intent="reply", text=text, observer="quiet_mode")
            if self.tts_enabled and self.state in {"idle", "speaking"}:
                self.tts.speak(text)
        elif cmd == "wake":
            source = re.sub(r"[^a-zA-Z0-9_.:-]+", "_", str(command.get("source") or "external")).strip("_")[:48] or "external"
            prompt_txt = str(command.get("prompt") or command.get("text") or "").strip()
            payload_obj = command.get("payload")
            delay_sec = 0.0
            try:
                delay_sec = max(0.0, min(float(command.get("delay_sec") or 0.0), 86400.0))
            except (TypeError, ValueError):
                delay_sec = 0.0
            if not prompt_txt and payload_obj is None:
                self.report_error(request_id, "wake requires prompt or payload")
                return
            wake_body = f"[WAKE:{source}] " + (prompt_txt or "Сработал триггер события.")
            if payload_obj is not None:
                wake_body += chr(10) + "Контекст события: " + json.dumps(payload_obj, ensure_ascii=False, default=str)[:4000]

            def _trigger_wake(src=source, body=wake_body):
                now_ts = time.time()
                hist = getattr(self, "_wake_history", [])
                hist = [item for item in hist if now_ts - item[0] < 3600.0]
                last_src = max((item[0] for item in hist if item[1] == src), default=0.0)
                if now_ts - last_src < 30.0 or len(hist) >= 15:
                    return
                hist.append((now_ts, src))
                self._wake_history = hist
                voice_worker.start_background_job(body, "", attachments=[], model=getattr(self, "active_model", "Auto") or "Auto", mode="Chat")

            if delay_sec > 0.0:
                t = threading.Timer(delay_sec, _trigger_wake)
                t.daemon = True
                t.start()
                self.publish("result", request_id, intent="reply", text=f"Будильник wake ({source}) поставлен на {delay_sec:.0f}с.")
            else:
                _trigger_wake()
                self.publish("result", request_id, intent="reply", text=f"Фоновое пробуждение wake ({source}) запущено.")
        elif cmd == "text_input":
            text = command.get("text")
            if not isinstance(text, str) or not text.strip():
                self.report_error(request_id, "text_input requires non-empty text")
                return
            selected_quote = str(command.get("selected_quote") or "")
            thread_id = str(command.get("thread_id") or "default")
            thread_context = command.get("thread_context") if isinstance(command.get("thread_context"), list) else None
            attachments = command.get("attachments") if isinstance(command.get("attachments"), list) else []
            model = str(command.get("model") or getattr(self, "active_model", "Auto") or "Auto")
            mode = str(command.get("mode") or getattr(self, "active_mode", "Chat") or "Chat")
            self.active_model = model
            self.active_mode = mode
            self.active_thread_id = thread_id
            background = False if voice_worker.pending_item is not None else (bool(command.get("background")) or voice_worker.should_background(text))
            if background:
                job_id = voice_worker.start_background_job(text.strip(), selected_quote, attachments=attachments, model=model, mode=mode)
                self.active_job_id = job_id
                self.publish("result", request_id, intent="reply", text=f"Запустила фоновую задачу {job_id}. Можно продолжать чат.", job_id=job_id)
                return
            with self.command_lock:
                busy = self.request_thread is not None and self.request_thread.is_alive()
            if busy and self.try_fast_busy_request(request_id, text.strip(), selected_quote, thread_id, thread_context, attachments, model, mode):
                return
            self.start_request(request_id, text.strip(), selected_quote, thread_id, thread_context, attachments, model, mode)
        else:
            self.publish("result", request_id, pong=True)

    def handle_client(self, client: socket.socket) -> None:
        with self.clients_lock:
            if len(self.clients) >= MAX_CLIENTS or not self.send(client, self.payload("state")):
                client.close()
                return
            self.clients.add(client)
        try:
            with client.makefile("rb") as stream:
                while True:
                    line = stream.readline(MAX_COMMAND_BYTES + 1)
                    if not line:
                        break
                    if len(line) > MAX_COMMAND_BYTES:
                        self.report_error(None, f"Command exceeds {MAX_COMMAND_BYTES} bytes")
                        break
                    try:
                        command = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        self.report_error(None, "Invalid JSON command")
                        continue
                    if not isinstance(command, dict):
                        self.report_error(None, "Command must be a JSON object")
                        continue
                    self.handle_command(command)
        except OSError:
            pass
        finally:
            with self.clients_lock:
                self.clients.discard(client)
            client.close()

    def prepare_socket(self) -> None:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.socket_path.exists() or self.socket_path.is_symlink():
            if not stat.S_ISSOCK(self.socket_path.lstat().st_mode):
                raise RuntimeError(f"Refusing to replace non-socket path: {self.socket_path}")
            self.socket_path.unlink()

        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        self.listener.listen()
        self.listener.settimeout(1)

    def serve(self) -> None:
        self.prepare_socket()
        self.context_broker.start()
        self.observer.start()
        self.publish("state")
        while self.running:
            try:
                client, _ = self.listener.accept()
            except TimeoutError:
                continue
            except OSError:
                if self.running:
                    raise
                break
            threading.Thread(target=self.handle_client, args=(client,), daemon=True).start()

    def stop(self) -> None:
        if not self.running:
            return
        self.running = False
        voice_worker.cancel_current_request()
        self.observer.stop()
        self.context_broker.stop()
        if self.listener:
            self.listener.close()
        self.tts.close()
        if self.socket_path.exists() and stat.S_ISSOCK(self.socket_path.stat().st_mode):
            self.socket_path.unlink()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    runtime = ReplicaRuntime(default_socket_path())
    voice_worker.send_event = runtime.voice_event
    voice_worker.set_context_broker(runtime.context_broker)
    atexit.register(runtime.stop)

    def shutdown(_signal: int, _frame: object) -> None:
        runtime.stop()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    runtime.serve()


if __name__ == "__main__":
    main()
