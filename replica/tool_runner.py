#!/usr/bin/env python3
"""One-shot runner for an approved persistent Replica tool."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    path = Path(sys.argv[1]).resolve()
    try:
        request = json.loads(sys.stdin.read(64 * 1024) or "{}")
        if not isinstance(request, dict):
            return 2
        spec = importlib.util.spec_from_file_location("replica_persistent_tool", path)
        if spec is None or spec.loader is None:
            return 2
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        handler = getattr(module, "run", None) or getattr(module, "handle", None)
        if not callable(handler):
            return 2
        result = handler(request)
        if not isinstance(result, dict):
            result = {"result": result}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

