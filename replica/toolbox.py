"""Orthogonal, bounded tools used by Replica's architect.

The toolbox deliberately keeps inspection and verification read-only from the
model's point of view.  Every operation resolves paths inside the repository,
uses argv (never a shell), has a timeout, and returns structured data so the
architect can choose the next action without guessing from free-form output.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import csv
import io
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


REPO_DIR = os.path.expanduser("~/meppo")
STATE_DIR = os.environ.get("REPLICA_STATE_DIR") or os.path.expanduser("~/.local/state/replica")
MAX_OUTPUT = 120_000
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_JOBS = 6


@dataclass(frozen=True)
class ToolSpec:
    name: str
    category: str
    description: str
    read_only: bool = True


TOOL_SPECS = (
    ToolSpec("project_check", "development", "Compile, lint, or test a bounded project using a detected language profile."),
    ToolSpec("parallel_checks", "development", "Run up to six independent project checks concurrently."),
    ToolSpec("git_history", "development", "Inspect status, diff, history, branches, and a safe rollback preview."),
    ToolSpec("inspect_document", "data", "Read bounded text, CSV, JSON, SQLite, PDF text, or log data."),
    ToolSpec("preview_artifact", "visual", "Validate and expose an SVG/PNG/JPEG/WebP artifact as a chat attachment."),
    ToolSpec("desktop_snapshot", "desktop", "Capture read-only Niri windows/workspaces and optional clipboard metadata."),
    ToolSpec("probe_local_api", "development", "Probe a local HTTP(S) service with a bounded GET/HEAD request."),
)


def tool_catalog() -> list[dict[str, object]]:
    return [{"name": item.name, "category": item.category, "description": item.description, "read_only": item.read_only} for item in TOOL_SPECS]


def _root() -> Path:
    return Path(os.environ.get("REPLICA_REPO_DIR") or REPO_DIR).expanduser().resolve()


def _state_root() -> Path:
    return Path(os.environ.get("REPLICA_STATE_DIR") or STATE_DIR).expanduser().resolve()


def _safe_path(raw: object, *, allow_state: bool = False, directory: bool = False) -> Path | None:
    value = str(raw or "").strip()
    if not value:
        value = "."
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = _root() / candidate
    candidate = candidate.resolve()
    roots = [_root()]
    if allow_state:
        roots.append(Path(os.environ.get("REPLICA_STATE_DIR") or STATE_DIR).expanduser().resolve())
    if not any(candidate == base or base in candidate.parents for base in roots):
        return None
    if directory and not candidate.is_dir():
        return None
    if not directory and not candidate.is_file():
        return None
    return candidate


def _run(argv: list[str], cwd: Path, timeout: float = 30.0) -> dict[str, object]:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=max(1.0, min(float(timeout), 120.0)), check=False,
        )
        stdout = (completed.stdout or "").strip()
        stderr = (completed.stderr or "").strip()
        return {
            "argv": argv,
            "returncode": completed.returncode,
            "ok": completed.returncode == 0,
            "stdout": stdout[-MAX_OUTPUT:],
            "stderr": stderr[-MAX_OUTPUT:],
            "duration_ms": round((time.monotonic() - started) * 1000),
        }
    except subprocess.TimeoutExpired as error:
        return {"argv": argv, "returncode": None, "ok": False, "error": f"timeout after {error.timeout}s", "duration_ms": round((time.monotonic() - started) * 1000)}
    except OSError as error:
        return {"argv": argv, "returncode": None, "ok": False, "error": str(error), "duration_ms": round((time.monotonic() - started) * 1000)}


def _profile_for(path: Path, requested: str = "auto") -> str:
    if requested and requested != "auto":
        return requested.casefold()
    if (path / "go.mod").is_file():
        return "go"
    if (path / "flake.nix").is_file() or any(path.glob("*.nix")):
        return "nix"
    if any(path.rglob("*.qml")):
        return "qml"
    if any(path.rglob("*.py")) or (path / "pyproject.toml").is_file() or (path / "pytest.ini").is_file():
        return "python"
    if any(path.rglob("*.svg")):
        return "svg"
    return "generic"


def project_check(path: object = ".", profile: str = "auto", checks: list | None = None, timeout: float = 60.0) -> dict[str, object]:
    root = _safe_path(path, directory=True)
    if root is None:
        return {"ok": False, "error": "Папка должна находиться внутри репозитория и существовать."}
    selected = [str(item).casefold() for item in (checks or []) if isinstance(item, str)]
    kind = _profile_for(root, profile)
    commands: list[list[str]] = []
    if kind == "python":
        syntax_results = []
        for item in sorted(root.rglob("*.py"))[:400]:
            if ".git" in item.parts or "__pycache__" in item.parts:
                continue
            try:
                compile(item.read_text(encoding="utf-8", errors="replace"), str(item), "exec")
                syntax_results.append({"file": str(item.relative_to(_root())), "ok": True})
            except (OSError, SyntaxError) as error:
                syntax_results.append({"file": str(item.relative_to(_root())), "ok": False, "error": str(error)})
        if not selected or "test" in selected or "tests" in selected:
            if shutil.which("pytest") and any(root.rglob("test_*.py")):
                commands.append(["python3", "-m", "pytest", "-q"])
        results = syntax_results + [_run(command, root, timeout) for command in commands]
        return {"ok": bool(results) and all(bool(item.get("ok")) for item in results), "profile": kind, "checks": results}
    elif kind == "go":
        commands.append(["go", "test", "./..."])
        if "vet" in selected or not selected:
            commands.append(["go", "vet", "./..."])
    elif kind == "qml":
        qml_files = [str(item) for item in sorted(root.rglob("*.qml")) if ".git" not in item.parts][:80]
        if shutil.which("qmllint"):
            if qml_files:
                commands.append(["qmllint", "-E", *qml_files])
        else:
            return {"ok": False, "profile": kind, "error": "qmllint не найден в PATH.", "checks": []}
    elif kind == "nix":
        nix_files = [str(item) for item in sorted(root.rglob("*.nix")) if ".git" not in item.parts][:80]
        if shutil.which("nix-instantiate"):
            commands.extend([["nix-instantiate", "--parse", item] for item in nix_files])
        else:
            return {"ok": False, "profile": kind, "error": "nix-instantiate не найден в PATH.", "checks": []}
    elif kind == "svg":
        results = []
        for item in sorted(root.rglob("*.svg"))[:80]:
            try:
                ET.parse(item)
                results.append({"file": str(item.relative_to(_root())), "ok": True})
            except (OSError, ET.ParseError) as error:
                results.append({"file": str(item.relative_to(_root())), "ok": False, "error": str(error)})
        return {"ok": all(item["ok"] for item in results), "profile": kind, "checks": results}
    else:
        return {"ok": True, "profile": kind, "checks": [], "message": "Для этого каталога нет автоматического профиля."}
    results = [_run(command, root, timeout) for command in commands]
    return {"ok": bool(results) and all(bool(item.get("ok")) for item in results), "profile": kind, "checks": results}


def parallel_checks(jobs: list | None = None, timeout: float = 60.0) -> dict[str, object]:
    entries = [item for item in (jobs or []) if isinstance(item, dict)][:MAX_JOBS]
    if not entries:
        return {"ok": False, "error": "Укажи jobs: список задач project_check."}
    results: list[dict[str, object] | None] = [None] * len(entries)
    with ThreadPoolExecutor(max_workers=min(MAX_JOBS, len(entries)), thread_name_prefix="replica-check") as pool:
        futures = {pool.submit(project_check, item.get("path", "."), item.get("profile", "auto"), item.get("checks"), item.get("timeout", timeout)): index for index, item in enumerate(entries)}
        for future in as_completed(futures):
            index = futures[future]
            try:
                results[index] = future.result()
            except Exception as error:  # defensive boundary for one independent check
                results[index] = {"ok": False, "error": str(error)}
    clean = [item or {"ok": False, "error": "empty result"} for item in results]
    return {"ok": all(bool(item.get("ok")) for item in clean), "results": clean}


def git_history(action: str = "status", ref: str = "HEAD", path: str = "") -> dict[str, object]:
    root = _safe_path(".", directory=True)
    if root is None or not (root / ".git").exists():
        return {"ok": False, "error": "Репозиторий Git не найден."}
    action = str(action or "status").casefold()
    safe_git_path = ""
    if path:
        candidate = _safe_path(path, directory=False)
        if candidate is None:
            return {"ok": False, "error": "path должен указывать на существующий файл внутри репозитория."}
        safe_git_path = str(candidate.relative_to(root))
    commands = {
        "status": ["git", "status", "--short", "--branch"],
        "diff": ["git", "diff", "--", safe_git_path] if safe_git_path else ["git", "diff", "--stat"],
        "log": ["git", "log", "--oneline", "--decorate", "-n", "20"],
        "show": ["git", "show", "--stat", "--oneline", str(ref or "HEAD")],
        "branches": ["git", "branch", "--all", "--no-color"],
    }
    if action == "rollback_preview":
        log = _run(["git", "log", "-1", "--format=%H %s"], root)
        return {"ok": bool(log.get("ok")), "action": action, "latest": log, "message": "Откат выполняется только отдельным подтверждённым действием."}
    command = commands.get(action)
    if command is None:
        return {"ok": False, "error": "Допустимы status, diff, log, show, branches, rollback_preview."}
    return {"ok": bool((result := _run(command, root)).get("ok")), "action": action, "result": result}


def _read_text(path: Path, limit: int = MAX_OUTPUT) -> str:
    return path.read_text(encoding="utf-8", errors="replace")[:limit]


def inspect_document(path: object, kind: str = "auto", query: str = "", limit: int = 200) -> dict[str, object]:
    target = _safe_path(path, allow_state=True)
    if target is None:
        return {"ok": False, "error": "Файл должен находиться в репозитории или state Replica."}
    if target.stat().st_size > MAX_FILE_BYTES:
        return {"ok": False, "error": "Файл больше 16 MiB."}
    suffix = target.suffix.casefold()
    detected = kind.casefold() if kind and kind != "auto" else {".db": "sqlite", ".sqlite": "sqlite", ".sqlite3": "sqlite", ".csv": "csv", ".json": "json", ".pdf": "pdf"}.get(suffix, "text")
    if detected == "sqlite":
        try:
            uri = f"file:{target}?mode=ro"
            db = sqlite3.connect(uri, uri=True, timeout=2)
            try:
                tables = [row[0] for row in db.execute("select name from sqlite_master where type='table' order by name")]
                data = {}
                for table in tables[:30]:
                    safe = '"' + table.replace('"', '""') + '"'
                    data[table] = [list(row) for row in db.execute(f"select * from {safe} limit ?", (max(1, min(int(limit), 200)),))]
            finally:
                db.close()
            return {"ok": True, "kind": detected, "tables": data}
        except (sqlite3.Error, ValueError) as error:
            return {"ok": False, "kind": detected, "error": str(error)}
    if detected == "csv":
        rows = list(csv.reader(io.StringIO(_read_text(target))))[: max(1, min(int(limit), 200))]
        return {"ok": True, "kind": detected, "rows": rows}
    if detected == "json":
        try:
            raw_json = _read_text(target, MAX_FILE_BYTES)
            if len(raw_json) > MAX_OUTPUT:
                return {"ok": True, "kind": detected, "text": raw_json[:MAX_OUTPUT], "truncated": True}
            return {"ok": True, "kind": detected, "data": json.loads(raw_json)}
        except json.JSONDecodeError as error:
            return {"ok": False, "kind": detected, "error": str(error)}
    if detected == "pdf":
        if not shutil.which("pdftotext"):
            return {"ok": False, "kind": detected, "error": "pdftotext не найден в PATH."}
        result = _run(["pdftotext", "-layout", str(target), "-"], target.parent, 20)
        return {"ok": bool(result.get("ok")), "kind": detected, "text": result.get("stdout", "")}
    text = _read_text(target)
    if query:
        pattern = re.compile(re.escape(str(query)), re.IGNORECASE)
        lines = text.splitlines()
        text = "\n".join(f"{index}: {line}" for index, line in enumerate(lines, 1) if pattern.search(line))[:MAX_OUTPUT]
    return {"ok": True, "kind": detected, "text": text}


def _rasterize_svg_preview(target: Path) -> str:
    magick = shutil.which("magick")
    if not magick:
        return "file://" + str(target)
    preview_dir = Path(os.environ.get("REPLICA_PREVIEW_DIR") or (_state_root() / "preview_cache"))
    try:
        preview_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        png_path = preview_dir / f"{target.stem}-{time.time_ns()}.png"
        proc = subprocess.run([magick, "-background", "none", str(target), "-resize", "360x240>", str(png_path)], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0 and png_path.is_file() and png_path.stat().st_size > 0:
            return "file://" + str(png_path)
    except Exception:
        pass
    return "file://" + str(target)


def preview_artifact(path: object) -> dict[str, object]:
    target = _safe_path(path, allow_state=True)
    if target is None:
        return {"ok": False, "error": "Артефакт должен находиться в репозитории или state Replica."}
    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if mime == "image/svg+xml" or target.suffix.casefold() == ".svg":
        try:
            ET.parse(target)
        except (OSError, ET.ParseError) as error:
            return {"ok": False, "error": f"SVG невалиден: {error}"}
    if not mime.startswith("image/"):
        return {"ok": False, "error": "Поддерживаются только SVG/PNG/JPEG/WebP изображения."}
    size = target.stat().st_size
    if size <= 0 or size > MAX_FILE_BYTES:
        return {"ok": False, "error": "Изображение пустое или больше 16 MiB."}
    preview_uri = _rasterize_svg_preview(target) if (mime == "image/svg+xml" or target.suffix.casefold() == ".svg") else "file://" + str(target)
    return {"ok": True, "attachment": {"path": str(target), "name": target.name, "mime": mime, "size": size, "preview": preview_uri}}


def preview_artifact_content(name: object, content: object, mime: str = "") -> dict[str, object]:
    """Materialize text/binary proposal data in the preview cache without applying it."""
    filename = Path(str(name or "preview.svg")).name
    suffix = Path(filename).suffix.casefold()
    if suffix not in {".svg", ".png", ".jpg", ".jpeg", ".webp"}:
        return {"ok": False, "error": "Для content-preview поддерживаются SVG/PNG/JPEG/WebP."}
    raw = content if isinstance(content, str) else ""
    if not raw:
        return {"ok": False, "error": "Содержимое артефакта пусто."}
    preview_dir = Path(os.environ.get("REPLICA_PREVIEW_DIR") or (_state_root() / "preview_cache"))
    try:
        preview_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as error:
        return {"ok": False, "error": f"Каталог preview недоступен: {error}"}
    target = preview_dir / f"proposal-{time.time_ns()}-{filename}"
    try:
        if suffix == ".svg":
            ET.fromstring(raw)
            target.write_text(raw, encoding="utf-8")
        else:
            # Binary proposal contents are accepted as base64 text only.
            import base64
            target.write_bytes(base64.b64decode(raw, validate=True))
        size = target.stat().st_size
    except (OSError, ValueError, ET.ParseError) as error:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": f"Артефакт не прошёл preview: {error}"}
    resolved_mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    if size <= 0 or size > MAX_FILE_BYTES:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": "Артефакт пустой или больше 16 MiB."}
    preview_uri = _rasterize_svg_preview(target) if (resolved_mime == "image/svg+xml" or suffix == ".svg") else "file://" + str(target)
    return {"ok": True, "attachment": {"path": str(target), "name": filename, "mime": resolved_mime, "size": size, "preview": preview_uri}}


def desktop_snapshot(include_clipboard: bool = False) -> dict[str, object]:
    result: dict[str, object] = {"ok": True, "windows": None, "workspaces": None}
    if shutil.which("niri"):
        for key, command in (("windows", ["niri", "msg", "-j", "windows"]), ("workspaces", ["niri", "msg", "-j", "workspaces"])):
            probe = _run(command, _root(), 5)
            try:
                result[key] = json.loads(str(probe.get("stdout") or ""))
            except json.JSONDecodeError:
                result[key] = probe
    else:
        result["niri"] = "niri не найден в PATH"
    if include_clipboard and shutil.which("wl-paste"):
        probe = _run(["wl-paste", "--no-newline", "--type", "text"], _root(), 2)
        result["clipboard"] = str(probe.get("stdout") or "")[:4000]
    return result


def probe_local_api(url: object, method: str = "GET") -> dict[str, object]:
    raw = str(url or "").strip()
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").casefold()
    local = host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local") or host.startswith(("10.", "192.168.", "169.254.")) or bool(re.match(r"^172\.(?:1[6-9]|2\d|3[01])\.", host))
    if parsed.scheme not in {"http", "https"} or not local or not parsed.netloc:
        return {"ok": False, "error": "probe_local_api разрешён только для локальных HTTP(S) адресов."}
    verb = str(method or "GET").upper()
    if verb not in {"GET", "HEAD"}:
        return {"ok": False, "error": "Разрешены только GET и HEAD."}
    request = urllib.request.Request(raw, method=verb, headers={"User-Agent": "Replica/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data = response.read(64 * 1024) if verb == "GET" else b""
            text = data.decode("utf-8", errors="replace")
            result: dict[str, object] = {"ok": 200 <= response.status < 400, "status": response.status, "url": raw, "content_type": response.headers.get("Content-Type", "")}
            if text:
                try:
                    result["json"] = json.loads(text)
                except json.JSONDecodeError:
                    result["text"] = text
            return result
    except (OSError, urllib.error.URLError, ValueError) as error:
        return {"ok": False, "url": raw, "error": str(error)}


def execute_tool(name: str, payload: dict | None = None, cancel_event=None) -> dict[str, object]:
    """Dispatch one registered tool; unknown names never execute a command."""
    if cancel_event is not None and cancel_event.is_set():
        return {"ok": False, "error": "Операция отменена."}
    data = payload if isinstance(payload, dict) else {}
    handlers = {
        "project_check": lambda: project_check(data.get("path", "."), data.get("profile", "auto"), data.get("checks"), data.get("timeout", 60)),
        "parallel_checks": lambda: parallel_checks(data.get("jobs"), data.get("timeout", 60)),
        "git_history": lambda: git_history(data.get("action", "status"), data.get("ref", "HEAD"), data.get("path", "")),
        "inspect_document": lambda: inspect_document(data.get("path", ""), data.get("kind", "auto"), data.get("query", ""), data.get("limit", 200)),
        "preview_artifact": lambda: preview_artifact_content(data.get("name"), data.get("content"), data.get("mime")) if data.get("content") is not None else preview_artifact(data.get("path", "")),
        "desktop_snapshot": lambda: desktop_snapshot(bool(data.get("include_clipboard", False))),
        "probe_local_api": lambda: probe_local_api(data.get("url", ""), data.get("method", "GET")),
    }
    handler = handlers.get(str(name or ""))
    return handler() if handler else {"ok": False, "error": f"Неизвестный toolbox-инструмент: {name}"}

