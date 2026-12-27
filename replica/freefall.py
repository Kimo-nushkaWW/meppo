"""Isolated self-checks used by the architect before a proposal is shown.

The module deliberately keeps all subprocesses in a temporary directory and
uses Qt's offscreen backend.  It is safe to import on either NixOS host.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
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
    return (replica_root / "modules", replica_root, state_root / "jobs")


def _resolve_qml_source(source: str | os.PathLike) -> Path | None:
    raw = str(source or "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    candidates = [path] if path.is_absolute() else [Path.cwd() / path]
    if "/" not in raw and "\\" not in raw:
        name = "CustomChat.qml" if raw == "chat" else (raw if raw.endswith(".qml") else raw + ".qml")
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
    return f'''import QtQuick
import QtQuick.Window

Window {{
    visible: true
    width: 900
    height: 700
    color: {background}
    property var replicaTheme: {theme_json}
    Loader {{
        id: preview
        anchors.fill: parent
        source: "{source_name}"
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


def _run_isolated(argv: list[str], cwd: str, timeout: float = 30, env: dict | None = None) -> dict:
    isolated_env = os.environ.copy()
    isolated_env.update({"TMPDIR": cwd, "STATE_DIR": os.path.join(cwd, "state"), "QT_QPA_PLATFORM": "offscreen"})
    if env:
        isolated_env.update({str(k): str(v) for k, v in env.items()})
    started = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=cwd, env=isolated_env, capture_output=True, text=True, timeout=timeout)
        return {"argv": argv, "returncode": proc.returncode, "stdout": proc.stdout[-12000:], "stderr": proc.stderr[-12000:], "timeout": False, "duration": time.monotonic() - started}
    except subprocess.TimeoutExpired as error:
        return {"argv": argv, "returncode": -1, "stdout": str(error.stdout or "")[-12000:], "stderr": str(error.stderr or "")[-12000:], "timeout": True, "duration": time.monotonic() - started}
    except OSError as error:
        return {"argv": argv, "returncode": -1, "stdout": "", "stderr": str(error), "timeout": False, "duration": time.monotonic() - started}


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
            copied = work_root / "target" / path.name
            copied.parent.mkdir(parents=True, exist_ok=True)
            copied.write_bytes(path.read_bytes())
        screenshot = Path(workdir) / "screenshot.png"
        wrapper = Path(workdir) / "capture.qml"
        source_name = str(copied.relative_to(work_root)).replace(os.sep, "/")
        wrapper.write_text(_qml_capture_wrapper(source_name, screenshot.name, _load_theme()), encoding="utf-8")
        lint = _run_isolated(["qmllint", str(copied)], workdir, timeout=20)
        render = _run_isolated(
            ["quickshell", "--path", str(wrapper)], workdir, timeout=12,
            env={"QML2_IMPORT_PATH": str(modules_copy)},
        )
        vision = "Визуальный аудит пропущен: offscreen QML не создал PNG."
        try:
            if screenshot.is_file():
                import base64
                vision_txt, vision_err = _call_gemini_vision("Проверь PNG интерфейса на обрезание, перекрытия и контраст.", [base64.b64encode(screenshot.read_bytes()).decode()], max_tokens=512, cancel_event=cancel_event)
                vision = vision_txt or f"Визуальный аудит: {vision_err}"
        except Exception as error:
            vision = f"Визуальный аудит недоступен: {error}"
        return {"ok": lint["returncode"] == 0 and not lint["timeout"] and render["returncode"] in (0, -15), "lint": lint, "render": render, "vision": vision, "screenshot": str(screenshot) if screenshot.exists() else ""}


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
        result = _run_isolated(argv, workdir, timeout=60)
        result.update({"ok": result["returncode"] == 0 and not result["timeout"], "goal": goal, "live": bool(live), "sandbox": workdir})
        return result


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
