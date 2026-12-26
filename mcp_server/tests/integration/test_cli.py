"""The store commands (spec 031 FR-002, FR-018, FR-026, FR-046, FR-070, FR-090,
FR-091; SC-S8)."""

import json
import os
import subprocess
import sys

import pytest

from fake_foundry import COMMIT, GEN_ID, NEW_GEN_ID, REPO_ID, approval_data
from foundry_mcp import __main__, audit, host

from cli_helpers import ORIGIN, Commands, Terminal

OTHER = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def commands(tmp_path, fake):
    fake.gaps = [
        {"category": "file_not_stored", "path": ".env", "reason": "secret_file_name"}
    ]
    return Commands(tmp_path, fake)


def history(commands):
    commands.run("history")
    return commands.output


def test_a_first_approval_shows_what_it_covers_and_stores_it(commands):
    assert commands.approve() == 0
    for expected in (
        "httpx",
        "main",
        COMMIT[:12],
        "2026-12-2",
        "Files not stored:",
        "local test client only",
        "content",
        "claude-code",
        "does not control access",
    ):
        assert expected in commands.output
    assert "verified" not in commands.output.lower()
    entry = commands.entry()
    assert (entry.repo_id, entry.generation_id) == (REPO_ID, GEN_ID)
    assert entry.capabilities == ("content",) and entry.clients == ("claude-code",)
    assert "grant 'httpx'" in history(commands) and "[applied]" in commands.output


def test_without_the_typed_name_nothing_changes(commands):
    assert commands.approve(types=("yes",)) == 1
    assert "not confirmed" in commands.output and not commands.path.exists()


@pytest.mark.parametrize("piped", ["stdin", "stdout"])
def test_confirmation_cannot_come_from_a_pipe(commands, piped):
    stdin = Terminal("httpx", tty=piped != "stdin")
    assert commands.approve(stdin=stdin, tty=piped != "stdout") == 1
    assert "interactive terminal" in commands.output and not commands.path.exists()


@pytest.mark.parametrize("flag", ["--yes", "-y", "--confirm=httpx", "--any"])
def test_no_option_supplies_the_confirmation(commands, flag):
    assert commands.approve(flag, types=()) == 2
    assert not commands.path.exists()


def test_a_real_process_refuses_piped_confirmation(tmp_path):
    record = tmp_path / "record.json"
    record.write_text(json.dumps(approval_data(foundry_origin="http://127.0.0.1:9")))
    store = tmp_path / "approvals.json"
    done = subprocess.run(
        [sys.executable, "-m", "foundry_mcp", "import", str(record),
         "--any-client", "--store", str(store)],
        input="httpx-dev\n",
        capture_output=True,
        text=True,
        # Windows cannot load its socket library without SystemRoot.
        env={
            "PATH": "",
            "FOUNDRY_MCP_CONFIRM": "httpx-dev",
            **{k: os.environ[k] for k in ("SystemRoot",) if k in os.environ},
        },
        timeout=60,
    )
    assert done.returncode == 1 and "interactive terminal" in done.stdout
    assert not store.exists()


def test_renewal_shows_both_generations_and_keeps_the_binding(commands, fake):
    commands.approve()
    fake.current_generation = NEW_GEN_ID
    # The approval name alone: no origin, destination or client again.
    assert commands.run("approve", "httpx", types=("httpx",)) == 0
    assert f"{GEN_ID} -> {NEW_GEN_ID}" in commands.output
    entry = commands.entry()
    assert entry.generation_id == NEW_GEN_ID and entry.clients == ("claude-code",)
    assert "renew 'httpx'" in history(commands)


def test_removing_a_binding_asks_for_its_own_confirmation(commands, fake):
    commands.approve()
    fake.current_generation = NEW_GEN_ID
    before = commands.path.read_bytes()

    assert commands.run("approve", "httpx", "--any-client", types=("httpx",)) == 1
    assert commands.path.read_bytes() == before
    assert "claude-code" in commands.output and "reports no name" in commands.output

    types = ("any client", "httpx")
    assert commands.run("approve", "httpx", "--any-client", types=types) == 0
    assert commands.entry().clients is None


