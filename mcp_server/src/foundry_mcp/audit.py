"""The audit log of approval changes (spec 031 FR-060 to FR-064).

One JSON object per line, beside the store. It records what changed, never source
text, a path, a cursor or a secret. It is not tamper-evident against the same
user, and it is kept until the user removes it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, host
from .store import Entry, Store


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_path(store: Path) -> Path:
    return store.with_name(store.name + ".audit.jsonl")


def intent(
    change_id: str,
    action: str,
    entry: Entry,
    previous: Entry | None,
    revision: int,
) -> dict[str, Any]:
    """What is about to be done to one entry. ``revision`` is the store's once
    it has been done."""
    return {
        "change_id": change_id,
        "time": now(),
        "action": action,
        "outcome": "intent",
        "alias": entry.alias,
        "repo_id": entry.repo_id,
        "old_generation_id": previous.generation_id if previous else None,
        "new_generation_id": entry.generation_id,
        "destination": entry.disclosure_destination,
        "capabilities": list(entry.capabilities),
        "clients": None if entry.clients is None else list(entry.clients),
        "revision": revision,
        "adapter_version": __version__,
    }


def outcome(change_id: str, result: str) -> dict[str, Any]:
    return {"change_id": change_id, "time": now(), "outcome": result}


def append(log: Path, records: list[dict[str, Any]]) -> None:
    lines = "".join(json.dumps(record) + "\n" for record in records)
    host.append_private(log, lines.encode("utf-8"))


def read(log: Path) -> tuple[list[dict[str, Any]], int]:
    """The records, and how many lines could not be read as one."""
    try:
        content = log.read_bytes()
    except FileNotFoundError:
        return [], 0
    records, damaged = [], 0
    for line in content.split(b"\n"):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            record = None
        if isinstance(record, dict) and "change_id" in record:
            records.append(record)
        else:
            damaged += 1
    return records, damaged


def unsettled(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The first intent of each change that has no outcome."""
    done = {r["change_id"] for r in records if r.get("outcome") != "intent"}
    pending: dict[str, dict[str, Any]] = {}
    for record in records:
        if record.get("outcome") == "intent" and record["change_id"] not in done:
            pending.setdefault(record["change_id"], record)
    return pending


def _what_happened(record: dict[str, Any], store: Store | None) -> str:
    if store and store.last_change_id == record["change_id"]:
        return "applied"
    if (store.revision if store else 0) < record.get("revision", 0):
        return "not_applied"
    return "unknown"


def settle(log: Path, store: Store | None) -> list[tuple[str, str]]:
    """Give each unsettled intent an outcome from the store's last change
    identifier (FR-062). Call it only while holding the writer lock."""
    records, _ = read(log)
    found = [
        (change_id, _what_happened(record, store))
        for change_id, record in unsettled(records).items()
    ]
    if found:
        append(log, [outcome(change_id, result) for change_id, result in found])
    return found
