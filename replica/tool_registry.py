"""Persistent, confirmation-gated tools created by Replica itself.

Tools use a tiny JSON-in/JSON-out contract and run one-shot with a timeout.  The
registry is deliberately separate from fast voice plugins: plugins recognize
phrases, while tools perform reusable architect operations.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time


NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,48}$")
LANGUAGES = {"python", "go", "shell"}
MAX_CODE_BYTES = 240_000
MAX_OUTPUT = 120_000
DEFAULT_TIMEOUT = 10.0


def _state_dir() -> Path:
    return Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser().resolve()


def _tools_dir() -> Path:
    path = _state_dir() / "tools"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def _catalog_path() -> Path:
    return _state_dir() / "tools.json"


def _read_catalog() -> list[dict]:
    try:
        data = json.loads(_catalog_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict) and NAME_RE.fullmatch(str(item.get("name", "")))] if isinstance(data, list) else []


def _write_catalog(entries: list[dict]) -> None:
    target = _catalog_path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = (json.dumps(entries, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=target.parent, mode="wb", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, target)
    os.chmod(target, 0o600)


def tool_fingerprint(name: str, language: str, code: str) -> str:
    return hashlib.sha256(f"{name}\0{language}\0{code}".encode("utf-8")).hexdigest()


def _validate_definition(name: str, language: str, code: str) -> str:
    if not NAME_RE.fullmatch(str(name or "")):
        return "Имя инструмента должно быть lower_snake_case длиной 3–49 символов."
    if language not in LANGUAGES:
        return "Поддерживаются языки python, go и shell."
    if not isinstance(code, str) or not code.strip():
        return "Код инструмента пуст."
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return "Код инструмента превышает 240 KiB."
    if language == "python":
        try:
            compile(code, f"{name}.py", "exec")
        except SyntaxError as error:
            return f"Ошибка синтаксиса Python: {error}"
        if not re.search(r"\bdef\s+(?:run|handle)\s*\(", code):
            return "Python-инструмент должен определить run(request) или handle(request)."
    elif language == "go":
        if "package main" not in code or not re.search(r"\bfunc\s+main\s*\(", code):
            return "Go-инструмент должен содержать package main и func main()."
    return ""


def _run_process(argv: list[str], payload: dict, cwd: Path, timeout: float) -> dict:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "HOME": os.path.expanduser("~"),
        "TMPDIR": str(cwd),
    }
    started = time.monotonic()
    try:
        process = subprocess.Popen(
            argv, cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        return {"ok": False, "returncode": None, "error": str(error), "duration_ms": round((time.monotonic() - started) * 1000)}
    try:
        stdout, stderr = process.communicate(
            json.dumps(payload, ensure_ascii=False)[:64 * 1024], timeout=max(1.0, min(float(timeout), 60.0)),
        )
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            stdout, stderr = process.communicate(timeout=0.5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            stdout, stderr = process.communicate()
        return {"ok": False, "timeout": True, "returncode": -1, "stdout": stdout[-MAX_OUTPUT:], "stderr": stderr[-MAX_OUTPUT:], "duration_ms": round((time.monotonic() - started) * 1000)}
    output = (stdout or "").strip()
    try:
        parsed = json.loads(output) if output else {}
    except json.JSONDecodeError as error:
        parsed = {"ok": False, "error": f"Инструмент вернул невалидный JSON: {error}", "stdout": output[-4000:]}
    if not isinstance(parsed, dict):
        parsed = {"result": parsed}
    parsed.setdefault("ok", process.returncode == 0)
    parsed["returncode"] = process.returncode
    parsed["stderr"] = (stderr or "")[-MAX_OUTPUT:]
    parsed["duration_ms"] = round((time.monotonic() - started) * 1000)
    return parsed


def sandbox_tool(name: str, language: str, code: str, payload: dict | None = None, timeout: float = DEFAULT_TIMEOUT) -> dict:
    error = _validate_definition(name, language, code)
    if error:
        return {"ok": False, "error": error, "fingerprint": tool_fingerprint(str(name), str(language), str(code))}
    with tempfile.TemporaryDirectory(prefix="replica-tool-sandbox-") as temporary:
        root = Path(temporary)
        source = root / (f"{name}.py" if language == "python" else f"{name}.go" if language == "go" else f"{name}.sh")
        source.write_text(code, encoding="utf-8")
        source.chmod(0o700)
        if language == "python":
            runner = Path(__file__).with_name("tool_runner.py")
            argv = [sys.executable, "-I", str(runner), str(source)]
        elif language == "go":
            argv = ["go", "run", str(source)]
        else:
            argv = ["bash", str(source)]
        result = _run_process(argv, payload or {"scenario": "self_test", "text": "Replica tool smoke test"}, root, timeout)
    result.update({"name": name, "language": language, "fingerprint": tool_fingerprint(name, language, code), "sandbox": True})
    return result


def list_tools(include_disabled: bool = False) -> list[dict]:
    entries = _read_catalog()
    return entries if include_disabled else [item for item in entries if item.get("enabled", True)]


def catalog_prompt() -> str:
    entries = list_tools()
    if not entries:
        return "\n--- МОИ ПЕРЕИСПОЛЬЗУЕМЫЕ ИНСТРУМЕНТЫ ---\nПостоянных инструментов пока нет."
    lines = ["\n--- МОИ ПЕРЕИСПОЛЬЗУЕМЫЕ ИНСТРУМЕНТЫ ---"]
    for item in entries[:40]:
        params = json.dumps(item.get("parameters") or {}, ensure_ascii=False)
        lines.append(f"- {item['name']} ({item.get('language', 'python')}): {item.get('description', '')}; параметры={params}")
    return "\n".join(lines)


def install_tool(name: str, description: str, language: str, code: str, parameters: dict | None = None, test_result: dict | None = None) -> tuple[bool, str]:
    error = _validate_definition(name, language, code)
    if error:
        return False, error
    path = _tools_dir() / (f"{name}.py" if language == "python" else f"{name}.go" if language == "go" else f"{name}.sh")
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(code)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.chmod(0o700)
        os.replace(temporary, path)
        entries = [item for item in _read_catalog() if item.get("name") != name]
        entries.append({
            "name": name, "description": str(description or name)[:500], "language": language,
            "file": str(path), "parameters": parameters if isinstance(parameters, dict) else {},
            "enabled": True, "created_at": time.time(),
            "fingerprint": tool_fingerprint(name, language, code), "last_test": test_result or {},
        })
        _write_catalog(entries)
    except OSError as error:
        if "temporary" in locals():
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        return False, f"Не удалось сохранить инструмент: {error}"
    return True, f"Инструмент '{name}' сохранён и включён."


def manage_tool(name: str, action: str) -> tuple[bool, str]:
    action = str(action or "").casefold()
    entries = _read_catalog()
    match = next((item for item in entries if item.get("name") == name), None)
    if match is None:
        return False, f"Инструмент '{name}' не найден."
    if action in {"enable", "disable"}:
        match["enabled"] = action == "enable"
    elif action == "delete":
        try:
            target = Path(str(match.get("file", ""))).resolve()
            if target.parent != _tools_dir().resolve():
                return False, "Файл инструмента находится вне защищённого каталога."
            target.unlink(missing_ok=True)
        except OSError as error:
            return False, f"Не удалось удалить файл инструмента: {error}"
        entries = [item for item in entries if item is not match]
    else:
        return False, "Допустимы действия enable, disable и delete."
    try:
        _write_catalog(entries)
    except OSError as error:
        return False, f"Не удалось обновить каталог инструментов: {error}"
    return True, f"Инструмент '{name}': {action}."


def run_tool(name: str, payload: dict | None = None, timeout: float = DEFAULT_TIMEOUT) -> dict:
    entry = next((item for item in list_tools() if item.get("name") == name), None)
    if entry is None:
        return {"ok": False, "error": f"Включённый инструмент '{name}' не найден."}
    path = Path(str(entry.get("file", ""))).resolve()
    if not path.is_file() or path.parent != _tools_dir().resolve():
        return {"ok": False, "error": "Файл инструмента отсутствует или находится вне каталога Replica."}
    language = str(entry.get("language", "python"))
    if language == "python":
        argv = [sys.executable, "-I", str(Path(__file__).with_name("tool_runner.py")), str(path)]
    elif language == "go":
        argv = ["go", "run", str(path)]
    elif language == "shell":
        argv = ["bash", str(path)]
    else:
        return {"ok": False, "error": "Язык инструмента больше не поддерживается."}
    with tempfile.TemporaryDirectory(prefix="replica-tool-run-") as temporary:
        result = _run_process(argv, payload or {}, Path(temporary), timeout)
    result["tool"] = name
    return result

