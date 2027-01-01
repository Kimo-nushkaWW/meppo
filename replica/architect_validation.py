"""Validate a complete proposal in a disposable copy of its source tree."""

from collections import Counter
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time


HOST_OUTPUTS = {"sicily": {"DP-1", "DP-2"}, "ninkear": {"eDP-1"}}
HOST_CONTEXT = (
    "sicily: стационарный ПК, DP-1/DP-2. ninkear: AMD Ryzen 5 5500U, eDP-1, "
    "приоритет автономности. Сравни настройки обоих хостов. Для питания проверь "
    "modules/system/services.nix и modules/system/hardware.nix. Не выводи поддержку "
    "драйвера, governor или EPP из одного названия CPU. Используй наблюдения целевого "
    "хоста или документацию для точного ядра и драйвера."
)
HOST_EXPRESSION = """
hosts: builtins.mapAttrs (name: host:
  let
    c = host.config;
    tlp = c.services.tlp.enable;
    ppd = c.services.power-profiles-daemon.enable;
  in if tlp && ppd then
    throw ("${name}: services.tlp.enable conflicts with services.power-profiles-daemon.enable")
  else {
    system = c.system.build.toplevel.drvPath;
    inherit tlp ppd;
    inherit (c.boot) kernelParams;
    governor = c.powerManagement.cpuFreqGovernor;
    niri = c.home-manager.users.kimo.xdg.configFile."niri/config.kdl".text;
  }
) { inherit (hosts) sicily ninkear; }
"""


class ValidationError(Exception):
    def __init__(self, check, detail):
        self.check = check
        super().__init__(detail)


_BUG_MARKERS = re.compile(
    r"не\s+(?:работа\w*|переключа\w*|включа\w*)|откатыва|перестал|сломал|ошибк|fails?|broken|regress",
    re.IGNORECASE,
)
_SYSTEM_MARKERS = re.compile(
    r"питан|power.?profile|tlp|amd[_-]pstate|daemon|демон|сервис|systemd|sysfs|драйвер|governor|epp|polkit|sudo|привилег|hardware|желез",
    re.IGNORECASE,
)
_MUTATION_MARKERS = re.compile(
    r"\b(?:set_[a-z_]\w*|write|write_text|open\([^\n]*['\"]w|subprocess|systemctl|pkexec|sudo|tlp|powerprofilesctl|power-profiles|/sys/|echo\s+[^\n]*>)\b",
    re.IGNORECASE,
)
_READ_MARKERS = re.compile(r"\b(?:get_[a-z_]\w*|read|status|profile|query|read_text|cat)\b", re.IGNORECASE)


def validate_investigation(user_text, changes, evidence=None):
    """Reject patches whose shape disproves the requested root-cause work."""
    task = str(user_text or "")
    if not _BUG_MARKERS.search(task):
        return ""
    evidence = evidence if isinstance(evidence, dict) else {}
    added_parts = []
    new_parts = []
    for _, path, content, source_hash in changes:
        try:
            old = Path(path).read_text(encoding="utf-8") if source_hash else ""
        except OSError:
            old = ""
        new_parts.append(content)
        diff_lines = difflib.ndiff(old.splitlines(), content.splitlines())
        added_parts.extend(line[2:] for line in diff_lines if line.startswith("+ "))
    added = "\n".join(added_parts)
    new_text = "\n".join(new_parts)
    nix_only = bool(changes) and all(Path(path).suffix == ".nix" for _, path, _, _ in changes)
    has_build_log = bool(re.search(r"(?:cannot find -l|returned non-zero exit status|Traceback \(most recent call last\)|error: Cannot build)", task))
    system_task = bool(_SYSTEM_MARKERS.search(task)) and not nix_only and not has_build_log
    if re.search(r"\btry\s*:", added, re.IGNORECASE) and re.search(r"\bexcept\b", added, re.IGNORECASE) and not _MUTATION_MARKERS.search(added):
        return "Анти-костыль: добавлен try/except без изменения операции записи, переключения или системного вызова. Исправь первопричину и сохрани рабочую ветку обработки."
    if system_task and _READ_MARKERS.search(added) and not _MUTATION_MARKERS.search(added):
        return "Анти-костыль: при системной неисправности изменена только логика чтения/статуса. Проверь и исправь путь записи, вызов утилиты и права процесса."
    if system_task and not evidence.get("environment"):
        return "Расследование неполное: перед патчем нужна read-only диагностика target='environment' с активными демонами, утилитами, uid и правами polkit/sudo."
    environment_output = str(evidence.get("environment_output") or "").casefold()
    if system_task and not any(marker in environment_output for marker in ("power-profiles-daemon", "powerprofilesctl", "tlp", "amd_pstate", "uid=")):
        return "Расследование неполное: результат target='environment' не содержит фактов о демоне, утилите или uid целевого хоста. Повтори диагностику и учти её вывод."
    if system_task and not evidence.get("service_search"):
        return "Расследование неполное: выполни поиск по репозиторию активных демонов и прежних CLI в modules/system и replica, затем проверь всех потребителей."
    if system_task and not _MUTATION_MARKERS.search(new_text) and _READ_MARKERS.search(new_text):
        return "Патч не содержит исполняемого пути изменения системного состояния. Добавь согласованную запись/переключение и декларативные права доступа."
    return ""


