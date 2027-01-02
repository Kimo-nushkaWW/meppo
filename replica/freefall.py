"""Isolated self-checks used by the architect before a proposal is shown.

The module deliberately keeps all subprocesses in a temporary directory and
uses Qt's offscreen backend.  It is safe to import on either NixOS host.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import tempfile
import time
_DANGEROUS = re.compile(r"(?:rm\s+-rf|shutdown|reboot|poweroff|mkfs|:>|удали|format)", re.I)


def _call_gemini_vision(*args, **kwargs):
    """Use computer_use's single VLM implementation without import-time coupling."""
    try:
        from .computer_use import call_gemini_vision
    except ImportError:
        from computer_use import call_gemini_vision
    return call_gemini_vision(*args, **kwargs)


def _qml_roots() -> tuple[Path, ...]:
    replica_root = Path(__file__).resolve().parent
    state_root = Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser().resolve()
    return (replica_root / "modules", replica_root, state_root / "jobs", Path(tempfile.gettempdir()) / "replica-qml-sandbox")


# Keep the public widget names stable while resolving them to the actual QML
# component files.  ``qa_widget`` is called with these names by the architect
# prompt and by the UI, so silently treating ``clock`` as ``clock.qml`` made
# four of the advertised visual checks unusable.
_WIDGET_SOURCES = {
    "chat": "CustomChat.qml",
    "clock": "ClockPanel.qml",
    "notifications": "NotificationPanel.qml",
    "launcher": "LauncherMenu.qml",
    "modules": "ModuleHub.qml",
    "power": "CustomPowermenu.qml",
    "clipboard": "Clipboard.qml",
}


