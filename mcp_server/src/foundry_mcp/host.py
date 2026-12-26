"""Paths, locking and permissions of the approval store (spec 031 FR-010 to FR-016).

The only module with platform branches (FR-082).

What is checked about who may write the store (FR-016):

- POSIX: the file must be a regular file, owned by the user running the adapter,
  with no write permission for group or others.
- Windows: only that it is a regular file. Access control lists are not read; the
  default location is inside the user's profile.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

WINDOWS = sys.platform == "win32"

_LOCK_POLL_SECONDS = 0.02
# Windows refuses a rename while a reader has the target open.
_REPLACE_ATTEMPTS = 50
_REPLACE_WAIT_SECONDS = 0.02

if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class UnsafeStore(Exception):
    """Someone other than the owner could have written the store."""


class LockTimeout(Exception):
    """Another writer held the lock for too long."""


def default_store_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if WINDOWS:
        base = env.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = env.get("XDG_CONFIG_HOME")
        root = Path(base) if base else Path.home() / ".config"
    return root / "foundry-mcp" / "approvals.json"


def store_path(explicit: str | None) -> Path:
    return Path(explicit) if explicit else default_store_path()


@contextmanager
def lock(path: Path, timeout: float) -> Iterator[None]:
    """Hold the writer lock of the store at ``path``, or raise LockTimeout.

    The lock is on a file beside the store, so replacing the store does not
    release it, and it ends with the process that holds it.
    """
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path.with_name(path.name + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(fd)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise LockTimeout from None
                time.sleep(_LOCK_POLL_SECONDS)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)


def read_private(path: Path) -> bytes:
    """The content of the store, checked on the file that is actually read."""
    # O_NONBLOCK: opening a named pipe must not wait for a writer.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb", closefd=True) as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise UnsafeStore
        if not WINDOWS and (info.st_uid != os.getuid() or info.st_mode & 0o022):
            raise UnsafeStore
        return handle.read()


def append_private(path: Path, data: bytes) -> None:
    """Add ``data`` to an owner-only file and flush it. A final line cut short by
    an earlier failure is ended first, so it cannot join the new one."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags | getattr(os, "O_NONBLOCK", 0), 0o600)
    with os.fdopen(fd, "a+b", closefd=True) as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise UnsafeStore
        if info.st_size:
            handle.seek(info.st_size - 1)
            if handle.read(1) != b"\n":
                data = b"\n" + data
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def atomic_write(path: Path, data: bytes) -> None:
    """Replace the store in one rename: a reader sees the old or the new content."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    if not WINDOWS:  # make the rename itself durable
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _replace(source: str, target: Path) -> None:
    for attempt in range(1, _REPLACE_ATTEMPTS + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS:
                raise
            time.sleep(_REPLACE_WAIT_SECONDS)
