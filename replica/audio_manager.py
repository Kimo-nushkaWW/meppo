import logging
import shutil
import subprocess
from typing import Optional

LOG = logging.getLogger(__name__)
_loaded_modules: list[str] = []


def _pactl(*args: str) -> str:
    return subprocess.check_output(["pactl", *args], text=True, timeout=2.0).strip()


def _find_physical_source() -> Optional[str]:
    try:
        default_src = _pactl("get-default-source")
        if default_src and "replica" not in default_src and not default_src.endswith(".monitor"):
            return default_src
        out = _pactl("list", "short", "sources")
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                name = parts[1]
                if "replica" not in name and not name.endswith(".monitor"):
                    return name
    except Exception:
        pass
    return None


def _unload_existing() -> None:
    global _loaded_modules
    for mod_id in reversed(_loaded_modules):
        subprocess.run(["pactl", "unload-module", mod_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    _loaded_modules = []
    try:
        out = _pactl("list", "short", "modules")
        for line in out.splitlines():
            if "replica_sink" in line or "replica_mic" in line:
                mod_id = line.split()[0]
                subprocess.run(["pactl", "unload-module", mod_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except Exception:
        pass


def toggle_virtual_mic(enabled: bool) -> bool:
    global _loaded_modules
    if not shutil.which("pactl"):
        LOG.error("pactl not found in PATH")
        return False

    if enabled:
        _unload_existing()
        try:
            phys = _find_physical_source()
            m_sink = _pactl(
                "load-module", "module-null-sink",
                "sink_name=replica_sink",
                "sink_properties=device.description=Replica_Sink",
            )
            m_src = _pactl(
                "load-module", "module-remap-source",
                "master=replica_sink.monitor",
                "source_name=replica_mic",
                "source_properties=device.description=Replica_Virtual_Mic",
            )
            _loaded_modules = [m_sink, m_src]
            if phys:
                m_loop = _pactl(
                    "load-module", "module-loopback",
                    f"source={phys}",
                    "sink=replica_sink",
                    "latency_msec=20",
                )
                _loaded_modules.append(m_loop)
                subprocess.run(["pactl", "set-default-source", phys], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            return True
        except Exception as e:
            LOG.error("Failed to enable virtual mic via pactl: %s", e)
            _unload_existing()
            return False
    else:
        _unload_existing()
        return True
