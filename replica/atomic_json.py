"""Thread-safe atomic JSON state updates."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Callable, Iterator, TypeVar

T = TypeVar("T")
_locks_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def _lock_for(path: str | os.PathLike) -> threading.RLock:
    key = os.path.abspath(os.fspath(path))
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


@contextmanager
def json_lock(path: str | os.PathLike) -> Iterator[None]:
    with _lock_for(path):
        yield


def _write_unlocked(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def atomic_write_json(path: str | os.PathLike, value: object) -> None:
    target = Path(path)
    with json_lock(target):
        _write_unlocked(target, value)


def atomic_update_json(
    path: str | os.PathLike,
    update: Callable[[T], T],
    default_factory: Callable[[], T] = dict,
) -> T:
    target = Path(path)
    with json_lock(target):
        try:
            with target.open(encoding="utf-8") as stream:
                current = json.load(stream)
        except (FileNotFoundError, OSError, ValueError, TypeError):
            current = default_factory()
        updated = update(current)
        _write_unlocked(target, updated)
        return updated
