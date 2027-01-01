#!/usr/bin/env python3
import json
import os
import time
from pathlib import Path

DEFAULT_MODELS = [
    "gemini-4-helium",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
]

def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        with path.open("r", encoding="utf-8") as source:
            for line in source:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].lstrip()
                name, sep, value = line.partition("=")
                if sep and name.strip():
                    values[name.strip()] = value.strip().strip("\\\"'")
    except OSError:
        pass
    return values

def _split_values(*values: str) -> list[str]:
    return list(dict.fromkeys(
        item.strip().strip("\\\"'")
        for value in values if value
        for item in value.split(",") if item.strip().strip("\\\"'")
    ))

def get_status():
    now = time.time()
    state_dir = Path(os.environ.get("REPLICA_STATE_DIR") or "~/.local/state/replica").expanduser()
    cfg_path = Path(os.path.expanduser("~/.config/replica/coder_api.env"))
    
    file_env = _load_env_file(cfg_path)
    raw_keys = _split_values(
        file_env.get("REPLICA_GEMINI_API_KEYS", ""),
        file_env.get("REPLICA_GEMINI_API_KEY", ""),
        os.environ.get("REPLICA_GEMINI_API_KEYS", ""),
        os.environ.get("REPLICA_GEMINI_API_KEY", ""),
    )
    raw_models = os.environ.get("REPLICA_GEMINI_MODELS", file_env.get("REPLICA_GEMINI_MODELS", ""))
    models = _split_values(raw_models) or list(DEFAULT_MODELS)

    cooldown_path = state_dir / "slot_cooldowns.json"
    cooldowns = {}
    if cooldown_path.is_file():
        try:
            parsed = json.loads(cooldown_path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                cooldowns = {k: float(v) for k, v in parsed.items() if isinstance(v, (int, float)) and v > now}
        except Exception:
            pass

    key_indices = set(range(len(raw_keys)))
    for slot_id in cooldowns:
        parts = slot_id.split(":")
        if len(parts) == 3 and parts[2].startswith("key-"):
            try:
                key_indices.add(int(parts[2][4:]))
            except ValueError:
                pass

    sorted_keys = sorted(key_indices)
    keys_list = []
    total_ready = 0
    total_cooldown = 0

    for key_idx in sorted_keys:
        ready_count = 0
        cd_count = 0
        next_ready_at = None
        per_model = []
        for model in models:
            slot_id = f"gemini:{model}:key-{key_idx}"
            expiry = cooldowns.get(slot_id)
            if expiry:
                status = "cooldown"
                cd_count += 1
                total_cooldown += 1
                if next_ready_at is None or expiry < next_ready_at:
                    next_ready_at = expiry
            else:
                status = "ready"
                ready_count += 1
                total_ready += 1
            
            per_model.append({
                "model": model,
                "status": status,
                "remaining": max(0, int(expiry - now)) if expiry else 0
            })
        
        keys_list.append({
            "index": key_idx,
            "ready": ready_count,
            "cooldown": cd_count,
            "total": len(models),
            "remaining": max(0, int(next_ready_at - now)) if next_ready_at else 0,
            "models": per_model
        })

    print(json.dumps({
        "ok": True,
        "keys": keys_list,
        "total_ready": total_ready,
        "total_cooldown": total_cooldown,
        "timestamp": now
    }))

if __name__ == "__main__":
    get_status()