def _resolve_qml_source(source: str | os.PathLike) -> Path | None:
    raw = str(source or "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    candidates = [path] if path.is_absolute() else [Path.cwd() / path]
    if "/" not in raw and "\\" not in raw:
        name = _WIDGET_SOURCES.get(raw.casefold(), raw if raw.endswith(".qml") else raw + ".qml")
        candidates.insert(0, Path(__file__).resolve().parent / "modules" / name)
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.suffix != ".qml":
            continue
        if any(resolved == root or root in resolved.parents for root in _qml_roots()):
            return resolved
    return None


def _load_theme() -> dict:
    state_root = Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser()
    try:
        data = json.loads((state_root / "colors.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _qml_capture_wrapper(source_name: str, output_name: str, theme: dict) -> str:
    theme_json = json.dumps(theme, ensure_ascii=False, separators=(",", ":"))
    background = json.dumps(str(theme.get("background", "#101218")))
    initial_properties = "{modulesModel: []}" if source_name.endswith("/ModuleHub.qml") else "{}"
    return f'''import QtQuick
import QtQuick.Window
import "modules"

Window {{
    visible: true
    width: 900
    height: 700
    color: {background}
    property var replicaTheme: {theme_json}
    Loader {{
        id: preview
        anchors.fill: parent
        Component.onCompleted: preview.setSource("{source_name}", {initial_properties})
        onLoaded: if (item && ("theme" in item)) item.theme = replicaTheme
    }}
    Timer {{
        interval: 250
        running: true
        repeat: false
        onTriggered: preview.item && preview.item.grabToImage(function(result) {{
            result.saveToFile("{output_name}")
            Qt.quit()
        }})
    }}
}}
'''


def _run_isolated(argv: list[str], cwd: str, timeout: float = 30, env: dict | None = None, cancel_event=None) -> dict:
    isolated_env = os.environ.copy()
    runtime_dir = os.path.join(cwd, "runtime")
    os.makedirs(runtime_dir, mode=0o700, exist_ok=True)
    # Quickshell creates locks, IPC sockets and logs below XDG_RUNTIME_DIR.
    # Inheriting the desktop runtime directory makes an offscreen check fail
    # in containers and can also collide with the live shell instance.
    isolated_env.update({
        "TMPDIR": cwd,
        "STATE_DIR": os.path.join(cwd, "state"),
        "XDG_RUNTIME_DIR": runtime_dir,
        "QT_QPA_PLATFORM": "offscreen",
        "WAYLAND_DISPLAY": "",
    })
    if env:
        isolated_env.update({str(k): str(v) for k, v in env.items()})
    started = time.monotonic()
    try:
        proc = subprocess.Popen(
            argv, cwd=cwd, env=isolated_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        cancelled = False
        timed_out = False
        stdout = stderr = ""
        deadline = time.monotonic() + timeout
        while True:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            try:
                stdout, stderr = proc.communicate(timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
        if cancelled or timed_out:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = proc.communicate(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                stdout, stderr = proc.communicate()
        return {
            "argv": argv, "returncode": -1 if cancelled or timed_out else proc.returncode,
            "stdout": (stdout or "")[-12000:], "stderr": (stderr or "")[-12000:],
            "timeout": timed_out, "cancelled": cancelled,
            "duration": time.monotonic() - started,
        }
    except OSError as error:
        return {"argv": argv, "returncode": -1, "stdout": "", "stderr": str(error), "timeout": False, "cancelled": False, "duration": time.monotonic() - started}


def sandbox_qml(source: str | os.PathLike, cancel_event=None) -> dict:
    """Lint and render a QML file offscreen, returning logs and an audit."""
    path = _resolve_qml_source(source)
    if path is None:
        return {"ok": False, "error": "QML-файл не найден"}
    if cancel_event is not None and cancel_event.is_set():
        return {"ok": False, "cancelled": True}
    with tempfile.TemporaryDirectory(prefix="replica-sandbox-") as workdir:
        work_root = Path(workdir)
        modules_copy = work_root / "modules"
        source_modules = Path(__file__).resolve().parent / "modules"
        shutil.copytree(source_modules, modules_copy)
        if source_modules == path.parent or source_modules in path.parents:
            copied = modules_copy / path.relative_to(source_modules)
        else:
            # Candidate Custom*.qml files are staged in the state/jobs area.
            # Put the candidate beside the real components in the sandbox so
            # relative QML type resolution (ChatButton, ChatToolButton, …)
            # behaves exactly as it does in the live modules directory.
            copied = modules_copy / path.name
            copied.write_bytes(path.read_bytes())
        screenshot = Path(workdir) / "screenshot.png"
        wrapper = Path(workdir) / "capture.qml"
        source_name = str(copied.relative_to(work_root)).replace(os.sep, "/")
        wrapper.write_text(_qml_capture_wrapper(source_name, screenshot.name, _load_theme()), encoding="utf-8")
        qml_dirs = [str(modules_copy)]
        for d in os.environ.get("QML_IMPORT_PATH", "").split(":"):
            if d and d not in qml_dirs and os.path.isdir(d):
                qml_dirs.append(d)
        qs_bin = shutil.which("quickshell")
        if qs_bin:
            try:
                for m in re.findall(rb"/nix/store/[a-zA-Z0-9._+-]+/lib/qt-6/qml", Path(qs_bin).read_bytes()):
                    d = m.decode("utf-8", errors="ignore")
                    if d not in qml_dirs and os.path.isdir(d):
                        qml_dirs.append(d)
            except OSError:
                pass
        lint_cmd = ["qmllint"]
        for d in qml_dirs:
            lint_cmd.extend(["-I", d])
        lint_cmd.append(str(copied))
        lint = _run_isolated(lint_cmd, workdir, timeout=20, env={"QML_IMPORT_PATH": ":".join(qml_dirs)}, cancel_event=cancel_event)
        render = _run_isolated(
            ["quickshell", "--path", str(wrapper)], workdir, timeout=12,
            env={"QML_IMPORT_PATH": ":".join(qml_dirs)}, cancel_event=cancel_event,
        )
        vision = "Визуальный аудит пропущен: offscreen QML не создал PNG."
        try:
            if screenshot.is_file():
                import base64
                vision_txt, vision_err = _call_gemini_vision("Проверь PNG интерфейса на обрезание, перекрытия и контраст.", [base64.b64encode(screenshot.read_bytes()).decode()], max_tokens=512, cancel_event=cancel_event)
                vision = vision_txt or f"Визуальный аудит: {vision_err}"
        except Exception as error:
            vision = f"Визуальный аудит недоступен: {error}"
        preview_dir = Path(os.environ.get("REPLICA_PREVIEW_DIR") or (Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser() / "preview_cache"))
        preview_path = ""
        if screenshot.is_file():
            try:
                preview_dir.mkdir(parents=True, exist_ok=True)
                preview_file = preview_dir / f"qml-{time.time_ns()}.png"
                shutil.copy2(screenshot, preview_file)
                preview_path = str(preview_file)
                cached = sorted(preview_dir.glob("qml-*.png"), key=lambda item: item.stat().st_mtime, reverse=True)
                for stale in cached[20:]:
                    stale.unlink(missing_ok=True)
            except OSError:
                # A QA run must still return lint/render data on a read-only
                # host.  The temporary screenshot is intentionally discarded
                # with the sandbox when no preview cache is writable.
                preview_path = ""
        return {"ok": lint["returncode"] == 0 and not lint["timeout"] and render["returncode"] in (0, -15), "lint": lint, "render": render, "vision": vision, "screenshot": preview_path}


def run_task(goal: str, live: bool = False, cancel_event=None, command: list[str] | None = None) -> dict:
    """Run a code or script task in a disposable environment.

    ``live`` only changes the report label; it never grants access to the host.
    """
    if cancel_event is not None and cancel_event.is_set():
        return {"ok": False, "cancelled": True}
    if _DANGEROUS.search(goal or ""):
        return {"ok": False, "error": "Опасное действие требует отдельного подтверждения."}
    if command is not None and (not isinstance(command, list) or not command or not all(isinstance(part, str) and part for part in command)):
        return {"ok": False, "error": "command должен быть непустым массивом строк."}
    argv = command or ["sh", "-lc", "printf '%s\\n' sandbox-task"]
    with tempfile.TemporaryDirectory(prefix="replica-task-") as workdir:
        result = _run_isolated(argv, workdir, timeout=60, cancel_event=cancel_event)
        result.update({"ok": result["returncode"] == 0 and not result["timeout"], "goal": goal, "live": bool(live), "sandbox": workdir})
        return result



def sandbox_qml_content(rel_name: str, content: str, cancel_event=None) -> dict:
    """Render candidate QML content offscreen before staging it on disk."""
    state_root = Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser().resolve()
    jobs_dir = state_root / "jobs"
    try:
        jobs_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        jobs_dir = Path(tempfile.gettempdir()) / "replica-qml-sandbox"
        jobs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(rel_name or "Candidate").stem) or "Candidate"
    try:
        tmp = tempfile.NamedTemporaryFile(dir=jobs_dir, prefix=f"{safe_stem}_", suffix=".qml", mode="w", encoding="utf-8", delete=False)
    except OSError:
        jobs_dir = Path(tempfile.gettempdir()) / "replica-qml-sandbox"
        jobs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = tempfile.NamedTemporaryFile(dir=jobs_dir, prefix=f"{safe_stem}_", suffix=".qml", mode="w", encoding="utf-8", delete=False)
    with tmp:
        tmp_path = Path(tmp.name)
        tmp.write(content)
    try:
        return sandbox_qml(tmp_path, cancel_event=cancel_event)
    finally:
        tmp_path.unlink(missing_ok=True)


def qa_widget(widget_id: str, cancel_event=None) -> dict:
    candidate = _resolve_qml_source(widget_id)
    if candidate is None:
        return {"ok": False, "error": "Разрешён только существующий .qml в replica/modules или scratch задачи."}
    return sandbox_qml(candidate, cancel_event)


def nix_eval_hosts(flake: str = ".") -> dict:
    results = {}
    for host in ("sicily", "ninkear"):
        results[host] = _run_isolated(["nix", "eval", f"{flake}#nixosConfigurations.{host}.config.system.build.toplevel", "--raw"], os.getcwd(), timeout=60)
    return results


if __name__ == "__main__":
    print(json.dumps(run_task("self-check"), ensure_ascii=False, indent=2))
