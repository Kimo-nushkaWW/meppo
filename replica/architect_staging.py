"""Validation, staging, and installation of architect changes."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import io
import textwrap
import tokenize
import threading
import time

try:
    from .capability_broker import run_installed_plugins as _run_installed_plugins
    from .architect_validation import ValidationError, source_snapshot, validate_proposal
    from .architect_tools import REPO_DIR, STATE_DIR, _file_sha256, _is_binary_file, _resolve_repo_file
except ImportError:
    from capability_broker import run_installed_plugins as _run_installed_plugins
    from architect_validation import ValidationError, source_snapshot, validate_proposal
    from architect_tools import REPO_DIR, STATE_DIR, _file_sha256, _is_binary_file, _resolve_repo_file


BACKUPS_DIR = os.path.join(STATE_DIR, "backups")
EVOLUTION_LOG_FILE = os.path.join(STATE_DIR, "evolution_log.json")
PLUGINS_DIR = os.path.join(STATE_DIR, "plugins")
CUSTOM_MODULES_FILE = os.path.join(STATE_DIR, "custom_modules.json")
_CHANGE_LOCK = threading.RLock()
_RUNTIME_CORE_FILES = frozenset({
    "architect_engine.py", "architect_staging.py", "architect_tools.py",
    "voice_worker.py", "runtime_server.py", "capability_broker.py",
})


def _backup_existing(path: Path) -> str:
    """Create and verify a state backup before a non-staged write."""
    if not path.exists():
        return ""
    backups = Path(_cfg("BACKUPS_DIR", BACKUPS_DIR))
    backups.mkdir(parents=True, exist_ok=True)
    source_hash = _file_sha256(str(path))
    backup = backups / f"{path.name}.{time.time_ns()}.bak"
    shutil.copy2(path, backup)
    if _file_sha256(str(backup)) != source_hash:
        backup.unlink(missing_ok=True)
        raise OSError(f"Не удалось проверить бэкап {path.name}.")
    return str(backup)


def _atomic_write(path: Path, content: str) -> str:
    """Write UTF-8 bytes atomically and return the installed SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="wb", delete=False) as target:
        temp_path = Path(target.name)
        target.write(data)
        target.flush()
        os.fsync(target.fileno())
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
    installed = _file_sha256(str(path))
    expected = hashlib.sha256(data).hexdigest()
    if installed != expected:
        raise OSError(f"Контрольная сумма записи {path.name} не совпала.")
    return installed


def _engine_module():
    package = __package__
    return sys.modules.get(f"{package}.architect_engine" if package else "architect_engine")


def _cfg(name: str, default):
    engine = _engine_module()
    value = getattr(engine, name, default) if engine is not None else default
    return default if value is globals().get(name) else value


def _diff_preview(rel_path: str, old_text: str, new_text: str) -> str:
    diff = difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), fromfile=f"a/{rel_path}", tofile=f"b/{rel_path}", n=0, lineterm="")
    changed = [line for line in diff if (line.startswith("-") and not line.startswith("---")) or (line.startswith("+") and not line.startswith("+++"))]
    return ("\n".join(changed) or "(без изменений)")[:350]


