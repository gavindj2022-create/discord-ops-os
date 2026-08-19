"""Atomic local JSON persistence for Olivia Brand OS.

The Discord bot is the single writer in production.  These helpers still use
per-file process locks and replace-on-success writes so readers (including the
HUD) never observe half-written JSON.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, TypeVar


HERE = Path(__file__).resolve().parent
STATE_DIR = HERE / "brand_os"

T = TypeVar("T")
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_PROCESS_LOCK_LOCAL = threading.local()


def configure_state_dir(path: str | Path) -> Path:
    """Override the default state directory (primarily for offline tests)."""
    global STATE_DIR
    STATE_DIR = Path(path).expanduser().resolve()
    return STATE_DIR


def state_path(name: str | Path, state_dir: str | Path | None = None) -> Path:
    """Return a safe path below ``state_dir`` for a logical state name."""
    base = Path(state_dir).expanduser().resolve() if state_dir else STATE_DIR
    raw = Path(name)
    if raw.is_absolute() or len(raw.parts) != 1 or raw.name in {"", ".", ".."}:
        raise ValueError(f"state name must be a filename, got {name!r}")
    filename = raw.name if raw.suffix == ".json" else f"{raw.name}.json"
    return base / filename


def _lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve()).casefold()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


@contextmanager
def _process_lock(path: Path):
    """Cross-process file lock, re-entrant inside the current thread."""
    key = str(path.resolve()).casefold()
    held = getattr(_PROCESS_LOCK_LOCAL, "held", set())
    if key in held:
        yield
        return
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:  # pragma: no cover - production is Windows
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        held = set(held)
        held.add(key)
        _PROCESS_LOCK_LOCAL.held = held
        yield
    finally:
        held = set(getattr(_PROCESS_LOCK_LOCAL, "held", set()))
        held.discard(key)
        _PROCESS_LOCK_LOCAL.held = held
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _fresh_default(default: T | Callable[[], T] | None) -> T | dict[str, Any]:
    value = default() if callable(default) else default
    return copy.deepcopy({} if value is None else value)


def load_state(
    name: str | Path,
    default: T | Callable[[], T] | None = None,
    state_dir: str | Path | None = None,
) -> T:
    """Load JSON, returning a fresh default only when the file is absent.

    Malformed JSON is intentionally allowed to raise instead of silently
    replacing recoverable evidence with defaults.
    """
    path = state_path(name, state_dir)
    with _lock_for(path):
        with _process_lock(path):
            if not path.exists():
                return _fresh_default(default)  # type: ignore[return-value]
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)


def save_state(
    name: str | Path,
    data: T,
    state_dir: str | Path | None = None,
) -> T:
    """Atomically save JSON using a same-directory temp file and ``os.replace``."""
    path = state_path(name, state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = _lock_for(path)
    temp_path: Path | None = None
    with lock:
        with _process_lock(path):
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    newline="\n",
                    prefix=f".{path.stem}.",
                    suffix=".tmp",
                    dir=path.parent,
                    delete=False,
                ) as handle:
                    temp_path = Path(handle.name)
                    json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_path, path)
            finally:
                if temp_path and temp_path.exists():
                    try:
                        temp_path.unlink()
                    except OSError:
                        pass
    return data


def update_state(
    name: str | Path,
    mutator: Callable[[T], T | None],
    default: T | Callable[[], T] | None = None,
    state_dir: str | Path | None = None,
) -> T:
    """Atomically perform a locked read-modify-write operation."""
    path = state_path(name, state_dir)
    with _lock_for(path):
        with _process_lock(path):
            current = load_state(name, default=default, state_dir=state_dir)
            replacement = mutator(current)
            updated = current if replacement is None else replacement
            save_state(name, updated, state_dir=state_dir)
            return updated


class AtomicJSONStore:
    """Small object wrapper useful for dependency injection in pure modules."""

    def __init__(
        self,
        name: str | Path,
        default: T | Callable[[], T] | None = None,
        state_dir: str | Path | None = None,
    ) -> None:
        self.name = name
        self.default = default
        self.state_dir = state_dir

    @property
    def path(self) -> Path:
        return state_path(self.name, self.state_dir)

    def load(self) -> T:
        return load_state(self.name, self.default, self.state_dir)

    def save(self, data: T) -> T:
        return save_state(self.name, data, self.state_dir)

    def update(self, mutator: Callable[[T], T | None]) -> T:
        return update_state(self.name, mutator, self.default, self.state_dir)
