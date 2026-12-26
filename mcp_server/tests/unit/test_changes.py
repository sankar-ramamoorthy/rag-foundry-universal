"""The writer and its ordering (spec 031 FR-014, FR-015, FR-060 to FR-063, SC-S6)."""

import subprocess
import sys
from dataclasses import replace

import pytest

from foundry_mcp import audit, changes, host
from foundry_mcp.store import ChangeAbandoned, parse_store, read_store

from store_helpers import ORIGIN, REPO_B, WHEN, store_data, store_entry

CHANGE = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


def entry(**over):
    return parse_store(store_data(store_entry(**over))).entries[0]


def grant(path, new=None, *, expected=None, origin=ORIGIN, **over):
    return changes.commit(
        path,
        new or entry(),
        expected=expected,
        origin=origin,
        action="grant",
        increasing=True,
        **over,
    )


def revoke(path, current, **over):
    return changes.commit(
        path,
        replace(current, state="revoked", revoked_at=WHEN),
        expected=current,
        origin=ORIGIN,
        action="revoke",
        increasing=False,
        **over,
    )


def records(path):
    return audit.read(audit.log_path(path))[0]


def outcomes(path):
    return [(r["outcome"]) for r in records(path)]


@pytest.fixture
def path(tmp_path):
    return tmp_path / "approvals.json"


def test_intent_then_store_then_outcome(path, monkeypatch):
    seen = []
    write = host.atomic_write

    def spy(target, data):
        seen.append(outcomes(path))
        write(target, data)

    monkeypatch.setattr(host, "atomic_write", spy)
    result = grant(path)
    assert seen == [["intent"]] and outcomes(path) == ["intent", "applied"]
    assert result.recorded
    assert read_store(path).last_change_id == records(path)[0]["change_id"]


def test_a_changed_entry_abandons_the_change(path):
    grant(path)
    with pytest.raises(ChangeAbandoned):
        grant(path, entry(alias="other"), expected=None)
    assert outcomes(path) == ["intent", "applied"]


def test_a_failed_check_under_the_lock_abandons_the_change(path):
    def moved():
        raise ChangeAbandoned

    with pytest.raises(ChangeAbandoned):
        grant(path, verify=moved)
    assert not path.exists() and records(path) == []


def test_a_failed_replace_is_recorded_as_not_applied(path, monkeypatch):
    grant(path)
    before = path.read_bytes()

    def fail(target, data):
        raise OSError("disk full")

    monkeypatch.setattr(host, "atomic_write", fail)
    with pytest.raises(changes.WriteFailed):
        revoke(path, entry())
    assert path.read_bytes() == before
    assert outcomes(path)[-2:] == ["intent", "not_applied"]


def _unwritable(monkeypatch):
    def fail(target, data):
        raise OSError("read-only")

    monkeypatch.setattr(host, "append_private", fail)


def test_an_unrecorded_grant_is_not_made(path, monkeypatch):
    _unwritable(monkeypatch)
    with pytest.raises(changes.NotRecorded):
        grant(path)
    assert not path.exists()


def test_a_revocation_proceeds_unrecorded(path, monkeypatch):
    grant(path)
    _unwritable(monkeypatch)
    result = revoke(path, entry())
    assert not result.recorded
    assert read_store(path).entries[0].state == "revoked"


def test_a_new_origin_revokes_and_records_every_other_entry(path):
    grant(path)
    other = entry(alias="b", repo_id=REPO_B)
    grant(path, other, origin="http://elsewhere.test")
    states = {e.alias: e.state for e in read_store(path).entries}
    assert states == {"httpx-dev": "revoked", "b": "active"}
    last = [r for r in records(path) if r["outcome"] == "intent"][-2:]
    assert [r["action"] for r in last] == ["grant", "revoke"]
    assert len({r["change_id"] for r in last}) == 1


class Died(BaseException):
    """Stands for the process ending: no handler runs."""


@pytest.mark.parametrize(
    "after_write, settled", [(False, "not_applied"), (True, "applied")]
)
def test_a_writer_that_dies_is_settled_by_the_next(
    path, monkeypatch, after_write, settled
):
    grant(path)
    write = host.atomic_write

    def die(target, data):
        if after_write:
            write(target, data)
        raise Died

    monkeypatch.setattr(host, "atomic_write", die)
    with pytest.raises(Died):
        revoke(path, entry())
    assert outcomes(path)[-1] == "intent"
    assert read_store(path).entries[0].state == ("revoked" if after_write else "active")

    monkeypatch.setattr(host, "atomic_write", write)
    grant(path, entry(alias="b", repo_id=REPO_B))
    assert outcomes(path)[-3:] == [settled, "intent", "applied"]


KILLED = """
import sys, time
from dataclasses import replace
from pathlib import Path
from foundry_mcp import changes, host
from foundry_mcp.store import read_store

def hang(target, data):
    print("intent written", flush=True)
    time.sleep(60)

host.atomic_write = hang
path = Path(sys.argv[1])
current = read_store(path).entries[0]
changes.commit(
    path, replace(current, state="revoked", revoked_at=current.approved_at),
    expected=current, origin=sys.argv[2], action="revoke", increasing=False,
)
"""


def test_a_killed_writer_leaves_the_old_store_and_no_grant(path):
    grant(path)
    before = path.read_bytes()
    child = subprocess.Popen(
        [sys.executable, "-c", KILLED, str(path), ORIGIN],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "intent written"
    finally:
        child.kill()
        child.wait()
    assert path.read_bytes() == before
    log = audit.log_path(path)
    assert [o for _, o in audit.settle(log, read_store(path))] == ["not_applied"]
