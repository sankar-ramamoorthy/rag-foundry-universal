"""The approval store: what the user approved, read on every call (spec 031
FR-011 to FR-018; data-model.md).

The store is valid as a whole or not at all: nothing is repaired or partly
accepted. A reason names what is wrong, never a stored value. Nothing in Phase 0a
calls the writer except tests; no tool and no entry point may write (FR-001).
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from . import host
from .config import ConfigError, canonical_uuid, parse_origin

SCHEMA_VERSION = 1
CAPABILITIES = (("content",), ("content", "structure"))
LOCK_TIMEOUT_SECONDS = 5.0
_READ_ATTEMPTS = 3
_READ_WAIT_SECONDS = 0.01

_STORE_FIELDS = frozenset(
    {"schema_version", "revision", "last_change_id", "foundry_origin", "entries"}
)
_ENTRY_FIELDS = frozenset(
    {
        "alias",
        "former_aliases",
        "repo_id",
        "generation_id",
        "commit_sha",
        "disclosure_destination",
        "capabilities",
        "clients",
        "approved_at",
        "state",
        "revoked_at",
    }
)


class StoreError(Exception):
    """The store is missing, unreadable, invalid or unsafe: deny everything."""


class ChangeAbandoned(Exception):
    """The entry is no longer what the writer was shown (FR-014)."""


@dataclass(frozen=True)
class Entry:
    alias: str
    former_aliases: tuple[str, ...]
    repo_id: str
    generation_id: str
    commit_sha: str | None
    disclosure_destination: str
    capabilities: tuple[str, ...]
    clients: tuple[str, ...] | None  # None: any client
    approved_at: str
    state: str  # "active" or "revoked"
    revoked_at: str | None


@dataclass(frozen=True)
class Store:
    revision: int
    last_change_id: str | None
    foundry_origin: str
    entries: tuple[Entry, ...]


# --- strict parsing ------------------------------------------------------------


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise StoreError(reason)


def _fields(data: object, names: frozenset[str], what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise StoreError(f"{what} is not an object")
    _require(not names - data.keys(), f"{what} has a missing field")
    _require(not data.keys() - names, f"{what} has an unknown field")
    return data


def _name(value: object, what: str) -> str:
    """A non-empty string with no surrounding space."""
    _require(
        isinstance(value, str) and bool(value) and value == value.strip(),
        f"{what} must be a non-empty string without surrounding spaces",
    )
    return str(value)


def _text(value: object, what: str) -> str:
    _require(
        isinstance(value, str) and bool(value.strip()),
        f"{what} must be a non-empty string",
    )
    return str(value)


def _uuid(value: object, what: str) -> str:
    canonical = canonical_uuid(value)
    _require(canonical is not None and canonical == value, f"{what} must be a UUID")
    return str(value)


def _time(value: object, what: str) -> str:
    text = _text(value, what)
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise StoreError(f"{what} must be an ISO 8601 time") from None
    return text


def _names(value: object, what: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise StoreError(f"{what} must be a list")
    return tuple(_name(item, what) for item in value)


def _entry(data: object) -> Entry:
    raw = _fields(data, _ENTRY_FIELDS, "an entry")
    capabilities = _names(raw["capabilities"], "capabilities")
    _require(capabilities in CAPABILITIES, "capabilities are not a known set")
    clients = None
    if raw["clients"] is not None:
        clients = _names(raw["clients"], "clients")
        _require(bool(clients), "clients must be null or name a client")
    commit = raw["commit_sha"]
    if commit is not None:
        commit = _text(commit, "commit_sha")
    state = raw["state"]
    _require(state in ("active", "revoked"), "state is not known")
    revoked_at = raw["revoked_at"]
    _require(
        (revoked_at is None) == (state == "active"),
        "revoked_at must be set exactly when the entry is revoked",
    )
    if revoked_at is not None:
        revoked_at = _time(revoked_at, "revoked_at")
    return Entry(
        alias=_name(raw["alias"], "alias"),
        former_aliases=_names(raw["former_aliases"], "former_aliases"),
        repo_id=_uuid(raw["repo_id"], "repo_id"),
        generation_id=_uuid(raw["generation_id"], "generation_id"),
        commit_sha=commit,
        disclosure_destination=_text(
            raw["disclosure_destination"], "disclosure_destination"
        ),
        capabilities=capabilities,
        clients=clients,
        approved_at=_time(raw["approved_at"], "approved_at"),
        state=state,
        revoked_at=revoked_at,
    )


def _origin(value: object) -> str:
    try:
        return parse_origin(value)
    except (ConfigError, ValueError):
        raise StoreError("foundry_origin is not a scheme, host and port") from None


def parse_store(data: object) -> Store:
    raw = _fields(data, _STORE_FIELDS, "the store")
    version = raw["schema_version"]
    _require(
        type(version) is int and version == SCHEMA_VERSION,
        "the schema version is not supported",
    )
    revision = raw["revision"]
    _require(type(revision) is int and revision >= 0, "revision is not a count")
    change = raw["last_change_id"]
    if change is not None:
        change = _uuid(change, "last_change_id")
    if not isinstance(raw["entries"], list):
        raise StoreError("entries must be a list")
    entries = tuple(_entry(item) for item in raw["entries"])

    repositories = [e.repo_id for e in entries]
    _require(
        len(set(repositories)) == len(repositories),
        "a repository has more than one entry",
    )
    aliases = [name for e in entries for name in (e.alias, *e.former_aliases)]
    _require(len(set(aliases)) == len(aliases), "an alias is used more than once")
    return Store(revision, change, _origin(raw["foundry_origin"]), entries)


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    _require(len(out) == len(pairs), "a field is repeated")
    return out


def _decode(content: bytes) -> Store:
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        raise StoreError("the store is not valid JSON") from None
    return parse_store(data)


def _read_bytes(path: Path) -> bytes:
    """Read the local file, retrying a bounded number of times (FR-017). A
    missing file is reported as such, at once."""
    for attempt in range(1, _READ_ATTEMPTS + 1):
        try:
            return host.read_private(path)
        except FileNotFoundError:
            raise
        except host.UnsafeStore:
            raise StoreError("others can write the store") from None
        except OSError:
            if attempt == _READ_ATTEMPTS:
                raise StoreError("the store could not be read") from None
            time.sleep(_READ_WAIT_SECONDS)
    raise AssertionError("unreachable")


def read_store(path: Path) -> Store:
    try:
        content = _read_bytes(path)
    except FileNotFoundError:
        raise StoreError("there is no store") from None
    return _decode(content)


# --- the writer ----------------------------------------------------------------


def _serialise(store: Store) -> dict[str, Any]:
    # A JSON round trip turns tuples into the lists a reader will see.
    return json.loads(json.dumps({"schema_version": SCHEMA_VERSION, **asdict(store)}))


def _keeping_aliases(new: Entry, old: Entry) -> Entry:
    """Every alias the repository has had stays its own (FR-018)."""
    kept = dict.fromkeys((*old.former_aliases, old.alias, *new.former_aliases))
    kept.pop(new.alias, None)
    return replace(new, former_aliases=tuple(kept))


def load_for_write(path: Path) -> Store | None:
    """The store a writer starts from, or None when there is none yet. Call it
    only while holding the writer lock."""
    try:
        return _decode(_read_bytes(path))
    except FileNotFoundError:
        return None


def next_store(
    current: Store | None,
    entry: Entry,
    *,
    expected: Entry | None,
    change_id: str,
    origin: str,
) -> tuple[bytes, Store, tuple[Entry, ...]]:
    """The store after adding or replacing the entry of ``entry.repo_id``: what
    to write, what a reader will see, and the other entries it revokes.

    ``expected`` is the entry the change was decided on, or None if there was
    none. ``origin`` is the Foundry the entry was approved against; a different
    one revokes every other entry (FR-015).
    """
    entries = list(current.entries) if current else []
    existing = next((e for e in entries if e.repo_id == entry.repo_id), None)
    if existing != expected:
        raise ChangeAbandoned
    origin = _origin(origin)
    revoked: tuple[Entry, ...] = ()
    if current and current.foundry_origin != origin:
        revoked = tuple(
            replace(e, state="revoked", revoked_at=entry.approved_at)
            for e in entries
            if e.state == "active" and e.repo_id != entry.repo_id
        )
        by_repository = {e.repo_id: e for e in revoked}
        entries = [by_repository.get(e.repo_id, e) for e in entries]
    if existing is None:
        entries.append(entry)
    else:
        position = next(
            i for i, e in enumerate(entries) if e.repo_id == entry.repo_id
        )
        entries[position] = _keeping_aliases(entry, existing)
    revision = (current.revision if current else 0) + 1
    data = _serialise(Store(revision, change_id, origin, tuple(entries)))
    written = parse_store(data)  # never write what a reader would refuse
    return json.dumps(data, indent=2).encode("utf-8"), written, revoked


def put_entry(
    path: Path,
    entry: Entry,
    *,
    expected: Entry | None,
    change_id: str,
    origin: str,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
) -> Store:
    """``next_store`` written under the writer lock, without an audit record.
    Commands use ``changes.commit``."""
    with host.lock(path, lock_timeout):
        content, written, _ = next_store(
            load_for_write(path),
            entry,
            expected=expected,
            change_id=change_id,
            origin=origin,
        )
        host.atomic_write(path, content)
        return written
