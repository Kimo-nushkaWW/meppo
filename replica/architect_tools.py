"""Repository, web-search, and lesson helpers for the architect engine."""

from __future__ import annotations
import shlex

import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import sys
import subprocess
import urllib.parse
import urllib.request


REPO_DIR = os.path.realpath(os.environ.get("REPLICA_REPO_DIR") or Path(__file__).resolve().parent.parent)
HOME_DIR = os.path.realpath(os.path.expanduser("~"))
STATE_DIR = os.environ.get("REPLICA_STATE_DIR") or os.path.join(
    os.path.expanduser(os.environ.get("XDG_STATE_HOME") or "~/.local/state"), "replica",
)
LESSONS_FILE = os.path.join(STATE_DIR, "lessons.json")
TOOL_OUTPUT_CHAR_LIMIT = 4_000_000

BINARY_FILE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".xz",
    ".tar", ".7z", ".onnx", ".gguf", ".wav", ".mp3", ".mp4", ".pyc", ".so", ".bin",
})

_INSPECT_DEFAULT_BINARIES = (
    "pactl", "wpctl", "pw-cli", "pw-loopback", "pw-cat", "pw-dump", "nmcli",
    "bluetoothctl", "qmllint", "niri", "piper", "whisper-cli",
)
_INSPECT_TARGETS = {"logs", "which", "audio", "network", "windows", "environment", "test_import", "processes", "hardware"}


def _inspect_command(args: list[str]) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Команда {' '.join(args)} не выполнена: {error}"
    output = (result.stdout or result.stderr or "").strip()
    if not output:
        output = f"Команда завершилась с кодом {result.returncode}."
    elif result.returncode:
        output = f"Код {result.returncode}: {output}"
    return output


