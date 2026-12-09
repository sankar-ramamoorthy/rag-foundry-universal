"""File helpers shared by the gateway's credentials and settings.

Writes are atomic: a temporary file in the same directory, then a rename, so a
reader never sees a partial file and a failed write leaves the old one intact.
The cross-process lock is the same advisory ``flock`` that the model policy
uses. Known limits, accepted for the first release:

* Where ``fcntl`` is unavailable (native Windows development) the lock does
  nothing, so concurrent native Windows operation is not validated. The packaged
  runtime is Linux.
* Replacement is atomic, not crash-durable: the file is not ``fsync``-ed, so a
  power loss just after a write can lose it. A reader never sees a partial file.
"""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Union

fcntl: Any
try:
    import fcntl  # POSIX only: this service runs on Linux
except ImportError:  # pragma: no cover - Windows development machines
    fcntl = None


@contextmanager
def locked(lock_path: Path) -> Iterator[None]:
    """Hold an exclusive lock on ``lock_path`` for the duration of the block."""
    if fcntl is None:
        yield
        return
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def atomic_write(path: Path, data: Union[str, bytes], mode: int = 0o600) -> None:
    """Replace ``path`` with ``data``; on any failure the old file is kept and no
    temporary file is left behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data.encode("utf-8") if isinstance(data, str) else data)
        try:
            os.chmod(tmp_name, mode)
        except OSError:  # pragma: no cover - platforms without POSIX modes
            pass
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
