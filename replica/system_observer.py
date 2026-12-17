"""Low-overhead environment observer for the Replica runtime."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import math
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable


LOG = logging.getLogger(__name__)
DEFAULT_STATE_DIR = Path(
    os.environ.get("REPLICA_STATE_DIR")
    or Path(os.environ.get("XDG_STATE_HOME") or "~/.local/state") / "replica"
).expanduser()
DEFAULT_REPOSITORY = Path("~/meppo/replica").expanduser()
ACTIVE_STATES = {"listening", "processing", "thinking_hard", "speaking", "awaiting_confirmation"}


@dataclass
class ObserverConfig:
    interval_sec: float = 20.0
    temperature_c: float = 85.0
    ram_percent: float = 90.0
    disk_free_gb: float = 3.0
    dedup_sec: float = 1800.0
    min_message_sec: float = 120.0
    quiet_mode: bool = False
    quiet_start: str = "23:00"
    quiet_end: str = "07:00"


def _number(value: object, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _time_value(value: object, default: str) -> str:
    if not isinstance(value, str):
        return default
    try:
        hours, minutes = (int(part) for part in value.split(":", 1))
    except ValueError:
        return default
    return value if 0 <= hours <= 23 and 0 <= minutes <= 59 else default


def load_config(path: Path) -> ObserverConfig:
    config = ObserverConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return config
    if not isinstance(data, dict):
        return config
    for name in (
        "interval_sec", "temperature_c", "ram_percent", "disk_free_gb",
        "dedup_sec", "min_message_sec",
    ):
        if name in data:
            setattr(config, name, max(0.0, _number(data[name], getattr(config, name))))
    if isinstance(data.get("quiet_mode"), bool):
        config.quiet_mode = data["quiet_mode"]
    if "quiet_start" in data:
        config.quiet_start = _time_value(data["quiet_start"], config.quiet_start)
    if "quiet_end" in data:
        config.quiet_end = _time_value(data["quiet_end"], config.quiet_end)
    return config


class SystemObserver:
    """Poll system files and inexpensive commands on a daemon thread."""

    def __init__(
        self,
        on_event: Callable[[dict], None] | None = None,
        state_provider: Callable[[], str] | None = None,
        config_path: Path | None = None,
        repository: Path | None = None,
        thermal_root: Path = Path("/sys/class/thermal"),
        hwmon_root: Path = Path("/sys/class/hwmon"),
        proc_meminfo: Path = Path("/proc/meminfo"),
        command_runner: Callable[..., subprocess.CompletedProcess] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.on_event = on_event
        self.state_provider = state_provider or (lambda: "idle")
        self.config_path = config_path or DEFAULT_STATE_DIR / "observer_config.json"
        self.repository = repository or DEFAULT_REPOSITORY
        self.thermal_root = thermal_root
        self.hwmon_root = hwmon_root
        self.proc_meminfo = proc_meminfo
        self.command_runner = command_runner or subprocess.run
        self.clock = clock
        self.config = load_config(self.config_path)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._file_snapshot: dict[str, tuple[int, int]] | None = None
        self._syntax_issues: dict[str, dict] = {}
        self._active: dict[str, float] = {}
        self._last_proactive = -float("inf")
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="replica-observer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None

    def set_quiet_mode(self, enabled: bool) -> None:
        with self._lock:
            self.config.quiet_mode = bool(enabled)
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(
                json.dumps(self._config_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    def _config_dict(self) -> dict:
        return {
            "interval_sec": self.config.interval_sec,
            "temperature_c": self.config.temperature_c,
            "ram_percent": self.config.ram_percent,
            "disk_free_gb": self.config.disk_free_gb,
            "dedup_sec": self.config.dedup_sec,
            "min_message_sec": self.config.min_message_sec,
            "quiet_mode": self.config.quiet_mode,
            "quiet_start": self.config.quiet_start,
            "quiet_end": self.config.quiet_end,
        }

    def collect_metrics(self) -> dict:
        return {
            "temperatures": self._read_temperatures(),
            "ram_percent": self._read_ram_percent(),
            "disks": self._read_disks(),
            "failed_units": self._failed_units(),
        }

    def status_report(self) -> str:
        metrics = self.collect_metrics()
        temperatures = self._status_temperatures(metrics["temperatures"])
        temp_parts = []
        if "cpu" in temperatures:
            temp_parts.append(f"Процессор {temperatures['cpu']:.0f} градусов")
        if "gpu" in temperatures:
            temp_parts.append(f"видеокарта {temperatures['gpu']:.0f} градусов")
        temp_text = ", ".join(temp_parts) or "Температура недоступна"

        disk_parts = []
        disk_labels = {"/": "основном диске", "/home": "домашнем разделе"}
        for mount, free_gb in metrics["disks"].items():
            label = disk_labels.get(mount, "диске")
            disk_parts.append(f"на {label} свободно {self._format_free_gb(free_gb)}")
        disk_text = ", ".join(disk_parts) or "свободное место недоступно"
        disk_text = disk_text[:1].upper() + disk_text[1:]
        services = metrics["failed_units"]
        service_text = "Сервисы работают без ошибок" if not services else "Проблемы с сервисами: " + ", ".join(services[:3])
        return (
            f"{temp_text}. Память занята на {metrics['ram_percent']:.0f} процента. "
            f"{disk_text}. {service_text}."
        )

    @staticmethod
    def _status_temperatures(temperatures: list[dict]) -> dict[str, float]:
        grouped: dict[str, list[float]] = {"cpu": [], "gpu": []}
        for item in temperatures:
            name = str(item.get("name", "")).strip().lower()
            if name in {"coretemp", "x86_pkg_temp", "k10temp"}:
                grouped["cpu"].append(float(item["c"]))
            elif name == "amdgpu":
                grouped["gpu"].append(float(item["c"]))
        return {name: max(values) for name, values in grouped.items() if values}

    @staticmethod
    def _format_free_gb(free_gb: float) -> str:
        if free_gb > 10:
            return f"{free_gb:.0f} гигабайт"
        return f"{free_gb:.1f} гигабайт"

    def check_once(self) -> list[dict]:
        metrics = self.collect_metrics()
        issues = self._issues(metrics)
        issues.extend(self._repository_issues())
        current = {issue["key"] for issue in issues}
        now = self.clock()
        for key in list(self._active):
            if key not in current:
                del self._active[key]

        quiet = self._is_quiet()
        for issue in issues:
            key = issue["key"]
            last = self._active.get(key)
            if last is not None and now - last < self.config.dedup_sec:
                continue
            if quiet or now - self._last_proactive < self.config.min_message_sec:
                continue
            self._active[key] = now
            self._last_proactive = now
            event = {
                "text": issue["text"],
                "severity": issue.get("severity", "warning"),
                "issue": key,
            }
            if self.on_event:
                try:
                    self.on_event(event)
                except Exception:
                    LOG.exception("Observer callback failed")
        return issues

    def _run(self) -> None:
        try:
            self.check_once()
        except Exception:
            LOG.exception("Observer check failed")
        while not self._stop.wait(max(1.0, self.config.interval_sec)):
            try:
                self.check_once()
            except Exception:
                LOG.exception("Observer check failed")

    def _is_quiet(self) -> bool:
        if self.config.quiet_mode or self.state_provider() in ACTIVE_STATES:
            return True
        try:
            now = time.localtime()
            current = now.tm_hour * 60 + now.tm_min
            start_h, start_m = (int(part) for part in self.config.quiet_start.split(":", 1))
            end_h, end_m = (int(part) for part in self.config.quiet_end.split(":", 1))
            start = start_h * 60 + start_m
            end = end_h * 60 + end_m
            return current >= start or current < end if start > end else start <= current < end
        except (ValueError, TypeError):
            return False

    def _issues(self, metrics: dict) -> list[dict]:
        issues = []
        for item in metrics["temperatures"]:
            if item["c"] > self.config.temperature_c:
                issues.append({
                    "key": f"temperature:{item['path']}",
                    "text": f"Высокая температура: {item['name']} {item['c']:.0f}°C.",
                })
        if metrics["ram_percent"] > self.config.ram_percent:
            issues.append({
                "key": "ram",
                "text": f"Память занята на {metrics['ram_percent']:.0f}%, это выше порога.",
            })
        for mount, free_gb in metrics["disks"].items():
            if free_gb < self.config.disk_free_gb:
                issues.append({
                    "key": f"disk:{mount}",
                    "text": f"Мало места на {mount}: осталось {free_gb:.1f} ГБ.",
                })
        if metrics["failed_units"]:
            units = ", ".join(metrics["failed_units"][:3])
            issues.append({
                "key": "failed-services",
                "text": f"Упали пользовательские сервисы: {units}.",
            })
        return issues

    def _read_temperatures(self) -> list[dict]:
        paths = list(self.thermal_root.glob("thermal_zone*/temp"))
        paths.extend(self.hwmon_root.glob("hwmon*/temp*_input"))
        result = []
        for path in paths:
            try:
                value = float(path.read_text(encoding="utf-8").strip()) / 1000
            except (OSError, ValueError):
                continue
            name_path = path.parent / "type"
            if path.parent.parent.name == "hwmon":
                name_path = path.parent / "name"
            try:
                name = name_path.read_text(encoding="utf-8").strip()
            except OSError:
                name = path.parent.name
            result.append({"name": name or path.parent.name, "c": value, "path": str(path)})
        return result

    def _read_ram_percent(self) -> float:
        values = {}
        try:
            for line in self.proc_meminfo.read_text(encoding="utf-8").splitlines():
                name, _, value = line.partition(":")
                if name in {"MemTotal", "MemAvailable"}:
                    values[name] = float(value.strip().split()[0])
        except (OSError, ValueError, IndexError):
            return 0.0
        total = values.get("MemTotal", 0.0)
        available = values.get("MemAvailable", 0.0)
        return (1.0 - available / total) * 100 if total else 0.0

    def _read_disks(self) -> dict[str, float]:
        result = {}
        seen_usage = set()
        for mount in (Path("/"), Path("/home")):
            try:
                usage = shutil.disk_usage(mount)
            except OSError:
                continue
            usage_key = (usage.total, usage.free)
            if usage_key in seen_usage:
                continue
            seen_usage.add(usage_key)
            result[str(mount)] = usage.free / (1024 ** 3)
        return result

    def _failed_units(self) -> list[str]:
        try:
            result = self.command_runner(
                ["systemctl", "--user", "--failed", "--no-legend"],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        return [line.split()[0] for line in result.stdout.splitlines() if line.split()]

    def _repository_issues(self) -> list[dict]:
        files = [path for path in self.repository.rglob("*") if path.suffix in {".py", ".qml"} and path.is_file()]
        snapshot = {}
        for path in files:
            try:
                stat = path.stat()
            except OSError:
                continue
            snapshot[str(path)] = (stat.st_mtime_ns, stat.st_size)
        initial_snapshot = self._file_snapshot is None
        changed = set(snapshot) if initial_snapshot else {
            path for path, stamp in snapshot.items() if self._file_snapshot.get(path) != stamp
        }
        self._file_snapshot = snapshot
        for filename in self._syntax_issues.keys() - snapshot.keys():
            self._syntax_issues.pop(filename)
        if initial_snapshot:
            return []
        for filename in sorted(changed):
            error = self._syntax_error(Path(filename))
            if error:
                self._syntax_issues[filename] = {
                    "key": f"syntax:{filename}",
                    "text": f"Ошибка синтаксиса в {Path(filename).name}: {error}",
                    "severity": "error",
                }
            else:
                self._syntax_issues.pop(filename, None)
        return list(self._syntax_issues.values())

    @staticmethod
    def _syntax_error(path: Path) -> str | None:
        if path.suffix == ".py":
            try:
                with tempfile.NamedTemporaryFile(suffix=".pyc") as output:
                    py_compile.compile(str(path), cfile=output.name, doraise=True)
            except (OSError, py_compile.PyCompileError) as error:
                return str(error).splitlines()[-1][:180]
            return None
        qmllint = shutil.which("qmllint")
        if not qmllint:
            return None
        try:
            result = subprocess.run([qmllint, "-E", "--unqualified", "info", "--uncreatable-type", "info", str(path)], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as error:
            return str(error)
        if result.returncode:
            return ((result.stderr or result.stdout).strip() or f"qmllint: {result.returncode}").splitlines()[0][:180]
        return None


__all__ = ["ObserverConfig", "SystemObserver", "load_config"]
