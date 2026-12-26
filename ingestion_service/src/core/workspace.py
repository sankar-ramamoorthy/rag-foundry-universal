"""#548 (spec 026 FR-017, FR-018): where unscreened content may sit on disk.

One private root, not a volume and not served. It holds one directory per run
(the clone) and the process's temporary directory (upload spools, converter and
OCR files). A run's directory is removed when the run ends; leftovers are
removed by a sweep that leaves live runs and live processes alone.

Log lines name a run and an error type, never a file or its content.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

logger = logging.getLogger(__name__)

# The system temporary directory as it was before activate() redirects it.
_DEFAULT_ROOT = Path(tempfile.gettempdir()) / "foundry-ingestion-workspace"


def workspace_root() -> Path:
    return Path(os.environ.get("INGESTION_WORKSPACE_ROOT") or _DEFAULT_ROOT)


def _private(path: Path) -> Path:
    """Create ``path`` readable by this service only, or refuse to use it."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise RuntimeError("workspace directory is a link; refusing to use it")
    if hasattr(os, "getuid") and path.stat().st_uid != os.getuid():
        raise RuntimeError("workspace directory belongs to another user")
    path.chmod(0o700)
    return path


def _spool_name() -> str:
    return f"p{os.getpid()}"


def _make_writable(function, path, _error) -> None:
    """Retry an entry that was read-only, as git pack files are."""
    for target in (os.path.dirname(path), path):
        os.chmod(target, os.stat(target).st_mode | stat.S_IWUSR)
    function(path)


def remove(path: Path) -> bool:
    """Remove a workspace. A failure is recorded and left for the next sweep."""
    if not path.exists():
        return True
    try:
        shutil.rmtree(path, onexc=_make_writable)
    except OSError as exc:
        logger.error(
            "workspace_removal_failed workspace=%s error=%s; will retry",
            path.name,
            type(exc).__name__,
        )
        return False
    return True


def run_directory(run_id: UUID) -> Path:
    """Create the private directory for one run. The caller must remove it."""
    runs = _private(_private(workspace_root()) / "runs")
    return _private(runs / str(run_id))


@contextmanager
def run_workspace(run_id: UUID) -> Iterator[Path]:
    """A private directory for one run, removed however the run ends."""
    path = run_directory(run_id)
    try:
        yield path
    finally:
        remove(path)


def _process_alive(pid: int) -> bool:
    if os.name != "posix":  # signal 0 does not probe elsewhere
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def sweep(is_live: Callable[[str], bool]) -> int:
    """Remove leftovers. ``is_live`` says whether a run still has its owner; when
    it cannot answer, the run is kept."""
    root = workspace_root()
    removed = 0
    runs = root / "runs"
    for path in runs.iterdir() if runs.is_dir() else ():
        try:
            live = is_live(path.name)
        except Exception as exc:
            logger.warning("workspace ownership unknown: %s", type(exc).__name__)
            continue
        if not live:
            removed += remove(path)
    spool = root / "spool"
    for path in spool.iterdir() if spool.is_dir() else ():
        owner = path.name.removeprefix("p")
        if path.name == _spool_name():
            continue
        if not owner.isdigit() or not _process_alive(int(owner)):
            removed += remove(path)
    return removed


def activate(is_live: Callable[[str], bool]) -> None:
    """At service start: remove leftovers, then send this process's and its
    subprocesses' temporary files under the root."""
    root = _private(workspace_root())
    spool = _private(root / "spool")
    remove(spool / _spool_name())  # a previous process that had this id
    sweep(is_live)
    mine = _private(spool / _spool_name())
    tempfile.tempdir = str(mine)
    os.environ["TMPDIR"] = str(mine)