def inspect_system(target: str = "logs", query: str = "") -> str:
    """Run one of the fixed, read-only system diagnostics."""
    target = str(target or "logs").strip().lower()
    if target not in _INSPECT_TARGETS:
        return f"Неизвестная диагностика '{target}'. Допустимы: {', '.join(sorted(_INSPECT_TARGETS))}."

    if target == "processes":
        q = re.sub(r"[^a-zA-Z0-9_.-]", "", str(query or "").strip())
        if q:
            return _inspect_command(["pgrep", "-fa", q])[:TOOL_OUTPUT_CHAR_LIMIT]
        out = _inspect_command(["ps", "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu"])
        return chr(10).join(out.splitlines()[:100])[:TOOL_OUTPUT_CHAR_LIMIT]

    if target == "hardware":
        chunks = []
        if shutil.which("sensors"):
            chunks.append("$ sensors" + chr(10) + _inspect_command(["sensors"]))
        chunks.append("$ free -h" + chr(10) + _inspect_command(["free", "-h"]))
        if shutil.which("lsblk"):
            chunks.append("$ lsblk" + chr(10) + _inspect_command(["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS"]))
        return (chr(10) * 2).join(chunks)[:TOOL_OUTPUT_CHAR_LIMIT]

    if target == "logs":
        q = re.sub(r"[^a-zA-Z0-9_@.-]", "", str(query or "").strip())
        if not q or q in {"replica", "replica-runtime", "replica-runtime.service"}:
            return _inspect_command(
                ["journalctl", "--user", "-u", "replica-runtime.service", "-n", "40", "--no-pager"]
            )[:TOOL_OUTPUT_CHAR_LIMIT]
        chunks = []
        if q in {"quickshell", "qs"}:
            qs_log = "/tmp/quickshell.log"
            if os.path.exists(qs_log):
                try:
                    tail_lines = open(qs_log, encoding="utf-8", errors="replace").readlines()[-200:]
                    if tail_lines:
                        chunks.append("$ tail -n 60 /tmp/quickshell.log" + chr(10) + "".join(tail_lines).strip())
                except OSError as error:
                    chunks.append(f"Не удалось прочитать /tmp/quickshell.log: {error}")
        if q in {"quickshell", "qs"} and shutil.which("qs"):
            repo_path = os.path.join(_cfg("REPO_DIR", REPO_DIR), "replica")
            chunks.append(f"$ qs -p {repo_path} log" + chr(10) + _inspect_command(["qs", "-p", repo_path, "log"]))
        unit_out = _inspect_command(["journalctl", "--user", "-u", q, "-n", "40", "--no-pager"])
        if "No entries" not in unit_out and "не выполнена" not in unit_out:
            chunks.append(f"$ journalctl --user -u {q}" + chr(10) + unit_out)
        comm_out = _inspect_command(["journalctl", "--user", f"_COMM={q}", "-n", "40", "--no-pager"])
        if "No entries" not in comm_out and comm_out != unit_out:
            chunks.append(f"$ journalctl --user _COMM={q}" + chr(10) + comm_out)
        return ((chr(10) + chr(10)).join(chunks) or f"Логи для {q} не найдены в user journal.")[:TOOL_OUTPUT_CHAR_LIMIT]
    if target == "which":
        values = [item for item in re.split(r"[\s,]+", str(query or "")) if item]
        binaries = list(dict.fromkeys(values or _INSPECT_DEFAULT_BINARIES))
        return "\n".join(f"{binary}: {shutil.which(binary) or 'не найден'}" for binary in binaries)[:TOOL_OUTPUT_CHAR_LIMIT]
    if target == "audio":
        if not shutil.which("wpctl"):
            return "wpctl: не найден в PATH"
        return _inspect_command(["wpctl", "status"])[:TOOL_OUTPUT_CHAR_LIMIT]
    if target == "network":
        outputs = []
        if shutil.which("nmcli"):
            outputs.append("$ nmcli\n" + _inspect_command(
                ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]
            ))
        else:
            outputs.append("nmcli: не найден в PATH")
        if shutil.which("bluetoothctl"):
            outputs.append("$ bluetoothctl show\n" + _inspect_command(["bluetoothctl", "show"]))
        else:
            outputs.append("bluetoothctl: не найден в PATH")
        return "\n\n".join(outputs)[:TOOL_OUTPUT_CHAR_LIMIT]
    if target == "windows":
        if not shutil.which("niri"):
            return "niri: не найден в PATH"
        return ("$ niri msg -j windows\n" + _inspect_command(["niri", "msg", "-j", "windows"]) +
                "\n\n$ niri msg -j workspaces\n" +
                _inspect_command(["niri", "msg", "-j", "workspaces"]))[:TOOL_OUTPUT_CHAR_LIMIT]

    if target == "environment":
        requested = [item for item in re.split(r"[\s,]+", str(query or "")) if item]
        services = list(dict.fromkeys(requested or [
            "power-profiles-daemon", "tlp", "upower", "replica-runtime.service",
        ]))
        services = [re.sub(r"[^a-zA-Z0-9_.@-]", "", item) for item in services]
        services = [item for item in services if item]
        binaries = "\n".join(
            f"{binary}: {shutil.which(binary) or 'не найден'}"
            for binary in ("powerprofilesctl", "tlp", "tlp-stat", "systemctl", "pkexec", "sudo")
        )
        lines = [
            "$ hostname",
            _inspect_command(["hostname"]),
            "$ id",
            _inspect_command(["id"]),
            "$ id -nG",
            _inspect_command(["id", "-nG"]),
            "$ command -v",
            binaries,
            "$ systemctl --system is-active",
        ]
        for service in services:
            lines.append(f"{service}: {_inspect_command(['systemctl', '--system', 'is-active', service])}")
        lines.extend([
            "$ systemctl --user is-active replica-runtime.service",
            _inspect_command(["systemctl", "--user", "is-active", "replica-runtime.service"]),
        ])
        for label, path in (
            ("amd_pstate", "/sys/devices/system/cpu/amd_pstate/status"),
            ("scaling_driver", "/sys/devices/system/cpu/cpufreq/policy0/scaling_driver"),
            ("scaling_governor", "/sys/devices/system/cpu/cpufreq/policy0/scaling_governor"),
            ("energy_performance_preference", "/sys/devices/system/cpu/cpufreq/policy0/energy_performance_preference"),
        ):
            try:
                with open(path, encoding="utf-8") as source:
                    value = source.read().strip()
            except OSError:
                value = "не доступно"
            lines.append(f"{label}: {value}")
        lines.extend([
            "$ sudo -n -l",
            _inspect_command(["sudo", "-n", "-l"]),
            "$ pkcheck --version",
            _inspect_command(["pkcheck", "--version"]) if shutil.which("pkcheck") else "pkcheck: не найден",
        ])
        qs_path = ""
        try:
            pids = subprocess.check_output(["pgrep", "-f", "quickshell"], text=True, timeout=2).split()
            if pids:
                env_raw = open(f"/proc/{pids[0]}/environ", "rb").read().split(b"\x00")
                for item in env_raw:
                    if item.startswith(b"PATH="):
                        qs_path = item[5:].decode("utf-8", "replace")
                        break
        except Exception:
            pass
        if qs_path:
            user_prof = f"/etc/profiles/per-user/{os.environ.get('USER', '')}/bin"
            missing_dirs = [d for d in (user_prof, "/run/current-system/sw/bin") if d and d not in qs_path.split(":")]
            lines.append(f"quickshell PATH: {qs_path}")
            if missing_dirs:
                lines.append(f"quickshell PATH missing NixOS profile dirs: {', '.join(missing_dirs)}")
        return "\n".join(lines)[:TOOL_OUTPUT_CHAR_LIMIT]

    clean_query = str(query or "").strip()
    if not clean_query:
        return "Для test_import укажи путь к одному .py или .qml файлу внутри $HOME."
    candidate = os.path.realpath(clean_query if os.path.isabs(clean_query) else os.path.join(REPO_DIR, clean_query))
    repo_real = os.path.realpath(REPO_DIR)
    if not (candidate.startswith(repo_real + os.sep) or candidate.startswith(HOME_DIR + os.sep)) or _is_sensitive_read_path(candidate) or not os.path.isfile(candidate):
        return "Путь должен указывать на существующий несекретный файл внутри $HOME."
    if candidate.endswith(".qml"):
        if not shutil.which("qmllint"):
            return "qmllint: не найден в PATH"
        return _inspect_command(["qmllint", candidate])[:TOOL_OUTPUT_CHAR_LIMIT]
    if candidate.endswith(".py"):
        return _inspect_command(["python3", "-m", "py_compile", candidate])[:TOOL_OUTPUT_CHAR_LIMIT]
    return "test_import разрешён только для файлов .qml и .py."


