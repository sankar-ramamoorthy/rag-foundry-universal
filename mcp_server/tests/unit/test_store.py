"""The approval store: strict schema, fail closed, one writer at a time
(spec 031 FR-011, FR-012, FR-014, FR-015, FR-017, FR-018, FR-081; data-model.md).

Runs on Linux and Windows in CI.
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace

import pytest
from store_helpers import (
    CHANGE_ID,
    INVALID_STORES,
    ORIGIN,
    WHEN,
    one,
    store_data,
    store_entry,
    write_data,
    write_raw,
)

from foundry_mcp import host, store

pytestmark = pytest.mark.unit

REPO_B = "44444444-4444-4444-8444-444444444444"
REPO_C = "55555555-5555-4555-8555-555555555555"
NEXT_CHANGE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SECRET = "PLANTED_DESTINATION_5b1f"


def test_a_valid_store_is_read(tmp_path):
    path = write_data(tmp_path / "s.json", one(clients=["claude-code"]))
    loaded = store.read_store(path)
    assert loaded.revision == 1 and loaded.foundry_origin == ORIGIN
    (entry,) = loaded.entries
    assert entry.alias == "httpx-dev" and entry.clients == ("claude-code",)
    assert entry.capabilities == ("content",) and entry.state == "active"


def test_an_empty_store_is_valid(tmp_path):
    path = write_data(tmp_path / "s.json", store_data(last_change_id=None))
    assert store.read_store(path).entries == ()


@pytest.mark.parametrize("data", INVALID_STORES.values(), ids=INVALID_STORES.keys())
def test_every_invalid_store_is_rejected_whole(tmp_path, data):
    path = write_data(tmp_path / "s.json", data)
    with pytest.raises(store.StoreError):
        store.read_store(path)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{",
        json.dumps(store_data(store_entry()))[:-10],
        '{"schema_version":1,"schema_version":1,"revision":1,'
        '"last_change_id":null,"foundry_origin":"http://f.test","entries":[]}',
        b"\xff\xfe\x00",
        "[" * 20000,
    ],
    ids=["empty", "open brace", "truncated", "repeated key", "not utf-8", "deep"],
)
def test_unparsable_content_is_rejected(tmp_path, content):
    path = write_raw(tmp_path / "s.json", content)
    with pytest.raises(store.StoreError):
        store.read_store(path)


def test_a_missing_store_is_rejected(tmp_path):
    with pytest.raises(store.StoreError):
        store.read_store(tmp_path / "none.json")


def test_an_unreadable_store_is_rejected_after_a_bounded_retry(tmp_path, monkeypatch):
    calls = []

    def refuse(_path):
        calls.append(1)
        raise PermissionError("locked")

    monkeypatch.setattr(store.host, "read_private", refuse)
    with pytest.raises(store.StoreError):
        store.read_store(tmp_path / "s.json")
    assert 1 < len(calls) <= 5


def test_a_read_that_fails_once_is_retried(tmp_path, monkeypatch):
    path = write_data(tmp_path / "s.json", store_data())
    real, calls = host.read_private, []

    def busy_once(p):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("in use")
        return real(p)

    monkeypatch.setattr(store.host, "read_private", busy_once)
    assert store.read_store(path).entries == ()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_an_unsafe_store_is_rejected(tmp_path):
    path = write_data(tmp_path / "s.json", store_data())
    path.chmod(0o666)
    with pytest.raises(store.StoreError):
        store.read_store(path)


@pytest.mark.parametrize(
    "data",
    [
        one(disclosure_destination=SECRET, extra=1),
        one(alias=f" {SECRET}"),
        store_data(foundry_origin=f"http://{SECRET}/path"),
        {SECRET: 1},
    ],
    ids=["unknown field", "bad alias", "bad origin", "unknown key"],
)
def test_the_reason_names_no_stored_value(tmp_path, data):
    path = write_data(tmp_path / "s.json", data)
    with pytest.raises(store.StoreError) as caught:
        store.read_store(path)
    assert SECRET not in str(caught.value)
    # No chained exception that could carry the value.
    error = caught.value
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


# --- the writer ----------------------------------------------------------------


def entry(**over) -> store.Entry:
    return store.parse_store(store_data(store_entry(**over))).entries[0]


def put(path, new, expected=None, change_id=CHANGE_ID, origin=ORIGIN):
    return store.put_entry(
        path, new, expected=expected, change_id=change_id, origin=origin
    )


def test_the_first_write_creates_the_store(tmp_path):
    path = tmp_path / "s.json"
    written = put(path, entry())
    assert written == store.read_store(path)
    assert written.revision == 1 and written.last_change_id == CHANGE_ID
    assert written.foundry_origin == ORIGIN


def test_each_write_adds_one_revision_and_records_its_change(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    written = put(
        path, entry(alias="b", repo_id=REPO_B), change_id=NEXT_CHANGE
    )
    assert written.revision == 2 and written.last_change_id == NEXT_CHANGE
    assert [e.alias for e in written.entries] == ["httpx-dev", "b"]


@pytest.mark.parametrize("seen", ["nothing", "an older entry"])
def test_a_change_is_abandoned_if_the_entry_moved(tmp_path, seen):
    path = tmp_path / "s.json"
    put(path, entry())
    before = path.read_bytes()
    expected = None if seen == "nothing" else entry(commit_sha="older")
    with pytest.raises(store.ChangeAbandoned):
        put(path, entry(generation_id=REPO_C), expected=expected)
    assert path.read_bytes() == before


def test_an_entry_expected_to_exist_but_absent_abandons_the_change(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    with pytest.raises(store.ChangeAbandoned):
        put(path, entry(alias="b", repo_id=REPO_B), expected=entry(repo_id=REPO_B))


def test_a_new_origin_revokes_every_other_entry(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    put(path, entry(alias="b", repo_id=REPO_B))
    written = put(
        path, entry(alias="c", repo_id=REPO_C), origin="http://other.test"
    )
    assert written.foundry_origin == "http://other.test"
    states = {e.alias: (e.state, e.revoked_at) for e in written.entries}
    assert states == {
        "httpx-dev": ("revoked", WHEN),
        "b": ("revoked", WHEN),
        "c": ("active", None),
    }


def test_the_same_origin_spelt_differently_revokes_nothing(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    written = put(path, entry(alias="b", repo_id=REPO_B), origin=ORIGIN + "/")
    assert all(e.state == "active" for e in written.entries)


def test_a_renamed_entry_keeps_its_old_alias_for_itself(tmp_path):
    path = tmp_path / "s.json"
    first = put(path, entry()).entries[0]
    renamed = put(path, replace(first, alias="new", former_aliases=()), first)
    assert renamed.entries[0].former_aliases == ("httpx-dev",)
    with pytest.raises(store.StoreError):
        put(path, entry(repo_id=REPO_B))  # "httpx-dev" again
    back = put(
        path, replace(renamed.entries[0], alias="httpx-dev"), renamed.entries[0]
    )
    assert back.entries[0].former_aliases == ("new",)


def test_an_alias_stays_taken_after_revocation(tmp_path):
    path = tmp_path / "s.json"
    first = put(path, entry()).entries[0]
    put(path, replace(first, state="revoked", revoked_at=WHEN), first)
    before = path.read_bytes()
    with pytest.raises(store.StoreError):
        put(path, entry(repo_id=REPO_B))
    assert path.read_bytes() == before


def test_the_writer_never_overwrites_an_invalid_store(tmp_path):
    path = write_raw(tmp_path / "s.json", "{")
    with pytest.raises(store.StoreError):
        put(path, entry())
    assert path.read_bytes() == b"{"


def test_the_writer_refuses_an_entry_it_could_not_read_back(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    before = path.read_bytes()
    with pytest.raises(store.StoreError):
        put(path, replace(entry(), alias="b", repo_id=REPO_B, clients=()))
    assert path.read_bytes() == before


def test_a_writer_that_cannot_get_the_lock_writes_nothing(tmp_path):
    path = tmp_path / "s.json"
    put(path, entry())
    before = path.read_bytes()
    with host.lock(path, timeout=5):
        with pytest.raises(host.LockTimeout):
            store.put_entry(
                path,
                entry(alias="b", repo_id=REPO_B),
                expected=None,
                change_id=NEXT_CHANGE,
                origin=ORIGIN,
                lock_timeout=0.2,
            )
    assert path.read_bytes() == before