def _first_nonempty(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _format_python_syntax_error(source_code: str, error: SyntaxError) -> str:
    line_no = error.lineno or 1
    lines = source_code.splitlines()
    lo = max(0, line_no - 3)
    hi = min(len(lines), line_no + 5)
    snippet = "\n".join(f"{index + 1}: {lines[index]}" for index in range(lo, hi))
    return f"Ошибка синтаксиса Python на строке {line_no}: {error.msg}\nФрагмент с ошибкой:\n{snippet}"


def _write_error(path: str) -> str:
    base = os.path.realpath(_cfg("REPO_DIR", REPO_DIR))
    home = os.path.realpath(os.path.expanduser("~"))
    if os.path.islink(path) and os.path.realpath(path).startswith("/nix/store/"):
        return f"Файл {os.path.basename(path)} управляется Home Manager (/nix/store) — редактируй исходный модуль в репозитории."
    resolved = os.path.realpath(path)
    if resolved == "/nix/store" or resolved.startswith("/nix/store/"):
        return "Файлы /nix/store управляются Nix и недоступны для записи."
    if resolved.startswith(("/etc/", "/usr/", "/run/current-system/")) and resolved.endswith(".nix"):
        return "Системные .nix-файлы защищены; меняй исходную пользовательскую конфигурацию."
    if os.path.basename(resolved) in {"configuration.nix", "hardware-configuration.nix", "flake.lock", "architect_validation.py"}:
        return f"Файл {os.path.basename(resolved)} защищён от правок Replica."
    if resolved == base or resolved.startswith(base + os.sep):
        relative = Path(os.path.relpath(resolved, base))
        if not relative.parts or relative.parts[0] in {"..", ".git", ".aws", ".codex", ".agents"}:
            return "Путь выходит за пределы доступных для правки файлов."
        if relative.name in _RUNTIME_CORE_FILES:
            return f"Файл {relative.name} относится к ядру рантайма и защищён от автоправок."
        return ""
    if resolved == home or resolved.startswith(home + os.sep):
        blocked_dirs = [
            os.path.join(home, ".config", "replica"),
            os.path.join(home, ".ssh"),
            os.path.join(home, ".gnupg"),
            os.path.join(home, ".pki"),
            os.path.join(home, ".aws"),
            os.path.join(home, ".kube"),
            os.path.join(home, ".codex"),
            os.path.join(home, ".agents"),
        ]
        for bdir in blocked_dirs:
            if resolved == bdir or resolved.startswith(bdir + os.sep):
                return "Путь относится к защищённым настройкам/ключам."
        bname = os.path.basename(resolved).lower()
        if bname.startswith(".env") or bname.endswith((".pem", ".key")) or bname.startswith(("id_rsa", "id_ed25519")) or any(w in bname for w in ("secret", "token", "credential", "password")):
            return f"Файл {os.path.basename(resolved)} защищён от правок Replica."
        return ""
    return "Путь выходит за пределы домашнего каталога пользователя."


def _is_custom_qml(path: str) -> bool:
    candidate = Path(path)
    return candidate.suffix.casefold() == ".qml" and candidate.name.startswith("Custom")


def _qml_offscreen_error(path: str, content: str) -> str:
    """Require a real offscreen load/render before installing Custom*.qml."""
    if not _is_custom_qml(path):
        return ""
    try:
        try:
            from . import freefall
        except ImportError:
            import freefall
        root = Path(_cfg("REPO_DIR", REPO_DIR)).resolve()
        try:
            rel_name = Path(path).resolve().relative_to(root).as_posix()
        except ValueError:
            rel_name = Path(path).name
        result = freefall.sandbox_qml_content(rel_name, content)
    except Exception as error:
        return f"Обязательная offscreen-проверка {Path(path).name} не запустилась: {error}"
    if not result.get("ok"):
        lint = result.get("lint") or {}
        render = result.get("render") or {}
        detail = "\n".join(part for part in (
            str(result.get("error") or ""),
            str(lint.get("stderr") or lint.get("stdout") or "")[-1200:],
            str(render.get("stderr") or render.get("stdout") or "")[-2000:],
        ) if part.strip())
        return f"Offscreen-проверка {Path(path).name} не прошла до выката:\n{detail[:4000]}"
    vision = str(result.get("vision") or "").lower()
    if any(marker in vision for marker in ("критическ", "обрезан", "перекрыва", "пустой экран", "нечитаем")):
        return f"Визуальный аудит {Path(path).name} нашёл дефект до выката: {str(result.get('vision'))[:1000]}"
    return ""


def _validate_source(path: str, content: str) -> str:
    extension = Path(path).suffix
    if extension == ".py":
        try:
            compile(content, path, "exec")
        except SyntaxError as error:
            return _format_python_syntax_error(content, error)
        return ""
    if extension == ".json":
        try:
            json.loads(content)
        except ValueError as error:
            return f"Ошибка JSON: {error}"
        return ""
    if extension == ".qml":
        delegate_match = re.search(r"delegate\s*:\s*(?:Rectangle|Item|Row|Column|MouseArea)\s*\{[^{}]{0,400}Layout\.preferredHeight", content, re.S)
        if delegate_match:
            line_no = content.count("\n", 0, delegate_match.start()) + 1
            return f"Ошибка QML (строка {line_no}): внутри delegate у ListView нельзя использовать Layout.preferredHeight (ListView игнорирует Layout.* и высота элементов станет 0). Используй явный height!"
        for comp_id in re.findall(r"\bComponent\s*\{\s*id\s*:\s*([a-z][A-Za-z0-9_]*)", content):
            tag = comp_id[0].upper() + comp_id[1:]
            tag_match = re.search(rf"\b{tag}\s*\{{", content)
            if tag_match:
                line_no = content.count("\n", 0, tag_match.start()) + 1
                return f"Ошибка QML (строка {line_no}): Component {{ id: {comp_id} }} нельзя вызывать как тег {tag} {{ }} (он не является QML-типом). Используй inline-элемент, Repeater или Loader."
    commands = {
        ".qml": ("qmllint", "-E"),
        ".kdl": ("niri", "validate", "-c"),
        ".nix": ("nix-instantiate", "--parse"),
    }
    argv = commands.get(extension)
    if argv is None:
        return ""
    if not shutil.which(argv[0]):
        return f"Валидатор {argv[0]} недоступен в PATH Replica."
    parent = Path(path).parent
    # Preserve relative imports and KDL includes for existing directories.
    def _lint_cmd() -> list[str]:
        cmd = list(argv)
        if extension == ".qml":
            paths = [p for p in os.environ.get("QML_IMPORT_PATH", "").split(":") if p]
            qs_bin = shutil.which("quickshell")
            if qs_bin:
                try:
                    raw_bin = Path(qs_bin).read_bytes()
                    for m in re.findall(rb"/nix/store/[^\x00:\x22\x27]+/lib/qt-6/qml", raw_bin):
                        d = m.decode("utf-8", errors="ignore")
                        if d not in paths and os.path.isdir(d):
                            paths.append(d)
                except OSError:
                    pass
            for d in paths:
                cmd.extend(["-I", d])
        return cmd

    def _clean_lint_lines(text: str) -> list[str]:
        cleaned = re.sub(r"\x1b\[[0-9;]*m", "", text or "").strip()
        out_lines = []
        skip_prefixes = (
            "Two plugins named ",
            "Using import directories passed from environment variable ",
        )
        for line in cleaned.splitlines():
            if any(line.startswith(prefix) for prefix in skip_prefixes):
                continue
            if "is not creatable" in line and ("PanelWindow" in line or "WlrLayershell" in line or "Region" in line):
                continue
            out_lines.append(line)
        return out_lines

    def _lint_fingerprints(lines: list[str], fname: str, src_text: str) -> tuple[list[str], dict[tuple[str, str], int], dict[tuple[str, str], str]]:
        errors = []
        counts: dict[tuple[str, str], int] = {}
        samples: dict[tuple[str, str], str] = {}
        src_lines = src_text.splitlines()
        escaped = re.escape(fname)
        for line in lines:
            if line.startswith("Error:"):
                errors.append(line)
            elif line.startswith("Warning:"):
                m = re.search(rf"{escaped}:(\d+):\d+:", line)
                line_no = int(m.group(1)) if m else 0
                code_snippet = src_lines[line_no - 1].strip() if 1 <= line_no <= len(src_lines) else ""
                norm = re.sub(rf"{escaped}:\d+:\d+:", "<file>:", line).strip()
                key = (norm, code_snippet)
                counts[key] = counts.get(key, 0) + 1
                samples.setdefault(key, line)
        return errors, counts, samples

    lint_argv = _lint_cmd()
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=extension,
            prefix=".replica-check-", dir=parent if parent.is_dir() else None,
        ) as candidate:
            candidate.write(content)
            candidate.flush()
            result = subprocess.run([*lint_argv, candidate.name], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as error:
        return f"Сбой валидатора {argv[0]}: {error}"
    if result.returncode:
        filtered = _clean_lint_lines(result.stderr or result.stdout)
        if extension == ".qml":
            cand_name = os.path.basename(candidate.name)
            errors, new_fp, new_samples = _lint_fingerprints(filtered, cand_name, content)
            if not errors and not new_fp:
                return ""
            target_file = Path(path)
            if not errors and target_file.is_file():
                try:
                    orig_text = target_file.read_text(encoding="utf-8")
                    orig_res = subprocess.run([*lint_argv, str(target_file)], capture_output=True, text=True, timeout=10)
                    orig_lines = _clean_lint_lines(orig_res.stderr or orig_res.stdout)
                    _, orig_fp, _ = _lint_fingerprints(orig_lines, target_file.name, orig_text)
                    added = [new_samples[k] for k, v in new_fp.items() if v > orig_fp.get(k, 0)]
                    if not added:
                        return ""
                    return f"Ошибка {argv[0]} (новые замечания в изменённом коде):\n" + "\n".join(added)[:1200]
                except (OSError, subprocess.SubprocessError):
                    pass
        output = "\n".join(filtered).strip()
        if not output:
            return ""
        return f"Ошибка {argv[0]}:\n{output[:1200]}"
    return ""

def validate_and_stage_config(rel_path: str, old_text: str = "", new_text: str = "",
                              start_line: int | None = None, end_line: int | None = None,
                              insert_after_line: int | None = None,
                              create_file: bool = False,
                              source_override: str | None = None,
                              *, defer_validation: bool = False) -> tuple[bool, str, str, str]:
    if not all(isinstance(value, str) for value in (rel_path, old_text, new_text)) or not rel_path.strip():
        return False, "Путь и содержимое правки должны быть строками.", "", ""
    if re.search(r"^\s*\.\.\.\s*$", old_text, re.MULTILINE) or "existing code" in old_text:
        return False, "Запрещено использовать заглушки '...' в old_text! Не сокращай блок пропусками — возьми из read_file только 3-6 точных соседних строк подряд вокруг места правки. Укажи реальную строку или ключевое слово (например 'Mod+D').", "", ""
    destructive = "Запрещено удалять существующие импорты и писать заглушки; вставь новый код рядом с опорной строкой"
    if any(marker in new_text for marker in ("# Ваш код", "# TODO", "# Здесь", "pass  #")):
        return False, destructive, "", ""
    if os.path.basename(rel_path) in {"architect_engine.py", "architect_staging.py"} and any(
        name in old_text for name in ("def validate_and_stage_config", "def apply_staged_config", "def check_staged_source")
    ):
        return False, "Запрещено изменять функции ядра безопасности (валидатор и бэкапы)!", "", ""
    repo_root = os.path.abspath(_cfg("REPO_DIR", REPO_DIR))
    if any(p in new_text.lower() for p in ("continues as previously", "rest of the code", "existing code", "остальной код")):
        return False, "Нельзя оставлять комментарии-заглушки вместо реального кода! Пиши полный рабочий код.", "", ""
    if os.path.basename(rel_path) in {"voice_worker.py", "runtime_server.py"} and any(cli in new_text for cli in ("pactl", "wpctl", "nmcli", "bluetoothctl", "pw-cat", "pw-cli", "pw-loopback")):
        return False, f"Архитектурная ошибка: не размещай вызовы системных утилит (pactl/nmcli/bluetoothctl/pw-cli/pw-loopback и др.) в маршрутизаторе {rel_path}. Найди профильный модуль в README.md (например tts_engine.py для аудио) и реализуй логику там!", "", ""
    if create_file:
        raw_c = rel_path.strip()
        if raw_c.startswith("~/") or raw_c.startswith("/"):
            candidate = os.path.abspath(os.path.expanduser(raw_c))
        else:
            candidate = os.path.abspath(os.path.join(repo_root, raw_c))
            if os.path.commonpath([repo_root, candidate]) != repo_root:
                return False, f"Ошибка валидации: путь '{rel_path}' выходит за пределы репозитория.", "", ""
        if error := _write_error(candidate):
            return False, error, "", ""
        if os.path.lexists(candidate):
            return False, f"Файл '{rel_path}' уже существует; create_file допускается только для нового файла.", "", ""
        if _is_binary_file(candidate):
            return False, f"Файл '{rel_path}' не является поддерживаемым текстовым файлом.", "", ""
        if not defer_validation and (error := _validate_source(candidate, new_text)):
            return False, error, "", ""
        return True, candidate, new_text, ""
    full_path = _resolve_repo_file(rel_path)
    if not full_path:
        return False, f"Ошибка валидации: путь '{rel_path}' не является доступным файлом внутри $HOME.", "", ""
    if error := _write_error(full_path):
        return False, error, "", ""
    full_path = os.path.realpath(full_path)
    if _is_binary_file(full_path):
        return False, f"Файл '{rel_path}' бинарный и не может быть отредактирован как текст.", "", ""
    try:
        source_bytes = Path(full_path).read_bytes()
        content = source_override if source_override is not None else source_bytes.decode("utf-8")
    except (OSError, UnicodeError) as error:
        return False, f"Не удалось прочитать {rel_path}: {error}", "", ""
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    replaced = old_text
    lines = content.splitlines(keepends=True)
    line_mode = start_line is not None or end_line is not None
    if insert_after_line is not None and line_mode:
        return False, "Укажи либо insert_after_line, либо start_line/end_line, но не оба режима сразу.", "", ""
    if insert_after_line is not None:
        if isinstance(insert_after_line, bool) or not isinstance(insert_after_line, int) or not 0 <= insert_after_line <= len(lines):
            return False, f"Некорректная строка вставки {insert_after_line} в {rel_path}; допустимо 0..{len(lines)}.", "", ""
        if insert_after_line and lines[insert_after_line - 1].rstrip("\r\n").rstrip().endswith(":") and re.match(r"^(elif\s|else\s*:|except(?:\s|:)|finally\s*:)", _first_nonempty(new_text)):
            return False, f"Строка {insert_after_line} — заголовок блока с ':'. Нельзя вставлять ветку elif/else сразу после заголовка; вставь код после последней строки предыдущей ветки или используй start_line..end_line", "", ""
        if insert_after_line and rel_path.endswith(".py"):
            depth = 0
            try:
                for tok in tokenize.generate_tokens(io.StringIO("".join(lines[:insert_after_line])).readline):
                    if tok.type == tokenize.OP and tok.string in ("(", "["):
                        depth += 1
                    elif tok.type == tokenize.OP and tok.string in (")", "]"):
                        depth -= 1
            except tokenize.TokenError:
                depth = 1
            if depth > 0:
                return False, f"Строка {insert_after_line} в {rel_path} находится внутри незакрытой скобки ( или [ — укажи строку после закрывающей скобки или используй start_line..end_line.", "", ""
        reference = next((line for line in reversed(lines[:insert_after_line]) if line.strip()), "")
        indent = reference[:len(reference) - len(reference.lstrip())]
        if reference.rstrip("\r\n").rstrip().endswith(":"):
            indent += "    "
        elif reference.lstrip().startswith((")", "]", "}")):
            next_ref = next((line for line in lines[insert_after_line:] if line.strip()), "")
            if next_ref and len(next_ref) - len(next_ref.lstrip()) < len(indent):
                indent = next_ref[:len(next_ref) - len(next_ref.lstrip())]
        insertion = textwrap.indent(textwrap.dedent(new_text).strip("\n"), indent)
        if insertion and not insertion.endswith(("\n", "\r")):
            insertion += "\n"
        if insert_after_line and lines[insert_after_line - 1] and not lines[insert_after_line - 1].endswith(("\n", "\r")):
            lines[insert_after_line - 1] += "\n"
        lines[insert_after_line:insert_after_line] = [insertion]
        updated = "".join(lines)
    elif line_mode:
        if isinstance(start_line, bool) or isinstance(end_line, bool) or not isinstance(start_line, int) or not isinstance(end_line, int) or not 1 <= start_line <= end_line <= len(lines):
            return False, f"Некорректный диапазон строк {start_line}..{end_line} в {rel_path}; допустимо 1..{len(lines)}.", "", ""
        replaced = "".join(lines[start_line - 1:end_line])
        source_line = replaced.rstrip("\r\n")
        if start_line == end_line and any(marker in source_line for marker in ("def ", "class ", "if ", "elif ", "self.")) and len(new_text.splitlines()) > 1 and source_line not in new_text.splitlines():
            return False, f"Строка {start_line} будет удалена! Для вставки нового кода после неё используй insert_after_line: {start_line}", "", ""
        reference = next((line for line in lines[start_line - 1:end_line] if line.strip()), next((line for line in lines[end_line:end_line + 5] if line.strip()), ""))
        base_indent = reference[:len(reference) - len(reference.lstrip(" "))]
        nonempty_lines = [line for line in new_text.splitlines() if line.strip()]
        min_indent = min((len(line) - len(line.lstrip(" ")) for line in nonempty_lines), default=0)
        replacement = new_text.strip("\n")
        if replacement and min_indent != len(base_indent):
            replacement = textwrap.indent(textwrap.dedent(replacement), base_indent)
        if replaced.endswith(("\n", "\r")) and replacement and not replacement.endswith(("\n", "\r")):
            replacement += "\n"
        lines[start_line - 1:end_line] = [replacement]
        updated = "".join(lines)
    elif rel_path.endswith(".md") and not old_text:
        return True, full_path, content.rstrip() + "\n\n" + new_text.strip() + "\n", source_hash
    elif len(old_text.strip()) < 6:
        return False, f"Ошибка в {rel_path}: поле old_text пустое! В коде запрещено вставлять через пустой old_text. Скопируй в old_text 1–2 реальные существующие строки из прочитанного файла (например, соседний блок 'if' или начало функции), а в new_text верни эти же строки вместе с твоим новым кодом!", "", ""
    elif content.count(old_text) == 1:
        updated = content.replace(old_text, new_text, 1)
    elif content.count(old_text) == 0:
        target_line = next((l.strip() for l in old_text.splitlines() if l.strip()), "")
        file_lines = content.splitlines()
        near = difflib.get_close_matches(target_line, [l.strip() for l in file_lines if l.strip()], n=3, cutoff=0.45) if target_line else []
        hints = []
        for m in near:
            for idx, fl in enumerate(file_lines, 1):
                if fl.strip() == m:
                    hints.append(f"{idx}: {fl}")
                    break
        hint_block = ("\nПохожие строки в файле:\n" + "\n".join(hints)) if hints else ""
        return False, f"Фрагмент old_text не найден в {rel_path} (0 совпадений). Сверь точные символы/отступы или используй start_line и end_line.{hint_block}", "", ""
    else:
        return False, f"Фрагмент в {rel_path} встречается {content.count(old_text)} раз — добавь пару соседних строк или используй start_line и end_line из read_file.", "", ""
    import_pattern = r"^\s*(?:import\s+|from\s+.+\s+import\s+)"
    if len(re.findall(import_pattern, replaced, re.MULTILINE)) > len(re.findall(import_pattern, new_text, re.MULTILINE)):
        return False, destructive, "", ""
    if not defer_validation and (error := _validate_source(full_path, updated)):
        return False, error, "", ""
    return True, full_path, updated, source_hash


def _read_evolution_log() -> list:
    log_path = Path(_cfg("EVOLUTION_LOG_FILE", EVOLUTION_LOG_FILE))
    try:
        entries = json.loads(log_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("Некорректный журнал изменений.")
    return entries


def _write_evolution_log(entries: list) -> None:
    log_path = Path(_cfg("EVOLUTION_LOG_FILE", EVOLUTION_LOG_FILE))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # The evolution journal has no FileView reader.
    with tempfile.NamedTemporaryFile(dir=log_path.parent, mode="w", encoding="utf-8", delete=False) as target:
        temp_path = Path(target.name)
        try:
            json.dump(entries, target, ensure_ascii=False, indent=2)
            target.flush()
            os.fsync(target.fileno())
            os.replace(temp_path, log_path)
        finally:
            temp_path.unlink(missing_ok=True)


def check_staged_source(full_path: str, source_sha256: str) -> str:
    if error := _write_error(full_path):
        return error
    if os.path.realpath(full_path) != full_path:
        return f"Путь {os.path.basename(full_path)} изменился после проверки."
    if source_sha256 == "" and not os.path.lexists(full_path):
        return ""
    if isinstance(source_sha256, str) and source_sha256 and os.path.isfile(full_path):
        try:
            if _file_sha256(full_path) == source_sha256:
                return ""
        except OSError:
            pass
    return f"Файл {os.path.basename(full_path)} изменился после проверки."


def validate_staged_changes(staged, cancel=None, user_text=""):
    root = Path(_cfg("REPO_DIR", REPO_DIR)).resolve()
    for _, path, _, source_hash in staged:
        if error := check_staged_source(path, source_hash):
            raise ValidationError("Исходники", error)
    return validate_proposal(root, staged, _validate_source, cancel, user_text=user_text)


def _restore_entries(entries, verified=()):
    completed = {entry["file"] for entry in verified}
    failures = []
    for entry in reversed(entries):
        path = Path(entry["file"])
        try:
            if path.resolve() != path:
                raise OSError(f"путь {path.name} изменился")
            if entry["file"] in completed and _file_sha256(path) != entry["installed_sha256"]:
                raise OSError(f"{path.name} изменён после записи")
            if entry["backup_path"]:
                shutil.copyfile(entry["backup_path"], path)
            else:
                path.unlink(missing_ok=True)
        except OSError as error:
            failures.append(str(error))
    if failures:
        raise OSError(", ".join(failures))


def apply_staged_changes(staged, fingerprint=None, cancel=None) -> tuple[bool, str]:
    """Apply all files as one operation and verify the installed bytes."""
    if not staged:
        return False, "Нет правок для применения."
    with _CHANGE_LOCK:
        written = []
        touched = []
        backups = Path(_cfg("BACKUPS_DIR", BACKUPS_DIR))
        try:
            for _, path, _, source_hash in staged:
                if error := check_staged_source(path, source_hash):
                    raise ValidationError("Исходники", error)
                if error := _write_error(path):
                    raise ValidationError("Права записи", error)
            root = Path(_cfg("REPO_DIR", REPO_DIR)).resolve()
            if fingerprint is None:
                fingerprint, _ = validate_staged_changes(staged, cancel)
            if fingerprint != source_snapshot(root, staged, cancel):
                raise ValidationError("Исходники", "Зависимости изменились после проверки. Нужна новая проверка патча.")

            history = _read_evolution_log()
            batch = str(time.time_ns())
            for index, (_, path, content, source_hash) in enumerate(staged):
                if cancel is not None and cancel.is_set():
                    raise ValidationError("cancelled", "Применение отменено пользователем.")
                if error := check_staged_source(path, source_hash):
                    raise ValidationError("Исходники", error)
                if error := _write_error(path):
                    raise ValidationError("Права записи", error)
                if error := _qml_offscreen_error(path, content):
                    raise ValidationError("QML sandbox", error)
                data = content.encode("utf-8")
                backup = ""
                if source_hash:
                    backups.mkdir(parents=True, exist_ok=True)
                    backup = str(backups / f"{Path(path).name}.{batch}.{index}.bak")
                    shutil.copy2(path, backup)
                    if _file_sha256(backup) != source_hash:
                        raise ValidationError("Исходники", f"{Path(path).name} изменился при создании бэкапа.")
                else:
                    Path(path).parent.mkdir(parents=True, exist_ok=True)
                entry = {
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "batch": batch, "file": path, "backup_path": backup,
                    "source_sha256": source_hash, "installed_sha256": hashlib.sha256(data).hexdigest(),
                    "rollback_command": f"cp -- {shlex.quote(backup)} {shlex.quote(path)}" if backup else "",
                }
                with open(path, "r+b" if source_hash else "xb") as target:
                    if source_hash and hashlib.sha256(target.read()).hexdigest() != source_hash:
                        raise ValidationError("Исходники", f"{Path(path).name} изменился перед записью.")
                    touched.append(entry)
                    target.seek(0)
                    target.write(data)
                    target.truncate()
                    target.flush()
                    os.fsync(target.fileno())
                written.append(entry)

            for entry in written:
                if _file_sha256(entry["file"]) != entry["installed_sha256"]:
                    raise ValidationError("Проверка записи", f"Контрольная сумма не совпала: {entry['file']}")

            entries = history + written
            start = max(0, len(entries) - max(100, len(written)))
            while start and entries[start].get("batch") and entries[start - 1].get("batch") == entries[start]["batch"]:
                start += 1
            _write_evolution_log(entries[start:])
        except (ValidationError, OSError, ValueError) as error:
            try:
                _restore_entries(touched, written)
            except OSError as restore_error:
                return False, f"Сбой применения: {error}. Не удалось завершить откат: {restore_error}. Бэкапы: {backups}."
            return False, f"{error} Применение отменено." + (" Правки откатились." if touched else "")

    names = ", ".join(Path(entry["file"]).name for entry in written)
    return True, f"Записано и проверено: {names}."


def apply_staged_config(full_path: str, updated_content: str, source_sha256: str) -> str:
    return apply_staged_changes([(full_path, full_path, updated_content, source_sha256)])[1]


def save_validated_plugin(name: str, code: str) -> tuple[bool, str]:
    safe_name = re.sub(r"[^a-zA-Z0-9_]", "", name.lower()) or "custom_plugin"
    try:
        compile(code, name, "exec")
    except SyntaxError as error:
        return False, f"Синтаксическая ошибка в сгенерированном коде: {error}"
    plugins_dir = _cfg("PLUGINS_DIR", PLUGINS_DIR)
    plugin_path = Path(plugins_dir) / f"{safe_name}.py"
    backup = ""
    try:
        backup = _backup_existing(plugin_path)
        _atomic_write(plugin_path, code)
    except OSError as error:
        if backup:
            try:
                shutil.copyfile(backup, plugin_path)
            except OSError:
                pass
        return False, f"Не удалось сохранить плагин: {error}"
    return True, f"Плагин '{safe_name}.py' проверен и подключён!"


def run_installed_plugins(text: str) -> dict | None:
    return _run_installed_plugins(text, _cfg("PLUGINS_DIR", PLUGINS_DIR))


def validate_and_save_qml(name: str, title: str, desc: str, w: int, h: int, code: str) -> tuple[bool, str]:
    safe_name = re.sub(r"[^a-zA-Z0-9]", "", name) or "Widget"
    if not all(isinstance(value, str) for value in (title, desc, code)):
        return False, "Название, описание и исходник виджета должны быть строками."
    try:
        width = max(280, min(700, int(w)))
        height = max(240, min(650, int(h)))
    except (TypeError, ValueError, OverflowError):
        return False, "Укажи числовые размеры виджета."
    root = re.sub(r"(?m)^\s*import[^\n]*|//[^\n]*|/\*.*?\*/", "", code, flags=re.S)
    if not re.match(r"\s*ColumnLayout\s*\{", root) or not re.search(r"\bsignal\s+closeRequested\s*\(", root):
        return False, "Виджет должен начинаться с ColumnLayout и объявлять сигнал closeRequested()."
    if re.search(r"\b(?:ShellRoot|PanelWindow|FloatingWindow)\s*\{", root):
        return False, "Отдельные окна не входят в контракт виджета."
    modules_dir = Path(_cfg("REPO_DIR", REPO_DIR)) / "replica" / "modules"
    filename = "Custom" + safe_name.capitalize() + ".qml"
    module_path = modules_dir / filename
    if error := _validate_source(str(module_path), code):
        return False, error
    if error := _qml_offscreen_error(str(module_path), code):
        return False, error
    modules_dir.mkdir(parents=True, exist_ok=True)
    modules_file = _cfg("CUSTOM_MODULES_FILE", CUSTOM_MODULES_FILE)
    os.makedirs(_cfg("STATE_DIR", STATE_DIR), exist_ok=True)
    try:
        with open(modules_file, "r", encoding="utf-8", errors="replace") as source:
            modules = json.load(source)
    except (OSError, json.JSONDecodeError):
        modules = []
    module_id = "custom_" + safe_name.lower()
    if not isinstance(modules, list):
        return False, "Реестр виджетов должен быть массивом."
    previous = next((module for module in modules if isinstance(module, dict) and module.get("id") == module_id), None)
    if previous and re.fullmatch(r"modules/Custom[A-Za-z0-9]+\.qml", str(previous.get("file", ""))):
        filename = str(previous["file"]).split("/")[-1]
        module_path = modules_dir / filename
    modules = [module for module in modules if isinstance(module, dict) and module.get("id") != module_id]
    if error := _write_error(str(module_path)):
        return False, error
    modules.append({"id": module_id, "name": title.upper()[:20], "desc": desc[:50], "type": "panel", "file": f"modules/{filename}", "w": width, "h": height, "enabled": True, "pinned": False})
    try:
        registry_path = Path(modules_file)
        module_backup = _backup_existing(module_path)
        registry_backup = _backup_existing(registry_path)
        try:
            _atomic_write(module_path, code)
        except OSError:
            if module_backup:
                shutil.copyfile(module_backup, module_path)
            else:
                module_path.unlink(missing_ok=True)
            raise
        try:
            _atomic_write(registry_path, json.dumps(modules, ensure_ascii=False, indent=2) + "\n")
        except OSError:
            if module_backup:
                shutil.copyfile(module_backup, module_path)
            else:
                module_path.unlink(missing_ok=True)
            if registry_backup:
                shutil.copyfile(registry_backup, registry_path)
            else:
                registry_path.unlink(missing_ok=True)
            raise
    except OSError as error:
        return False, f"Не удалось зарегистрировать виджет: {error}"
    return True, f"Виджет '{title}' проверен через qmllint и добавлен в хаб модулей!"


def rollback_last_change() -> tuple[bool, str]:
    with _CHANGE_LOCK:
        try:
            entries = _read_evolution_log()
            if not entries:
                return False, "Нет изменений для отката."
            last = entries[-1]
            batch = last.get("batch")
            split = len(entries) - 1
            while batch and split and entries[split - 1].get("batch") == batch:
                split -= 1
            previous, rollback = entries[:split], entries[split:]
            backups = Path(_cfg("BACKUPS_DIR", BACKUPS_DIR)).resolve()
            for entry in rollback:
                target, backup = entry["file"], entry["backup_path"]
                if error := _write_error(target):
                    return False, error
                if backup and (Path(backup).resolve().parent != backups or _file_sha256(backup) != entry["source_sha256"]):
                    return False, "Бэкап отсутствует или изменён."
                installed = entry.get("installed_sha256")
                if not installed or _file_sha256(target) != installed:
                    return False, f"Нельзя подтвердить версию {Path(target).name} для отката."
            _restore_entries(rollback, rollback)
            _write_evolution_log(previous)
        except (OSError, ValueError, KeyError, TypeError) as error:
            return False, f"Сбой отката: {error}"
    return True, "Откатил последнее изменение."
