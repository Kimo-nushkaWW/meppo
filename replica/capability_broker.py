#!/usr/bin/env python3
"""Policy-enforced execution boundary for Replica intents."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

MAX_MACRO_STEPS = 8
COMMAND_OUTPUT_LIMIT = 4_000_000
MACRO_INTENTS = {"app", "volume", "media", "niri", "record", "ui", "reply", "run_command"}
NIRI_ACTIONS = {
    "close-window": 0,
    "fullscreen-window": 0,
    "focus-workspace": 1,
    "move-window-to-workspace": 1,
}
DANGEROUS_COMMAND_PATTERNS = (
    r"(^|\s)rm\s+-[^\n]*r[^\n]*f",
    r"\bmkfs(?:\.|\s)",
    r"\bdd\s+if=",
    r":\s*\(\s*\)\s*\{",
    r">\s*/dev/(?:sd|nvme|vd)",
    r"\b(?:shutdown|reboot|poweroff|halt)\b",
)
SHELL_SYNTAX = re.compile(r"(?:[|;&<>`]|\$\(|\n|\r)")
# propose_shell is a command executor, never a launcher for an interactive
# desktop or a lock screen.  Those intents have their own explicit contracts.
GUI_COMMANDS = {
    "quickshell", "qs", "swaylock", "gtklock", "i3lock", "waylock",
    "gnome-screensaver-command", "loginctl",
}
GUI_COMMAND_PATTERNS = re.compile(r"\b(?:lock-session|swaylock|gtklock|i3lock|waylock)\b", re.IGNORECASE)


@dataclass(frozen=True)
class OpenApp:
    argv: tuple[str, ...]


@dataclass(frozen=True)
class NiriAction:
    action: str
    target: str | None = None


@dataclass(frozen=True)
class RunCommand:
    command: str
    confirmation_hash: str


class CapabilityBroker:
    """Converts narrowly defined intents into argv-based process launches."""

    def __init__(self, confirmation_ttl: float = 60.0):
        self.confirmation_ttl = confirmation_ttl
        self._confirmations: dict[str, float] = {}
        self._confirmation_lock = threading.Lock()

    @staticmethod
    def command_hash(command: str) -> str:
        return hashlib.sha256(command.encode("utf-8")).hexdigest()

    @staticmethod
    def _argv(value: object) -> tuple[str, ...] | None:
        if isinstance(value, list) and all(isinstance(item, str) and item for item in value):
            argv = tuple(value)
        elif isinstance(value, str) and value.strip():
            try:
                argv = tuple(shlex.split(value, posix=True))
            except ValueError:
                return None
        else:
            return None
        if not argv or any("\x00" in item or len(item) > 4096 for item in argv):
            return None
        return argv

    @staticmethod
    def _desktop_id(app_name: str) -> str | None:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", app_name):
            return None
        desktop_name = app_name if app_name.endswith(".desktop") else f"{app_name}.desktop"
        data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
        data_home = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
        for base in [data_home, *data_dirs]:
            if (Path(base) / "applications" / desktop_name).is_file():
                return desktop_name[:-8]
        return None

    def validate_open_app(self, value: object) -> tuple[bool, OpenApp | str]:
        argv = self._argv(value)
        if argv is None:
            return False, "Приложение должно быть непустым массивом аргументов."
        executable = argv[0]
        if os.path.sep in executable:
            if not (os.path.isfile(executable) and os.access(executable, os.X_OK)):
                return False, "Исполняемый файл приложения не найден."
        elif not shutil.which(executable) and not self._desktop_id(executable):
            return False, f"Приложение '{executable}' не найдено."
        return True, OpenApp(argv)

    @staticmethod
    def validate_niri_action(action: object, target: object = None) -> tuple[bool, NiriAction | str]:
        if not isinstance(action, str) or action not in NIRI_ACTIONS:
            return False, "Действие Niri не входит в белый список."
        required_args = NIRI_ACTIONS[action]
        if required_args == 0:
            if target not in (None, ""):
                return False, "Это действие Niri не принимает аргументы."
            return True, NiriAction(action)
        if not isinstance(target, (str, int)) or not str(target).isdigit() or not 1 <= int(target) <= 100:
            return False, "Рабочее пространство Niri должно быть числом от 1 до 100."
        return True, NiriAction(action, str(target))

    @staticmethod
    def validate_run_command(command: object) -> tuple[bool, str | tuple[str, ...]]:
        if not isinstance(command, str) or not command.strip() or len(command) > 2048:
            return False, "Команда пуста или превышает лимит."
        if SHELL_SYNTAX.search(command):
            return False, "Shell-синтаксис запрещён: команда выполняется только как массив аргументов."
        if any(re.search(pattern, command, re.IGNORECASE) for pattern in DANGEROUS_COMMAND_PATTERNS):
            return False, "Команда заблокирована политикой безопасности."
        try:
            argv = tuple(shlex.split(command, posix=True))
        except ValueError:
            return False, "Команда содержит некорректные кавычки."
        if not argv or not shutil.which(argv[0]):
            return False, "Исполняемый файл команды не найден."
        if os.path.basename(argv[0]) in GUI_COMMANDS or GUI_COMMAND_PATTERNS.search(command):
            return False, "GUI и блокировщики экрана запрещены через propose_shell."
        return True, argv

    def request_run_command_confirmation(self, command: object) -> tuple[bool, str]:
        valid, detail = self.validate_run_command(command)
        if not valid:
            return False, str(detail)
        command_hash = self.command_hash(str(command))
        now = time.monotonic()
        with self._confirmation_lock:
            self._confirmations = {key: expiry for key, expiry in self._confirmations.items() if expiry >= now}
            self._confirmations[command_hash] = now + self.confirmation_ttl
        return True, command_hash

    def _consume_confirmation(self, operation: RunCommand) -> tuple[bool, str]:
        expected_hash = self.command_hash(operation.command)
        with self._confirmation_lock:
            expires_at = self._confirmations.pop(operation.confirmation_hash, None)
        if operation.confirmation_hash != expected_hash or expires_at is None:
            return False, "Подтверждение для этой команды не найдено."
        if time.monotonic() > expires_at:
            return False, "Срок подтверждения команды истёк."
        return True, ""

    def validate_macro_actions(self, actions: object) -> tuple[bool, str]:
        if not isinstance(actions, list) or not actions:
            return False, "Макрос должен содержать хотя бы одно действие."
        if len(actions) > MAX_MACRO_STEPS:
            return False, f"Макрос ограничен {MAX_MACRO_STEPS} действиями."
        for index, action in enumerate(actions, start=1):
            if not isinstance(action, dict) or not isinstance(action.get("intent"), str) or action["intent"] not in MACRO_INTENTS:
                return False, f"Недопустимый intent в действии макроса #{index}."
            if action.get("intent") == "app":
                ok, err = self.validate_open_app(action.get("argv", action.get("target")))
                if not ok:
                    return False, f"Ошибка в действии #{index}: {err}"
            elif action.get("intent") == "run_command":
                ok, err = self.validate_run_command(action.get("cmd", ""))
                if not ok:
                    return False, f"Ошибка в действии #{index}: {err}"
        return True, ""

    def execute_capture(self, intent: object, timeout: float = 15.0) -> tuple[bool, str]:
        if not isinstance(intent, dict) or intent.get("intent") != "run_command":
            return False, "Ожидался intent run_command."
        operation = RunCommand(str(intent.get("cmd", "")), str(intent.get("command_hash", "")))
        valid, detail = self.validate_run_command(operation.command)
        if not valid:
            return False, str(detail)
        confirmed, conf_err = self._consume_confirmation(operation)
        if not confirmed:
            return False, conf_err
        assert isinstance(detail, tuple)
        try:
            res = subprocess.run(detail, capture_output=True, text=True, timeout=timeout, check=False)
            out = (res.stdout or "").strip()
            err = (res.stderr or "").strip()
            parts = [f"exit_code={res.returncode}"]
            if out:
                parts.append("STDOUT:" + chr(10) + out[:COMMAND_OUTPUT_LIMIT])
            if err:
                parts.append("STDERR:" + chr(10) + err[:COMMAND_OUTPUT_LIMIT])
            if not out and not err:
                parts.append("(вывод пуст)")
            return True, chr(10).join(parts)
        except subprocess.TimeoutExpired:
            return False, f"Команда превысила таймаут {timeout}с."
        except OSError as error:
            return False, str(error)


    @staticmethod
    def run_repo_service(argv: str | tuple[str, ...] | list[str]) -> tuple[bool, str]:
        raw = " ".join(str(a) for a in argv) if isinstance(argv, (list, tuple)) else str(argv or "")
        clean = raw.strip()
        if clean.endswith("&"):
            clean = clean[:-1].strip()
        if not clean:
            return False, "Пустая команда фонового сервиса."
        low = clean.casefold()
        if any(bad in low for bad in ("sudo ", "rm -rf /", "mkfs", "dd if=", ":(){", "shutdown", "reboot")):
            return False, "Опасная системная команда заблокирована."
        repo_root = str(Path(os.environ.get("REPLICA_REPO_DIR") or Path(__file__).resolve().parent.parent).expanduser().resolve())
        unit_name = f"replica-bg-{int(time.time())}-{os.getpid()}"
        res = subprocess.run(
            ["systemd-run", "--user", f"--unit={unit_name}", f"--working-directory={repo_root}", "/bin/sh", "-c", clean],
            capture_output=True, text=True, timeout=10,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return False, f"Не удалось запустить фоновый сервис: {err[:240]}"
        # systemd-run only means that the unit was accepted.  Give the
        # process a moment to start, then verify the actual unit state and
        # return its journal tail when it crashed during initialization.
        time.sleep(0.8)
        state = subprocess.run(
            ["systemctl", "--user", "is-active", f"{unit_name}.service"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if state.returncode != 0 or state.stdout.strip() != "active":
            journal = subprocess.run(
                ["journalctl", "--user", "-u", f"{unit_name}.service", "-n", "80", "--no-pager", "-o", "short-precise"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            detail = (journal.stdout or journal.stderr or "").strip()
            if not detail:
                detail = (state.stderr or state.stdout or "неизвестное состояние").strip()
            return False, f"Фоновый сервис {unit_name}.service упал после запуска. Журнал:\n{detail[-6000:]}"
        return True, f"Фоновый сервис запущен: {unit_name}.service"

    def _spawn(self, argv: tuple[str, ...]) -> tuple[bool, str]:
        try:
            subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, ""
        except OSError as error:
            return False, str(error)

    def execute(self, intent: object) -> tuple[bool, str]:
        if not isinstance(intent, dict):
            return False, "Intent должен быть объектом."
        kind = intent.get("intent")
        if not isinstance(kind, str):
            return False, "Неверный тип intent."
        if kind == "app":
            valid, operation = self.validate_open_app(intent.get("argv", intent.get("target")))
            if not valid:
                return False, str(operation)
            assert isinstance(operation, OpenApp)
            if self._desktop_id(operation.argv[0]) and not shutil.which(operation.argv[0]):
                return self._spawn(("gtk-launch", self._desktop_id(operation.argv[0]) or ""))
            return self._spawn(operation.argv)
        if kind == "niri":
            valid, operation = self.validate_niri_action(intent.get("action"), intent.get("target"))
            if not valid:
                return False, str(operation)
            assert isinstance(operation, NiriAction)
            argv = ("niri", "msg", "action", operation.action) + ((operation.target,) if operation.target else ())
            return self._spawn(argv)
        if kind == "run_command":
            operation = RunCommand(str(intent.get("cmd", "")), str(intent.get("command_hash", "")))
            valid, detail = self.validate_run_command(operation.command)
            if not valid:
                return False, str(detail)
            confirmed, error = self._consume_confirmation(operation)
            if not confirmed:
                return False, error
            assert isinstance(detail, tuple)
            return self._spawn(detail)
        if kind == "macro":
            valid, detail = self.validate_macro_actions(intent.get("actions"))
            if not valid:
                return False, detail
            for action in intent["actions"]:
                executed, error = self.execute(action)
                if not executed:
                    return False, f"Макрос остановлен: {error or 'действие заблокировано.'}"
            return True, ""
        if kind == "volume":
            action = intent.get("action")
            volume_args = {"up": ("5%+",), "down": ("5%-",), "mute": ("1",), "unmute": ("0",)}
            if isinstance(action, str) and action in volume_args:
                return self._spawn(("wpctl", "set-volume" if action in {"up", "down"} else "set-mute", "@DEFAULT_AUDIO_SINK@", *volume_args[action]))
            raw_value = intent.get("value")
            if action == "set" and type(raw_value) in (int, float):
                if isinstance(raw_value, float) and not math.isfinite(raw_value):
                    return False, "Громкость должна быть конечным числом."
                value = max(0, min(100, raw_value)) / 100
                return self._spawn(("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value:.2f}"))
            return False, "Недопустимое действие громкости."
        if kind == "media":
            action = intent.get("action", "play-pause")
            if action not in ("play-pause", "next", "previous"):
                return False, "Недопустимое действие медиаплеера."
            return self._spawn(("playerctl", action))
        if kind == "record":
            mode = intent.get("mode", "screen")
            if mode not in ("screen", "mic"):
                return False, "Недопустимый режим записи."
            return self._spawn(("niri-record-mic" if mode == "mic" else "niri-record",))
        if kind == "power":
            action = intent.get("action")
            power_units = {"shutdown": "poweroff", "reboot": "reboot", "suspend": "suspend"}
            if not isinstance(action, str) or action not in power_units:
                return False, "Недопустимое действие питания."
            return self._spawn(("systemctl", power_units[action]))
        if kind == "reply":
            text = intent.get("text")
            if not isinstance(text, str) or not text:
                return True, ""
            return self._spawn(("notify-send", "REPLICA", text[:1000]))
        if kind in {"none", "ui", "search", "computer_use"}:
            return True, ""
        return False, f"Intent '{kind}' не имеет разрешённой возможности."


def run_installed_plugins(text: str, plugins_dir: str, timeout: float = 2.0) -> dict | None:
    """Run each plugin in a separate interpreter so it cannot block the runtime."""
    plugins_path = Path(plugins_dir)
    if not plugins_path.is_dir():
        return None
    runner_path = Path(__file__).with_name("plugin_runner.py")
    for plugin in sorted(plugins_path.glob("*.py")):
        if plugin.name.startswith("_") or plugin.resolve().parent != plugins_path.resolve():
            continue
        try:
            completed = subprocess.run(
                [sys.executable, "-I", str(runner_path), str(plugin.resolve())],
                input=json.dumps({"text": text}),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                env={"PATH": os.defpath, "PYTHONIOENCODING": "utf-8"},
            )
            if completed.returncode != 0:
                continue
            payload = json.loads(completed.stdout)
            result = payload.get("result")
            if isinstance(result, dict) and isinstance(result.get("intent"), str) and result["intent"] in MACRO_INTENTS:
                return result
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            continue
    return None