def _engine_module():
    package = __package__
    return sys.modules.get(f"{package}.architect_engine" if package else "architect_engine")


def _cfg(name: str, default):
    """Reads compatibility overrides installed on architect_engine by callers/tests."""
    engine = _engine_module()
    value = getattr(engine, name, default) if engine is not None else default
    return default if value is globals().get(name) else value


def _is_binary_file(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in _cfg("BINARY_FILE_EXTENSIONS", BINARY_FILE_EXTENSIONS)


def _file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(65_536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_sensitive_read_path(real_path: str) -> bool:
    norm = os.path.realpath(real_path)
    blocked_roots = [
        os.path.realpath(os.path.expanduser("~/.config/replica")),
        os.path.realpath(os.path.expanduser("~/.ssh")),
        os.path.realpath(os.path.expanduser("~/.gnupg")),
        os.path.realpath(os.path.expanduser("~/.pki")),
        os.path.realpath(os.path.expanduser("~/.aws")),
        os.path.realpath(os.path.expanduser("~/.kube")),
        "/etc/shadow",
        "/etc/gshadow",
        "/etc/sudoers",
        "/root",
    ]
    for root in blocked_roots:
        if norm == root or norm.startswith(root + os.sep):
            return True
    base = os.path.basename(norm).lower()
    if base.startswith(".env") or base.endswith((".pem", ".key")) or base.startswith(("id_rsa", "id_ed25519")):
        return True
    if any(word in base for word in ("secret", "token", "credential", "password")):
        return True
    return False


def _resolve_repo_file(rel_path: str) -> str | None:
    raw = str(rel_path or "").strip()
    if not raw:
        return None
    repo_dir = _cfg("REPO_DIR", REPO_DIR)
    state_real = os.path.realpath(_cfg("STATE_DIR", STATE_DIR))
    for prefix in ("~/.local/state/replica/", state_real + "/", "plugins/"):
        if raw.startswith(prefix):
            sub = raw[len(prefix):].lstrip("/")
            base = os.path.join(state_real, "plugins") if prefix == "plugins/" else state_real
            candidate = os.path.realpath(os.path.join(base, sub))
            if candidate.startswith(base + os.sep) and os.path.isfile(candidate):
                return candidate

    if raw.startswith("~/") or raw.startswith("/"):
        candidate = os.path.realpath(os.path.expanduser(raw))
        repo_real = os.path.realpath(repo_dir)
        allowed_external = (
            candidate == repo_real
            or candidate.startswith(repo_real + os.sep)
            or candidate.startswith(state_real + os.sep)
            or candidate == HOME_DIR
            or candidate.startswith(HOME_DIR + os.sep)
        )
        if allowed_external and not _is_sensitive_read_path(candidate) and os.path.isfile(candidate):
            return candidate
        if not allowed_external:
            return None

    clean = raw
    if clean.startswith(str(repo_dir) + "/"):
        clean = clean[len(str(repo_dir)) + 1:]
    clean = clean.lstrip("/")
    if not clean:
        return None
    full_path = os.path.realpath(os.path.join(repo_dir, clean))
    repo_real = os.path.realpath(repo_dir)
    if not (full_path == repo_real or full_path.startswith(repo_real + os.sep)):
        return None
    if os.path.isfile(full_path):
        return full_path
    base = os.path.basename(clean)
    if base == clean and base:
        matches = []
        for root, dirs, files in os.walk(repo_dir):
            dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", "graphify-out"}]
            if base in files:
                candidate = os.path.realpath(os.path.join(root, base))
                if candidate.startswith(repo_real + os.sep) and os.path.isfile(candidate):
                    matches.append(candidate)
        if len(matches) == 1:
            return matches[0]
    return None


def _format_numbered_lines(lines: list[str], start_line: int, char_limit: int) -> tuple[str, int]:
    chunk, end_line = "", start_line - 1
    for line_number, line in enumerate(lines[start_line - 1:], start=start_line):
        formatted = f"{line_number:4d} | {line.rstrip(chr(13) + chr(10))}\n"
        if len(chunk) + len(formatted) > char_limit:
            break
        chunk, end_line = chunk + formatted, line_number
    return chunk, end_line


def _range_text(path: str, start_line: int, end_line: int) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as source:
        return "".join(source.readlines()[start_line - 1:end_line])


def search_code(query: str, path: str = "", context_lines: int = 3,
                _read_in_session: set[str] | None = None) -> str:
    if not isinstance(query, str) or not query:
        return "Поисковый запрос пуст."
    try:
        context_lines = max(0, min(50, int(context_lines)))
    except (TypeError, ValueError):
        context_lines = 3
    try:
        pattern = re.compile(query, re.IGNORECASE)
    except re.error:
        pattern = re.compile(re.escape(query), re.IGNORECASE)
    repo_root = os.path.abspath(_cfg("REPO_DIR", REPO_DIR))
    raw_path = str(path or "").strip()
    if raw_path.startswith("~/") or raw_path.startswith("/"):
        search_root = os.path.realpath(os.path.expanduser(raw_path))
        try:
            inside_repo = os.path.commonpath([repo_root, search_root]) == repo_root
        except ValueError:
            inside_repo = False
        inside_home = search_root == HOME_DIR or search_root.startswith(HOME_DIR + os.sep)
        if (not inside_repo and not inside_home) or _is_sensitive_read_path(search_root) or not os.path.isdir(search_root):
            return f"Папка поиска '{path}' недоступна или не найдена."
    else:
        search_root = os.path.abspath(os.path.join(repo_root, raw_path or "."))
        try:
            inside_repo = os.path.commonpath([repo_root, search_root]) == repo_root
        except ValueError:
            inside_repo = False
        if not inside_repo or not os.path.isdir(search_root):
            return f"Папка поиска '{path}' не найдена в репозитории."
    matches = []
    for root_dir, dirs, filenames in os.walk(search_root):
        dirs[:] = [
            directory for directory in dirs
            if directory != ".git" and not _is_sensitive_read_path(os.path.join(root_dir, directory))
        ]
        for filename in filenames:
            full_path = os.path.join(root_dir, filename)
            if _is_binary_file(full_path) or _is_sensitive_read_path(full_path):
                continue
            try:
                with open(full_path, "r", encoding="utf-8", errors="replace") as source:
                    lines = source.readlines()
            except OSError:
                continue
            for line_number, line in enumerate(lines, start=1):
                if pattern.search(line):
                    try:
                        in_repo = os.path.commonpath([repo_root, full_path]) == repo_root
                    except ValueError:
                        in_repo = False
                    shown_path = os.path.relpath(full_path, repo_root) if in_repo else full_path
                    matches.append((shown_path, line_number, line.rstrip("\r\n"), lines))
                    if len(matches) == 200:
                        break
            if len(matches) == 200:
                break
        if len(matches) == 200:
            break
    if not matches:
        return f"Совпадений по '{query}' не найдено."
    if len(matches) <= 3 and context_lines > 3:
        rendered, marked = [], set()
        for rel_path, line_number, _line, lines in matches:
            marked.add(os.path.realpath(os.path.join(repo_root, rel_path)))
            chunk, _ = _format_numbered_lines(lines, max(1, line_number - context_lines), TOOL_OUTPUT_CHAR_LIMIT)
            rendered.append(f"=== {rel_path}:{line_number} ===\n{chunk.rstrip()}")
        if _read_in_session is not None:
            _read_in_session.update(marked)
        return "\n\n".join(rendered)
    rendered = []
    for index, (rel_path, line_number, line, lines) in enumerate(matches):
        rendered.append(f"{rel_path}:{line_number} | {line}")
        if index < 5:
            for number in range(max(1, line_number - context_lines), min(len(lines), line_number + context_lines) + 1):
                if number != line_number:
                    rendered.append(f"  {rel_path}:{number} | {lines[number - 1].rstrip(chr(13) + chr(10))}")
    out = "\n".join(rendered)
    if len(out) > TOOL_OUTPUT_CHAR_LIMIT:
        out = out[:TOOL_OUTPUT_CHAR_LIMIT].rstrip() + "\n... (вывод search_code сокращён; уточни path или query)"
    return out


def file_outline(rel_path: str) -> str:
    repo_real = os.path.realpath(_cfg("REPO_DIR", REPO_DIR))
    home_real = HOME_DIR
    raw_path = str(rel_path or "").strip()
    expanded = os.path.expanduser(raw_path)
    dir_candidate = os.path.realpath(expanded if os.path.isabs(expanded) else os.path.join(repo_real, raw_path.lstrip("/")))
    try:
        inside_repo = os.path.commonpath([repo_real, dir_candidate]) == repo_real
    except ValueError:
        inside_repo = False
    try:
        inside_home = os.path.commonpath([home_real, dir_candidate]) == home_real
    except ValueError:
        inside_home = False
    if os.path.isdir(dir_candidate) and (inside_repo or inside_home) and not _is_sensitive_read_path(dir_candidate):
        items = sorted(f for f in os.listdir(dir_candidate) if not f.startswith(".") and f != "__pycache__")
        return f"Содержимое папки {rel_path}: " + ", ".join(items)
    full_path = _resolve_repo_file(rel_path)
    if not full_path:
        return f"Файл '{rel_path}' не найден в репозитории."
    if _is_binary_file(full_path):
        return f"Файл '{rel_path}' бинарный и не может быть прочитан."
    suffix = os.path.splitext(full_path)[1].lower()
    patterns = {
        ".py": re.compile(r"^\s*(?:(async)\s+)?(def|class)\s+([A-Za-z_]\w*)"),
        ".qml": re.compile(r"^\s*(property\b|signal\b|function\b|(?:Item|Rectangle|MouseArea|Timer|Process)\b|id\s*:)", re.IGNORECASE),
        ".kdl": re.compile(r"^(?:binds|window-rule|layer-rule|input|layout|outputs|environment)\b|^[A-Za-z_][\w.-]*\s*(?:\{|=)"),
        ".nix": re.compile(r"^(?:systemd\.user\.services|environment|services|programs|home\.file|binds|window-rule)\b|^[A-Za-z_][\w.-]*\s*="),
    }
    pattern = patterns.get(suffix)
    if pattern is None:
        return f"Обзор для '{suffix or 'этого типа'}' не поддерживается."
    try:
        with open(full_path, "r", encoding="utf-8", errors="replace") as source:
            entries = [f"{number:4d} | {clean}" for number, line in enumerate(source, start=1)
                       if (clean := line.rstrip("\r\n").strip()) and not clean.startswith(("#", "//")) and pattern.search(line)]
    except OSError:
        return f"Файл '{rel_path}' не удалось прочитать."
    return f"=== {rel_path} ===\n" + ("\n".join(entries) if entries else "Объявления не найдены.")


def _clean_search_text(value: object) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(value or ""))).split())


