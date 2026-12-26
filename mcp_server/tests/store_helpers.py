"""Builders for the approval store (spec 031 data-model.md).

Stores are written only into a test's temporary directory.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fake_foundry import COMMIT, GEN_ID, REPO_ID

CHANGE_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ORIGIN = "http://foundry.test"
WHEN = "2026-12-25T00:00:00Z"


def store_entry(**over: Any) -> dict[str, Any]:
    entry = {
        "alias": "httpx-dev",
        "former_aliases": [],
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": COMMIT,
        "disclosure_destination": "local test client only",
        "capabilities": ["content"],
        "clients": None,
        "approved_at": WHEN,
        "state": "active",
        "revoked_at": None,
    }
    entry.update(over)
    return entry


def revoked(**over: Any) -> dict[str, Any]:
    return store_entry(state="revoked", revoked_at=WHEN, **over)


def store_data(*entries: dict[str, Any], **over: Any) -> dict[str, Any]:
    data = {
        "schema_version": 1,
        "revision": 1,
        "last_change_id": CHANGE_ID,
        "foundry_origin": ORIGIN,
        "entries": list(entries),
    }
    data.update(over)
    return data


def write_raw(path: Path, content: str | bytes) -> Path:
    """Put bytes at the store path as an owner-only file, bypassing the writer."""
    raw = content.encode("utf-8") if isinstance(content, str) else content
    beside = path.with_name(path.name + ".test-tmp")
    fd = os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)
    os.replace(beside, path)
    return path


def write_data(path: Path, data: dict[str, Any]) -> Path:
    return write_raw(path, json.dumps(data))


REPO_B = "44444444-4444-4444-8444-444444444444"


def one(**over):
    return store_data(store_entry(**over))


def without(data, key):
    data.pop(key)
    return data


def without_entry_key(key):
    return store_data(without(store_entry(), key))


INVALID_STORES: dict[str, Any] = {
    "not an object": [],
    "unknown store field": store_data(extra=1),
    "unknown entry field": one(extra=1),
    "missing schema_version": without(store_data(), "schema_version"),
    "missing revision": without(store_data(), "revision"),
    "missing last_change_id": without(store_data(), "last_change_id"),
    "missing foundry_origin": without(store_data(), "foundry_origin"),
    "missing entries": without(store_data(), "entries"),
    **{
        f"missing entry {key}": without_entry_key(key)
        for key in store_entry()
    },
    "older schema": store_data(schema_version=0),
    "newer schema": store_data(schema_version=2),
    "schema version as text": store_data(schema_version="1"),
    "schema version as boolean": store_data(schema_version=True),
    "schema version as float": store_data(schema_version=1.0),
    "negative revision": store_data(revision=-1),
    "revision as boolean": store_data(revision=True),
    "change id not a uuid": store_data(last_change_id="x"),
    "origin with a path": store_data(foundry_origin="http://foundry.test/api"),
    "origin with a password": store_data(foundry_origin="http://u:p@foundry.test"),
    "origin not text": store_data(foundry_origin=1),
    "entries not a list": store_data(entries={}),
    "entry not an object": store_data(entries=["x"]),
    "empty alias": one(alias=""),
    "padded alias": one(alias=" a "),
    "alias not text": one(alias=7),
    "former aliases not a list": one(former_aliases="x"),
    "empty former alias": one(former_aliases=[""]),
    "repo id not a uuid": one(repo_id="x"),
    "repo id not canonical": one(repo_id="AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA"),
    "generation id not a uuid": one(generation_id=None),
    "commit blank": one(commit_sha=" "),
    "commit not text": one(commit_sha=5),
    "destination blank": one(disclosure_destination=" "),
    "no capability": one(capabilities=[]),
    "structure without content": one(capabilities=["structure"]),
    "unknown capability": one(capabilities=["content", "write"]),
    "repeated capability": one(capabilities=["content", "content"]),
    "capabilities not a list": one(capabilities="content"),
    "empty client list": one(clients=[]),
    "blank client": one(clients=[""]),
    "clients not a list": one(clients="claude-code"),
    "approved_at not a time": one(approved_at="yesterday"),
    "unknown state": one(state="paused"),
    "revoked without a time": one(state="revoked"),
    "active with a revocation time": one(revoked_at=WHEN),
    "revoked_at not a time": one(state="revoked", revoked_at="never"),
    "duplicate repository": store_data(store_entry(), store_entry(alias="b")),
    "duplicate alias": store_data(store_entry(), store_entry(repo_id=REPO_B)),
    "alias is another's former alias": store_data(
        store_entry(),
        store_entry(alias="b", former_aliases=["httpx-dev"], repo_id=REPO_B),
    ),
    "alias of a revoked repository": store_data(
        revoked(), store_entry(repo_id=REPO_B)
    ),
    "alias among its own former aliases": one(former_aliases=["httpx-dev"]),
}
