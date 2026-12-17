"""Best-effort Niri and Wayland clipboard context for Replica."""

import json
import re
import subprocess
import threading
import time


class ContextBroker:
    """Keeps the focused Niri window cached and reads selections on demand."""

    def __init__(self, max_text_chars: int = 1200, restart_delay: float = 1.0):
        self.max_text_chars = max_text_chars
        self.restart_delay = restart_delay
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._event_process: subprocess.Popen | None = None
        self._window = self._empty_window()
        self._clipboard = ""
        self._primary_selection = ""
        self._updated_at = time.monotonic()
        self._context_rev = 0

    @staticmethod
    def _empty_window() -> dict:
        return {"app_id": "", "title": "", "workspace_id": None, "is_focused": False}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._watch_niri, name="replica-context", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            process = self._event_process
        if process and process.poll() is None:
            process.terminate()
        if self._thread:
            self._thread.join(timeout=1)

    def _watch_niri(self) -> None:
        while not self._stop_event.is_set():
            process = None
            try:
                self._refresh_focused_window()
                process = subprocess.Popen(
                    ["niri", "msg", "-j", "event-stream"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True, errors="replace",
                    bufsize=1,
                )
                with self._lock:
                    self._event_process = process
                assert process.stdout is not None
                for line in process.stdout:
                    if self._stop_event.is_set():
                        break
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and event.keys() & {
                        "WindowsChanged", "WindowOpenedOrChanged", "WindowClosed", "WindowFocusChanged",
                    }:
                        self._refresh_focused_window()
            except (OSError, subprocess.SubprocessError):
                pass
            finally:
                with self._lock:
                    self._event_process = None
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            self._stop_event.wait(self.restart_delay)

    def _refresh_focused_window(self) -> None:
        try:
            result = subprocess.run(
                ["niri", "msg", "-j", "focused-window"],
                capture_output=True,
                text=True, errors="replace",
                timeout=1,
                check=True,
            )
            focused = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            focused = None

        window = self._empty_window()
        if isinstance(focused, dict):
            window.update(
                app_id=str(focused.get("app_id") or ""),
                title=str(focused.get("title") or ""),
                workspace_id=focused.get("workspace_id"),
                is_focused=True,
            )
        with self._lock:
            if window != self._window:
                self._window = window
                self._updated_at = time.monotonic()
                self._context_rev += 1

    def _read_selections(self) -> tuple[str, str]:
        commands = {
            "clipboard": ["wl-paste", "--type", "text", "--no-newline"],
            "primary": ["wl-paste", "--primary", "--type", "text", "--no-newline"],
        }
        processes = {}
        for name, command in commands.items():
            try:
                processes[name] = subprocess.Popen(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True, errors="replace",
                )
            except OSError:
                continue

        values = {"clipboard": "", "primary": ""}
        deadline = time.monotonic() + 0.3
        for name, process in processes.items():
            try:
                stdout, _ = process.communicate(timeout=max(0.01, deadline - time.monotonic()))
                if process.returncode == 0:
                    values[name] = self._truncate(stdout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
        return values["clipboard"], values["primary"]

    def _truncate(self, value: str) -> str:
        value = value.rstrip("\n")
        if len(value) <= self.max_text_chars:
            return value
        return value[: self.max_text_chars - 1] + "..."

    @staticmethod
    def request_needs_selection(request_text: str) -> bool:
        """Return whether the request explicitly refers to visible or copied text."""
        normalized = " ".join(re.sub(r"[^\w\s]", " ", request_text.lower()).split())
        if re.search(r"\b(?:выделенн\w*|буфер\w*|скопированн\w*|clipboard|selection)\b", normalized):
            return True
        return bool(re.search(r"\b(?:перевед\w*|объясн\w*|поясн\w*)\s+(?:это|этот текст|эту ошибку)\b", normalized))

    def get_context_snapshot(self, include_clipboard: bool = False, request_text: str = "") -> dict:
        """Return cached window data and, when requested, current Wayland selections."""
        include_selections = include_clipboard and self.request_needs_selection(request_text)
        if include_selections:
            clipboard, primary_selection = self._read_selections()
            with self._lock:
                if (clipboard, primary_selection) != (self._clipboard, self._primary_selection):
                    self._clipboard = clipboard
                    self._primary_selection = primary_selection
                    self._updated_at = time.monotonic()
                    self._context_rev += 1

        with self._lock:
            return {
                "window": dict(self._window),
                "clipboard": clipboard if include_selections else "",
                "primary_selection": primary_selection if include_selections else "",
                "context_rev": self._context_rev,
                "age_sec": round(max(0.0, time.monotonic() - self._updated_at), 3),
            }
