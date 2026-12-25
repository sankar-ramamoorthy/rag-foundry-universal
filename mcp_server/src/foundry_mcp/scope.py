"""Effective scope (spec 031 FR-040, FR-041, FR-044): pure functions.

A client's name is what the client reports. Binding prevents accidental reuse
only; it authenticates nothing.
"""

from __future__ import annotations

from .store import Entry, Store


def visible(
    entry: Entry, restriction: frozenset[str] | None, client_name: str | None
) -> bool:
    """Whether this registration and client may be told about the entry at all,
    whatever its state."""
    if restriction is not None and entry.alias not in restriction:
        return False
    return entry.clients is None or client_name in entry.clients


def effective_scope(
    store: Store, restriction: frozenset[str] | None, client_name: str | None
) -> tuple[Entry, ...]:
    return tuple(
        entry
        for entry in store.entries
        if entry.state == "active" and visible(entry, restriction, client_name)
    )
