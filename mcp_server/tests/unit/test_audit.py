"""The audit log (spec 031 FR-060 to FR-064)."""

import json
import os
import sys

import pytest

from foundry_mcp import audit
from foundry_mcp.store import parse_store

from store_helpers import CHANGE_ID, store_data, store_entry

FIELDS = {
    "change_id",
    "time",
    "action",
    "outcome",
    "alias",
    "repo_id",
    "old_generation_id",
    "new_generation_id",
    "destination",
    "capabilities",
    "clients",
    "revision",
    "adapter_version",
}
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def intent(change_id=CHANGE_ID, revision=1):
    entry = parse_store(store_data(store_entry())).entries[0]
    return audit.intent(change_id, "grant", entry, None, revision)


def store(**over):
    return parse_store(store_data(store_entry(), **over))


def test_the_log_sits_beside_the_store(tmp_path):
    assert audit.log_path(tmp_path / "approvals.json").parent == tmp_path


def test_an_intent_records_these_fields_and_nothing_else():
    record = intent()
    assert set(record) == FIELDS
    assert record["outcome"] == "intent"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_the_log_is_written_for_its_owner_only(tmp_path):
    log = tmp_path / "audit.jsonl"
    audit.append(log, [intent()])
    assert os.stat(log).st_mode & 0o077 == 0


def test_a_truncated_line_is_tolerated_and_reported(tmp_path):
    log = tmp_path / "audit.jsonl"
    audit.append(log, [intent()])
    with log.open("ab") as handle:
        handle.write(b'{"change_id": "cut')
    records, damaged = audit.read(log)
    assert [r["outcome"] for r in records] == ["intent"] and damaged == 1

    audit.append(log, [audit.outcome(CHANGE_ID, "applied")])
    records, damaged = audit.read(log)
    assert [r["outcome"] for r in records] == ["intent", "applied"] and damaged == 1


def test_a_missing_log_is_empty(tmp_path):
    assert audit.read(tmp_path / "none") == ([], 0)


@pytest.mark.parametrize(
    "current, expected",
    [
        (store(last_change_id=CHANGE_ID, revision=2), "applied"),
        (store(last_change_id=OTHER, revision=1), "not_applied"),
        (None, "not_applied"),
        (store(last_change_id=OTHER, revision=3), "unknown"),
    ],
)
def test_an_intent_without_an_outcome_is_settled(tmp_path, current, expected):
    log = tmp_path / "audit.jsonl"
    audit.append(log, [intent(revision=2)])
    assert audit.settle(log, current) == [(CHANGE_ID, expected)]
    assert json.loads(log.read_text().splitlines()[-1])["outcome"] == expected
    assert audit.settle(log, current) == []