def _ui_modules_summary() -> str:
    items = []
    sh_path = os.path.join(REPO_DIR, "replica", "shell.qml")
    try:
        sh_txt = open(sh_path, encoding="utf-8").read()
        for m in re.finditer(r"id:\s*\"([^\"]+)\".*?file:\s*\"([^\"]+\.qml)\"", sh_txt, re.S):
            items.append(f"{m.group(1)}->replica/{m.group(2)}")
    except OSError:
        pass
    cm_path = os.path.join(STATE_DIR, "custom_modules.json")
    try:
        for mod in json.load(open(cm_path, encoding="utf-8")):
            if isinstance(mod, dict) and mod.get("id") and mod.get("file"):
                items.append(f"{mod['id']}->replica/{mod['file']}")
    except Exception:
        pass
    return (", ".join(dict.fromkeys(items))) if items else ""

def hardware_context():
    fields = {"хост": socket.gethostname()}
    sources = {
        "драйвер CPU": "/sys/devices/system/cpu/cpufreq/policy0/scaling_driver",
        "доступные governor": "/sys/devices/system/cpu/cpufreq/policy0/scaling_available_governors",
        "режим amd_pstate": "/sys/devices/system/cpu/amd_pstate/status",
        "профили EPP": "/sys/devices/system/cpu/cpufreq/policy0/energy_performance_available_preferences",
    }
    for label, path in sources.items():
        try:
            fields[label] = Path(path).read_text().strip()
        except OSError:
            pass
    return "; ".join(f"{label}={value}" for label, value in fields.items())


