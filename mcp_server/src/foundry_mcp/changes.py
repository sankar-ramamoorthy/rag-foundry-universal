"""One approval change, in the order of spec 031 FR-061: settle earlier records,
record the intent, replace the store, record the outcome.

Only the command line imports this module: no tool may write (FR-001).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import audit, host
from .store import (
    LOCK_TIMEOUT_SECONDS,
    Entry,
    Store,
    StoreError,
    load_for_write,
    next_store,
    read_store,
)


class NotRecorded(Exception):
    """The intent could not be recorded, so nothing that discloses more was
    done (FR-063)."""


class WriteFailed(Exception):
    """The store could not be replaced; nothing changed (FR-062)."""


@dataclass(frozen=True)
class Result:
    store: Store
    recorded: bool
    revoked_by_origin: tuple[Entry, ...]


def _try(action: Callable[[], object]) -> bool:
    try:
        action()
    except (OSError, host.UnsafeStore):
        return False
    return True


def _replaced(path: Path, change_id: str) -> bool:
    """Whether a write that raised had already replaced the store."""
    try:
        return read_store(path).last_change_id == change_id
    except StoreError:
        return False


def commit(
    path: Path,
    entry: Entry,
    *,
    expected: Entry | None,
    origin: str,
    action: str,
    increasing: bool,
    verify: Callable[[], None] | None = None,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
) -> Result:
    """Make ``entry`` the entry of its repository.

    ``increasing`` says whether the change can disclose more, which decides what
    an unwritable log means. ``verify`` runs under the lock and raises
    ``ChangeAbandoned`` if what the user was shown no longer holds (FR-014).
    """
    change_id = str(uuid.uuid4())
    log = audit.log_path(path)
    with host.lock(path, lock_timeout):
        current = load_for_write(path)
        _try(lambda: audit.settle(log, current))
        if verify:
            verify()
        content, written, revoked = next_store(
            current, entry, expected=expected, change_id=change_id, origin=origin
        )
        records = [
            audit.intent(change_id, action, entry, expected, written.revision),
            *(
                audit.intent(change_id, "revoke", e, e, written.revision)
                for e in revoked
            ),
        ]
        recorded = _try(lambda: audit.append(log, records))
        if not recorded and increasing:
            raise NotRecorded
        try:
            host.atomic_write(path, content)
        except OSError:
            if not _replaced(path, change_id):
                if recorded:
                    _try(
                        lambda: audit.append(
                            log, [audit.outcome(change_id, "not_applied")]
                        )
                    )
                raise WriteFailed from None
        if recorded:
            # If this fails the next writer, or doctor, settles it.
            _try(lambda: audit.append(log, [audit.outcome(change_id, "applied")]))
        return Result(written, recorded, revoked)
