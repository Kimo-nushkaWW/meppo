#!/usr/bin/env python3
"""One-shot, isolated plugin entry point used by capability_broker."""

import importlib.util
import json
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    plugin_path = Path(sys.argv[1]).resolve()
    try:
        request = json.loads(sys.stdin.read(8192))
        if not isinstance(request, dict) or not isinstance(request.get("text"), str):
            return 2
        spec = importlib.util.spec_from_file_location("replica_user_plugin", plugin_path)
        if spec is None or spec.loader is None:
            return 2
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.handle(request["text"]) if callable(getattr(module, "handle", None)) else None
        print(json.dumps({"result": result if isinstance(result, dict) else None}, ensure_ascii=False))
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