def _run(argv, cancel=None, timeout=10, check=None, accepted_codes=(0,)):
    check = check or argv[0]
    if cancel is not None and cancel.is_set():
        raise ValidationError("cancelled", "Проверка отменена.")
    try:
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              encoding="utf-8", errors="replace") as proc:
            deadline = time.monotonic() + timeout
            try:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise ValidationError("cancelled", "Проверка отменена.")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ValidationError(check, f"{check}: превышено время проверки ({timeout} с).")
                    try:
                        stdout, stderr = proc.communicate(timeout=min(0.2, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if proc.poll() is None:
                    proc.kill()
            if proc.returncode not in accepted_codes:
                detail = re.sub(r"\x1b\[[0-9;]*m", "", stderr or stdout).strip()
                raise ValidationError(check, f"{check}: {detail[-100_000:] or proc.returncode}")
            return stdout
    except OSError as error:
        raise ValidationError(check, f"{check}: {error}") from error


def _split_changes(root, changes):
    repo_items, ext_items = [], []
    for item in changes:
        p = Path(item[1])
        try:
            rel = p.relative_to(root)
            repo_items.append((rel, item))
        except ValueError:
            ext_items.append((p, item))
    return repo_items, ext_items


def _scope(root, changes):
    repo_items, _ = _split_changes(root, changes)
    paths = [rel for rel, _ in repo_items]
    nix = any(path.suffix == ".nix" or (path.parts and path.parts[0] == "niri") for path in paths)
    qml = any(path.suffix == ".qml" for path in paths)
    return paths, nix, qml


def source_snapshot(root, changes, cancel=None, destination=None):
    """Hash the same paths that validators read, including local Git edits."""
    paths, nix, qml = _scope(root, changes)
    python = any(path.suffix == ".py" for path in paths)
    tracked = ""
    if nix or qml or (python and (root / ".git").exists()):
        tracked = _run(["git", "-C", str(root), "ls-files", "-z"], cancel, check="Снимок Git")
    files = set(paths)
    for name in filter(None, tracked.split("\0")):
        path = Path(name)
        if path.parts[:2] == ("replica", "state"):
            continue
        if nix or (qml and path.parts[0] == "replica") or (python and path.suffix == ".py"):
            files.add(path)

    repo_items, ext_items = _split_changes(root, changes)
    digest = hashlib.sha256()
    for ext_path, (_, _, content, source_hash) in ext_items:
        digest.update(os.fsencode(str(ext_path)) + bytes([0]) + source_hash.encode("ascii") + bytes([0]))
        digest.update(hashlib.sha256(content.encode("utf-8")).digest())
    for path, (_, _, content, source_hash) in repo_items:
        digest.update(os.fsencode(path) + b"\0" + source_hash.encode("ascii") + b"\0")
        digest.update(hashlib.sha256(content.encode("utf-8")).digest())
    for path in sorted(files):
        if cancel is not None and cancel.is_set():
            raise ValidationError("cancelled", "Проверка отменена.")
        original = root / path
        if original.resolve() != original:
            raise ValidationError("Снимок Git", f"Символическая ссылка в дереве проверки: {path}")
        try:
            data = original.read_bytes()
            exists = True
        except FileNotFoundError:
            data = b""
            exists = False
        if path not in paths:
            digest.update(os.fsencode(path) + b"\0")
            digest.update(bytes([exists]) + hashlib.sha256(data).digest())
        if destination is not None and exists:
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            shutil.copymode(original, target)
    return digest.hexdigest()


def validate_hosts(snapshot, cancel=None):
    stdout = _run([
        "nix", "--extra-experimental-features", "nix-command flakes", "eval", "--json",
        "--no-update-lock-file", "--no-write-lock-file", "--offline",
        "--option", "allow-import-from-derivation", "false",
        f"path:{snapshot}#nixosConfigurations", "--apply", HOST_EXPRESSION,
    ], cancel, timeout=180, check="NixOS sicily/ninkear")
    hosts = json.loads(stdout)
    with tempfile.TemporaryDirectory(prefix="replica-niri-") as directory:
        root = Path(directory)
        niri_source = snapshot / "niri"
        if niri_source.is_dir():
            shutil.copytree(niri_source, root, dirs_exist_ok=True)
        (root / "colors.kdl").touch()
        for name, outputs in HOST_OUTPUTS.items():
            _validate_cpu_policy(name, hosts[name])
            config = hosts[name]["niri"]
            _validate_outputs(name, config, outputs)
            rendered = root / "config.kdl"
            rendered.write_text(config, encoding="utf-8")
            _run(["niri", "validate", "-c", str(rendered)], cancel, check=f"Niri {name}")
            hosts[name]["_digest"] = hashlib.sha256(json.dumps(hosts[name], sort_keys=True).encode()).hexdigest()
            del hosts[name]["niri"]
    return hosts


def _validate_cpu_policy(name, config):
    # Active amd-pstate exposes the performance and powersave governors.
    modes = {arg.partition("=")[2] for arg in config["kernelParams"] if arg.startswith("amd_pstate=")}
    if len(modes) > 1:
        raise ValidationError("Политика CPU", f"{name}: конфликт параметров amd_pstate {sorted(modes)}.")
    governor = config["governor"]
    if modes == {"active"} and governor and governor not in {"performance", "powersave"}:
        raise ValidationError("Политика CPU", f"{name}: amd_pstate=active несовместим с governor={governor}.")


def _validate_outputs(name, config, expected):
    declared = set(re.findall(r'(?m)^\s*output\s+"([^"]+)"', config))
    routed = set(re.findall(r'(?m)^\s*open-on-output\s+"([^"]+)"', config))
    if declared != expected or routed - expected:
        raise ValidationError("Niri outputs", f"{name}: ожидаются {sorted(expected)}, "
                              f"объявлены {sorted(declared)}, направления окон {sorted(routed)}.")


def _qml_dependents(snapshot, changed):
    """Find QML consumers of the changed component names in the local tree."""
    files = {path.relative_to(snapshot): path.read_text(encoding="utf-8")
             for path in (snapshot / "replica").rglob("*.qml")}
    affected = set(changed)
    frontier = set(changed)
    while frontier:
        names = "|".join(re.escape(path.stem) for path in sorted(frontier))
        pattern = re.compile(r"\b(?:" + names + r")\s*\{")
        frontier = {path for path, text in files.items() if path not in affected and pattern.search(text)}
        affected.update(frontier)
    return sorted(affected)


def _qml_diagnostics(snapshot, paths, cancel):
    if not paths:
        return Counter()
    stdout = _run(
        ["qmllint", "-E", "--ignore-settings", "--json", "-", *[str(snapshot / path) for path in paths]],
        cancel, timeout=20, check="qmllint", accepted_codes=(0, 1, 2, 255),
    )
    diagnostics = Counter()
    results = json.loads(stdout)["files"]
    if len(results) != len(paths):
        checked = {Path(item["filename"]).relative_to(snapshot) for item in results if item.get("filename")}
        missing = [str(item) for item in paths if item not in checked]
        detail = ", ".join(missing[:10]) or f"{len(results)}/{len(paths)}"
        raise ValidationError("qmllint", f"Не все QML-компоненты проверены: {detail}")
    for result in results:
        path = Path(result["filename"]).relative_to(snapshot)
        for warning in result["warnings"]:
            message = warning["message"].replace(str(snapshot) + "/", "")
            line = warning.get("line")
            col = warning.get("column")
            if isinstance(line, int) and line > 0:
                loc = f"{line}:{col}" if isinstance(col, int) and col > 0 else f"{line}"
                snippet = ""
                try:
                    src_lines = (snapshot / path).read_text(encoding="utf-8").splitlines()
                    if line <= len(src_lines):
                        snippet = f" | {src_lines[line - 1].strip()[:160]}"
                except OSError:
                    pass
                message = f"line {loc}: {message}{snippet}"
            diagnostics[path, warning["id"], message] += 1
    return diagnostics


def _check_new_panel_registration(snapshot, paths, changes):
    """Check only new hub panels, whose closeRequested signal identifies their contract."""
    shell = snapshot / "replica/shell.qml"
    shell_text = shell.read_text(encoding="utf-8") if shell.is_file() else ""
    for path, (_, _, content, source_hash) in zip(paths, changes):
        if source_hash or path.parts[:2] != ("replica", "modules") or path.suffix != ".qml":
            continue
        if not re.search(r"\bsignal\s+closeRequested\s*\(", content):
            continue
        module_path = path.relative_to("replica").as_posix()
        if not re.search(r'\bfile\s*:\s*["\']' + re.escape(module_path) + r'["\']', shell_text):
            raise ValidationError("Интеграция QML", f"Новая панель {path} не зарегистрирована в shell.qml. Для пользовательского виджета используй propose_qml.")


def validate_proposal(root, changes, validate_source, cancel=None, user_text=""):
    """Run local checks against the final versions of all proposed files."""
    paths, nix, qml = _scope(root, changes)
    try:
        with tempfile.TemporaryDirectory(prefix="replica-proposal-") as directory:
            snapshot = Path(directory)
            fingerprint = source_snapshot(root, changes, cancel, snapshot)
            mentioned_hosts = {h for h in HOST_OUTPUTS if re.search(rf"\b{re.escape(h)}\b", str(user_text or ""), re.IGNORECASE)}
            single_host_scope = len(mentioned_hosts) == 1 and len(HOST_OUTPUTS) > 1
            baseline_hosts = validate_hosts(snapshot, cancel) if (nix and single_host_scope) else {}
            qml_paths = [path for path in paths if path.suffix == ".qml"]
            affected = _qml_dependents(snapshot, qml_paths) if qml else []
            baseline = _qml_diagnostics(snapshot, [path for path in affected if (snapshot / path).is_file()], cancel)
            repo_items, ext_items = _split_changes(root, changes)
            for path, (_, _, content, _) in repo_items:
                candidate = snapshot / path
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_text(content, encoding="utf-8")
            for path, (_, _, content, _) in repo_items:
                if cancel is not None and cancel.is_set():
                    raise ValidationError("cancelled", "Проверка отменена.")
                if path.suffix == ".qml":
                    continue
                if path.suffix == ".kdl":
                    _run(["niri", "validate", "-c", str(snapshot / path)], cancel, check=f"KDL {path}")
                elif error := validate_source(str(snapshot / path), content):
                    raise ValidationError(f"Синтаксис {path.suffix}", f"{path}: {error}")
            for ext_path, (_, _, content, _) in ext_items:
                if cancel is not None and cancel.is_set():
                    raise ValidationError("cancelled", "Проверка отменена.")
                if error := validate_source(str(ext_path), content):
                    raise ValidationError(f"Синтаксис {ext_path.suffix}", f"{ext_path}: {error}")
            if qml:
                _check_new_panel_registration(snapshot, paths, changes)
                diagnostics = _qml_diagnostics(snapshot, affected, cancel)
                regressions = diagnostics - baseline
                syntax = [f"{path}: {message}" for path, code, message in diagnostics if code == "syntax"]
                invalid = syntax or [f"{path}: {message}" for path, _, message in regressions]
                if invalid:
                    raise ValidationError("qmllint", "\n".join(invalid)[:2200])
            hosts = validate_hosts(snapshot, cancel) if nix else {}
            if baseline_hosts and hosts:
                unintended = [
                    h for h in hosts
                    if h not in mentioned_hosts and h in baseline_hosts
                    and hosts[h].get("_digest") != baseline_hosts[h].get("_digest")
                ]
                if unintended:
                    target_h = next(iter(mentioned_hosts))
                    raise ValidationError(
                        "Изоляция хостов",
                        f"В запросе указан только хост {target_h}, но правка также меняет итоговую конфигурацию {', '.join(sorted(unintended))}. "
                        f"Изолируй изменение условием по имени хоста (например, hostName == {target_h!r}) или в hosts/{target_h}/.",
                    )
            for h_cfg in hosts.values():
                if isinstance(h_cfg, dict):
                    h_cfg.pop("_digest", None)
            return fingerprint, hosts
    except (OSError, ValueError, KeyError) as error:
        raise ValidationError("Снимок конфигурации", str(error)) from error