def _open_search_request(request: urllib.request.Request, timeout: float, use_https_proxy: bool = False):
    if use_https_proxy and (proxy := os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")):
        return urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy})).open(request, timeout=timeout)
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)


def _format_search_results(source: str, results: list[dict[str, str]]) -> str:
    if not results:
        return ""
    return "\n".join([f"Результаты поиска ({source}):"] + [f"- {item['title']}\n  {item['url']}\n  {item['snippet']}" for item in results[:5]])


def _searx_results(payload: object) -> list[dict[str, str]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return []
    results = []
    for item in payload["results"]:
        if not isinstance(item, dict):
            continue
        title, url = _clean_search_text(item.get("title")), str(item.get("url") or "").strip()
        if title and url:
            results.append({"title": title, "url": url, "snippet": _clean_search_text(item.get("content"))})
    return results[:5]


def _wikipedia_results(query: str, timeout: float) -> list[dict[str, str]]:
    language = "ru" if re.search(r"[А-Яа-яЁё]", query) else "en"
    params = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": query, "srlimit": 3, "format": "json", "utf8": 1})
    request = urllib.request.Request(f"https://{language}.wikipedia.org/w/api.php?{params}", headers={"User-Agent": "Replica/1.0 web search"})
    with _cfg("_open_search_request", _open_search_request)(request, timeout, use_https_proxy=True) as response:
        payload = json.loads(response.read().decode("utf-8"))
    results = []
    for item in payload.get("query", {}).get("search", []) if isinstance(payload, dict) else []:
        if isinstance(item, dict) and (title := _clean_search_text(item.get("title"))):
            results.append({"title": title, "url": f"https://{language}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}", "snippet": _clean_search_text(item.get("snippet"))})
    return results


def _duckduckgo_lite_results(query: str, timeout: float) -> list[dict[str, str]]:
    request = urllib.request.Request("https://lite.duckduckgo.com/lite/?" + urllib.parse.urlencode({"q": query}), headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
    with _cfg("_open_search_request", _open_search_request)(request, timeout, use_https_proxy=True) as response:
        page = response.read().decode("utf-8", errors="replace")
    links = re.findall(r'<a\b(?=[^>]*\bclass=["\'][^"\']*result-link[^"\']*["\'])[^>]*\bhref=["\']([^"\']+)["\'][^>]*>(.*?)</a>', page, re.IGNORECASE | re.DOTALL)
    snippets = re.findall(r'<td[^>]*class=["\'][^"\']*result-snippet[^"\']*["\'].*?>(.*?)</td>', page, re.IGNORECASE | re.DOTALL)
    results = []
    for index, (href, title_html) in enumerate(links[:5]):
        redirect = urllib.parse.parse_qs(urllib.parse.urlsplit(html.unescape(href)).query).get("uddg", [""])[0]
        title, url = _clean_search_text(title_html), urllib.parse.unquote(redirect) or html.unescape(href)
        if title and url:
            results.append({"title": title, "url": url, "snippet": _clean_search_text(snippets[index] if index < len(snippets) else "")})
    return results


def web_search_docs(query: str) -> str:
    base_url = os.environ.get("REPLICA_SEARCH_URL", "http://127.0.0.1:8888/search")
    url = base_url + ("&" if "?" in base_url else "?") + urllib.parse.urlencode({"q": query, "format": "json"})
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with _cfg("_open_search_request", _open_search_request)(request, timeout=4) as response:
            result = _format_search_results("SearXNG", _searx_results(json.loads(response.read().decode("utf-8"))))
        if result:
            return result
    except Exception:
        pass
    results = []
    for fetcher in (_wikipedia_results, _duckduckgo_lite_results):
        try:
            results.extend(fetcher(query, timeout=6))
        except Exception:
            continue
    return _format_search_results("Wikipedia / DuckDuckGo Lite", results) or "По запросу ничего не найдено."


def _read_lessons() -> list:
    try:
        with open(_cfg("LESSONS_FILE", LESSONS_FILE), "r", encoding="utf-8", errors="replace") as source:
            data = json.load(source)
        return [item for item in data if isinstance(item, str)] if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _infer_lesson_topic(text: str) -> str:
    low = text.casefold()
    if re.search(r"\b(?:tlp|power-profiles-daemon|amd_pstate|питан|батаре|энерг)\b", low):
        return "Питание"
    if re.search(r"\b(?:niri|config\.kdl|window-rule|spawn-at-startup|воркспейс)\b", low):
        return "Niri"
    if re.search(r"(?:\.qml\b|\b(?:quickshell|qmllint|лаунчер|виджет)\b)", low):
        return "Quickshell / QML"
    if re.search(r"\b(?:networkmanager|wifi|wi-fi|сеть|интернет|firewall|bluetooth|audio|pipewire)\b", low):
        return "Сеть / Система"
    if re.search(r"(?:\.nix\b|\b(?:nixos|home-manager|flake|dev\.nix|services\.nix|hardware\.nix)\b)", low):
        return "NixOS"
    if re.search(r"(?:\.py\b|\b(?:python|insert_after_line|runtime_server|voice_worker|architect_)\b)", low):
        return "Python"
    return "Общее"


def load_lessons(task: str = "", max_lessons: int = 6) -> list:
    lessons = _read_lessons()
    keywords = {w for w in re.findall(r"[\w]+", task.casefold()) if len(w) >= 4}
    extensions = set(re.findall(r"\.(?:py|qml|kdl|nix)\b", task.casefold()))

    def relevance(item: str) -> int:
        content = item.casefold()
        words = {w for w in re.findall(r"[\w]+", content) if len(w) >= 4}
        return sum(3 for extension in extensions if extension in content) + len(keywords & words)

    filtered = []
    task_topic = _infer_lesson_topic(task)
    for item in reversed(lessons):
        item_topic = _infer_lesson_topic(item)
        if task_topic != "Общее" and item_topic not in ("Общее", task_topic):
            continue
        score = relevance(item)
        if score == 0:
            continue
        filtered.append((score, item))
    filtered.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in filtered[:max(0, max_lessons)]]


def save_lesson(lesson_text: str) -> None:
    if not isinstance(lesson_text, str):
        return
    clean = re.sub(r"(?:строка|line)\s+\d+", "строка", re.sub(r"\s+", " ", lesson_text).strip(), flags=re.IGNORECASE)[:500]
    if len(clean) < 12 or re.match(r"^Пользователь отменил действие\s+\x27propose_(?:shell|skill)\x27\.?$", clean):
        return
    if not clean.startswith("["):
        clean = f"[{_infer_lesson_topic(clean)}] {clean}"
    os.makedirs(_cfg("STATE_DIR", STATE_DIR), exist_ok=True)
    lessons = _read_lessons()
    normalized = lambda value: re.sub(r"[^\w]+", " ", value.casefold()).strip()
    if normalized(clean) not in {normalized(item) for item in lessons}:
        with open(_cfg("LESSONS_FILE", LESSONS_FILE), "w", encoding="utf-8") as target:
            json.dump((lessons + [clean])[-25:], target, ensure_ascii=False, indent=2)


def _is_private_url(parsed_url: urllib.parse.SplitResult) -> bool:
    host = (parsed_url.hostname or "").strip().lower()
    if not host or host in {"localhost", "0.0.0.0", "::1"} or host.endswith(".local"):
        return True
    if host.startswith(("127.", "10.", "192.168.", "169.254.")):
        return True
    if re.match(r"^172\.(?:1[6-9]|2\d|3[01])\.", host):
        return True
    return False


def _html_to_text(page: str) -> str:
    cleaned = re.sub(r"<(?:script|style|noscript|svg)[^>]*>.*?</(?:script|style|noscript|svg)>", " ", page, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<br\s*/?>|</(?:p|div|li|tr|h[1-6]|pre)>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def fetch_url(url: str) -> str:
    raw_url = str(url or "").strip()
    if not raw_url:
        return "URL пуст."
    if not re.match(r"^https?://", raw_url, re.IGNORECASE):
        raw_url = "https://" + raw_url
    parts = urllib.parse.urlsplit(raw_url)
    if parts.scheme.lower() not in {"http", "https"} or _is_private_url(parts):
        return "Недопустимый или локальный URL."

    opener = _cfg("_open_search_request", _open_search_request)
    host = (parts.hostname or "").lower()
    path_parts = [p for p in parts.path.split("/") if p]

    if host == "github.com" and len(path_parts) >= 5 and path_parts[2] == "blob":
        owner, repo_name, _, branch = path_parts[:4]
        rel = "/".join(path_parts[4:])
        raw_gh = f"https://raw.githubusercontent.com/{owner}/{repo_name}/{branch}/{rel}"
        try:
            req = urllib.request.Request(raw_gh, headers={"User-Agent": "Replica/1.0"})
            with opener(req, 8, use_https_proxy=True) as resp:
                body = resp.read(TOOL_OUTPUT_CHAR_LIMIT).decode("utf-8", errors="replace")
            return f"=== {raw_gh} ===\n{body[:TOOL_OUTPUT_CHAR_LIMIT]}"
        except Exception as err:
            return f"Не удалось загрузить файл GitHub ({raw_gh}): {err}"

    if host == "github.com" and len(path_parts) >= 2:
        owner, repo_name = path_parts[:2]
        repo_name = repo_name.removesuffix(".git")
        ref = ""
        subpath = ""
        if len(path_parts) >= 4 and path_parts[2] == "tree":
            ref = path_parts[3]
            subpath = "/".join(path_parts[4:])
        api_url = f"https://github.com{owner}/{repo_name}/contents/{subpath}".rstrip("/")
        if ref:
            api_url += "?" + urllib.parse.urlencode({"ref": ref})
        try:
            req = urllib.request.Request(api_url, headers={"User-Agent": "Replica/1.0", "Accept": "application/vnd.github+json"})
            with opener(req, 8, use_https_proxy=True) as resp:
                data = json.loads(resp.read(TOOL_OUTPUT_CHAR_LIMIT).decode("utf-8", errors="replace"))
            if isinstance(data, list):
                listing = []
                readme_url = ""
                flake_url = ""
                for entry in data[:120]:
                    if not isinstance(entry, dict):
                        continue
                    etype = entry.get("type", "")
                    ename = str(entry.get("name", ""))
                    listing.append(ename + ("/" if etype == "dir" else ""))
                    if ename.lower() in {"readme.md", "readme"} and entry.get("download_url"):
                        readme_url = str(entry["download_url"])
                    elif ename == "flake.nix" and entry.get("download_url"):
                        flake_url = str(entry["download_url"])
                sections = [f"=== GitHub {owner}/{repo_name} ({subpath or chr(47)}) ===\nФайлы и папки:\n" + "\n".join(listing)]
                for label, dl_url, cap in (("flake.nix", flake_url, TOOL_OUTPUT_CHAR_LIMIT), ("README.md", readme_url, TOOL_OUTPUT_CHAR_LIMIT)):
                    if dl_url:
                        try:
                            r_req = urllib.request.Request(dl_url, headers={"User-Agent": "Replica/1.0"})
                            with opener(r_req, 8, use_https_proxy=True) as r_resp:
                                txt = r_resp.read(TOOL_OUTPUT_CHAR_LIMIT).decode("utf-8", errors="replace")
                            sections.append(f"=== {label} ===\n{txt[:cap]}")
                        except Exception:
                            pass
                return "\n\n".join(sections)[:TOOL_OUTPUT_CHAR_LIMIT]
            if isinstance(data, dict) and data.get("download_url"):
                r_req = urllib.request.Request(str(data["download_url"]), headers={"User-Agent": "Replica/1.0"})
                with opener(r_req, 8, use_https_proxy=True) as r_resp:
                    txt = r_resp.read(TOOL_OUTPUT_CHAR_LIMIT).decode("utf-8", errors="replace")
                return f"=== {owner}/{repo_name}/{subpath} ===\n{txt[:TOOL_OUTPUT_CHAR_LIMIT]}"
        except Exception:
            pass

    try:
        req = urllib.request.Request(raw_url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Replica/1.0"})
        with opener(req, 10, use_https_proxy=True) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = resp.read(TOOL_OUTPUT_CHAR_LIMIT)
        text = raw_bytes.decode("utf-8", errors="replace")
        if "html" in ctype or "<html" in text[:400].lower():
            text = _html_to_text(text)
        return f"=== {raw_url} ===\n{text[:TOOL_OUTPUT_CHAR_LIMIT]}" if text.strip() else f"Страница {raw_url} не содержит текста."
    except Exception as err:
        return f"Ошибка загрузки {raw_url}: {err}"


_READONLY_PURE_BINS = {
    "qmllint", "ldd", "strings", "file", "readelf", "objdump", "nm",
    "stat", "readlink", "realpath", "which", "type", "uname", "lscpu",
    "lsblk", "lsusb", "lspci", "free", "df", "uptime", "ps", "pgrep",
    "id", "groups", "env", "printenv", "locale", "wc", "head", "tail",
    "diff", "sha256sum", "md5sum", "hunspell", "fc-list", "fc-match",
}

def _validate_readonly_argv(args: list[str]) -> str:
    if not args:
        return "Пустая команда."
    bin_name = os.path.basename(args[0])
    sub = args[1] if len(args) > 1 else ""
    if bin_name in _READONLY_PURE_BINS:
        return ""
    if bin_name == "nix":
        clean_args = [a for a in args[1:] if not a.startswith("-")]
        op = clean_args[0] if clean_args else ""
        sub_op = clean_args[1] if len(clean_args) > 1 else ""
        if op in {"eval", "path-info", "derivation", "show-derivation", "search"}:
            return ""
        if op == "flake" and sub_op in {"metadata", "show", "check", "info"}:
            return ""
        return "Для nix в run_readonly разрешены только eval, path-info, show-derivation, search и flake metadata/show/check."
    if bin_name == "nix-instantiate":
        if any(f in args[1:] for f in ("--parse", "--eval")):
            return ""
        return "Для nix-instantiate разрешены только --parse и --eval."
    if bin_name == "niri":
        if sub == "validate":
            return ""
        if sub == "msg" and len(args) > 2 and args[2] in {"outputs", "windows", "workspaces", "focused-output", "focused-window", "layers", "version"}:
            return ""
        return "Для niri в run_readonly разрешены только validate и read-only запросы msg."
    if bin_name == "git":
        clean_args = [a for a in args[1:] if not a.startswith("-")]
        git_sub = clean_args[0] if clean_args else ""
        if git_sub in {"status", "diff", "log", "show", "branch", "tag", "rev-parse", "ls-files", "ls-remote"}:
            return ""
        return "Для git в run_readonly разрешены только status, diff, log, show, branch, tag, rev-parse, ls-files, ls-remote."
    if bin_name == "systemctl":
        clean_args = [a for a in args[1:] if not a.startswith("-")]
        sc_sub = clean_args[0] if clean_args else ""
        if sc_sub in {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files", "list-timers", "cat", "show"}:
            return ""
        return "Для systemctl в run_readonly разрешены только status, is-*, list-*, cat и show."
    if bin_name == "journalctl":
        return ""
    if bin_name in {"python", "python3"}:
        if sub in {"-V", "--version"} or (sub == "-m" and len(args) > 2 and args[2] in {"py_compile", "ast", "json.tool"}):
            return ""
        return "Для python в run_readonly разрешены только -m py_compile/ast/json.tool и --version."
    if bin_name == "go":
        if sub in {"vet", "version", "env", "list", "doc"}:
            return ""
        return "Для go в run_readonly разрешены только vet, version, env, list, doc."
    if bin_name == "cargo":
        if sub in {"check", "metadata", "--version"}:
            return ""
        return "Для cargo в run_readonly разрешены только check, metadata, --version."
    if bin_name == "docker":
        if sub in {"ps", "images", "info", "version", "inspect", "logs"}:
            return ""
        return "Для docker в run_readonly разрешены только ps, images, info, version, inspect, logs."
    return f"Команда \x27{bin_name}\x27 не входит в read-only проверки; для просмотра файлов используй read_file/list_dir."

def run_readonly(cmd: str, env_overrides: dict | None = None) -> str:
    raw_cmd = str(cmd or "").strip()
    if not raw_cmd:
        return "Команда пуста."
    if any(op in raw_cmd for op in ("&&", "||", ";", "|", "`", "$(", ">", "<")):
        return "В run_readonly запрещены shell-операторы (&&, |, ;, >, <) — передавай одну прямую команду."
    try:
        args = shlex.split(raw_cmd)
    except ValueError as err:
        return f"Ошибка разбора команды: {err}"
    if err_msg := _validate_readonly_argv(args):
        return err_msg
    run_env = os.environ.copy()
    if isinstance(env_overrides, dict):
        for k, v in env_overrides.items():
            if isinstance(k, str) and isinstance(v, str) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", k):
                run_env[k] = v
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=12, check=False, env=run_env)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Команда {raw_cmd} не выполнена: {error}"
    out = (result.stdout or "").strip()
    err = (result.stderr or "").strip()
    combined = "\n".join(part for part in (out, err) if part).strip()
    if not combined:
        combined = f"Команда завершилась с кодом {result.returncode}."
    elif result.returncode:
        combined = f"Код {result.returncode}:\n{combined}"
    return combined[:TOOL_OUTPUT_CHAR_LIMIT]