def test_narrowing_needs_no_terminal(commands):
    commands.approve("--structure")
    assert commands.run("approve", "httpx", "--no-structure", tty=False) == 0
    assert commands.entry().capabilities == ("content",)
    assert "narrow 'httpx'" in history(commands)


def test_nothing_to_change_writes_nothing(commands):
    commands.approve()
    before = commands.path.read_bytes()
    assert commands.run("approve", "httpx", tty=False) == 0
    assert "Nothing to change" in commands.output
    assert commands.path.read_bytes() == before


def test_an_ambiguous_name_is_refused(commands, fake):
    fake.add_repository(OTHER, NEW_GEN_ID).name = "httpx"
    assert commands.approve() == 1
    assert REPO_ID in commands.output and OTHER in commands.output
    assert not commands.path.exists()
    assert commands.approve("--repo", REPO_ID) == 0


def test_an_unknown_name_is_refused(commands):
    assert commands.run("approve", "nothing", "--origin", ORIGIN) == 1
    assert "no repository called 'nothing'" in commands.output


def test_a_change_while_deciding_is_abandoned(commands, fake):
    def reingest():
        fake.current_generation = NEW_GEN_ID

    stdin = Terminal("httpx", on_read=reingest)
    assert commands.approve(stdin=stdin) == 1
    assert "changed while you" in commands.output and not commands.path.exists()


def test_revoke_needs_no_confirmation_and_says_what_it_cannot_do(commands, fake):
    commands.approve()
    fake.requests.clear()
    assert commands.run("revoke", "httpx", tty=False) == 0
    assert "cannot be recalled" in commands.output
    assert commands.entry().state == "revoked" and fake.requests == []
    assert commands.run("revoke", "httpx") == 1


def test_list_shows_every_entry(commands):
    commands.run("list")
    assert "Nothing is approved" in commands.output
    commands.approve()
    commands.run("revoke", "httpx")
    commands.run("list")
    assert "[revoked" in commands.output and GEN_ID in commands.output


def test_history_never_presents_an_unfinished_change_as_a_grant(commands):
    commands.approve()
    entry = commands.entry()
    audit.append(
        audit.log_path(commands.path),
        [audit.intent("d" * 8 + "-unfinished", "widen", entry, entry, 9)],
    )
    assert "not a grant" in history(commands)


def test_import_copies_a_legacy_file_and_leaves_it(commands, tmp_path):
    record = tmp_path / "record.json"
    record.write_text(
        json.dumps(approval_data(structural_metadata_approved=True, extra="x"))
    )
    before = record.read_bytes()
    assert commands.run("import", str(record), types=("httpx-dev",)) == 1
    assert "--client" in commands.output

    args = ("import", str(record), "--client", "codex")
    assert commands.run(*args, types=("httpx-dev",)) == 0
    assert "unknown field, ignored: extra" in commands.output
    assert commands.entry().capabilities == ("content", "structure")
    assert record.read_bytes() == before
    assert "import 'httpx-dev'" in history(commands)


def test_an_unusable_store_is_left_alone(commands):
    commands.path.write_bytes(b"{")
    assert commands.approve() == 1
    assert "cannot be used" in commands.output
    assert commands.path.read_bytes() == b"{"


def test_a_command_is_recognised_only_as_the_first_argument(tmp_path, capsys):
    store = tmp_path / "approvals.json"
    assert __main__.main(["list", "--store", str(store)]) == 0
    assert "Nothing is approved" in capsys.readouterr().out
    assert __main__.main(["--store", str(store), "--approval", "x"]) == 2


def test_the_default_store_is_the_platform_one(monkeypatch, tmp_path, capsys):
    path = tmp_path / "default.json"
    monkeypatch.setattr(host, "default_store_path", lambda: path)
    assert __main__.main(["list"]) == 0
    assert "Nothing is approved" in capsys.readouterr().out


def test_nothing_the_server_imports_can_write_the_store():
    """FR-001: the writer is reachable from the command line only."""
    probe = (
        "import sys, foundry_mcp.server as s; "
        "print(sorted(m for m in sys.modules if m in "
        "('foundry_mcp.changes', 'foundry_mcp.cli', 'foundry_mcp.doctor')))"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=60
    )
    assert done.stdout.strip() == "[]", done.stderr
