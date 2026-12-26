"""``foundry-mcp doctor`` (spec 031 FR-053, FR-054; ruling OD3)."""

import json

import pytest

from fake_foundry import NEW_GEN_ID, approval_data
from foundry_mcp import audit

from cli_helpers import Commands


@pytest.fixture
def commands(tmp_path, fake):
    commands = Commands(tmp_path, fake)
    commands.approve()
    return commands


def test_a_healthy_store_passes(commands, fake):
    fake.requests.clear()
    assert commands.run("doctor") == 0
    for expected in ("version", "revision 1", "audit log", "approval 'httpx'"):
        assert expected in commands.output
    assert "PROBLEM" not in commands.output
    assert {r.method for r in fake.requests} == {"GET"}
    assert not any(r.path.endswith("/ask") for r in fake.requests)


def test_a_superseded_approval_names_no_new_generation(commands, fake):
    fake.current_generation = NEW_GEN_ID
    assert commands.run("doctor") == 1
    assert "superseded: renew with `foundry-mcp approve httpx`" in commands.output
    assert NEW_GEN_ID not in commands.output


def test_an_unavailable_repository(commands, fake):
    fake.overrides["readiness"] = fake.error(503, "unavailable")
    assert commands.run("doctor") == 1
    assert "no ready generation" in commands.output


def test_an_unreachable_foundry(commands, fake):
    fake.overrides["repos"] = fake.error(503, "unavailable")
    assert commands.run("doctor") == 1
    assert "PROBLEM  Foundry" in commands.output


def test_a_damaged_store(commands):
    commands.path.write_bytes(b"{")
    assert commands.run("doctor") == 1
    assert "not valid JSON" in commands.output and "refused" in commands.output


def test_an_unfinished_change_is_settled(commands):
    entry = commands.entry()
    log = audit.log_path(commands.path)
    audit.append(log, [audit.intent("unfinished", "widen", entry, entry, 9)])
    assert commands.run("doctor") == 0
    assert "settled: not_applied" in commands.output


def test_a_registration_sees_only_its_scope(commands):
    assert commands.run("doctor", "--client", "codex") == 0
    assert "0 approval(s)" in commands.output
    assert "approval 'httpx'" not in commands.output
    commands.run("doctor", "--alias", "httpx", "--client", "claude-code")
    assert "approval 'httpx'" in commands.output


def test_a_legacy_file_with_unknown_fields_is_reported(commands, tmp_path):
    record = tmp_path / "record.json"
    record.write_text(json.dumps(approval_data(structual_metadata_approved=True)))
    assert commands.run("doctor", "--approval", str(record)) == 1
    assert "structual_metadata_approved" in commands.output
