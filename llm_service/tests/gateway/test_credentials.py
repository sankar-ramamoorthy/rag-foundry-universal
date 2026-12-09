"""Credentials: caller token, admin secret and keys (FR-001, FR-002, FR-047,
FR-053; acceptance 1 and 17)."""

import os
import re
import sys

import pytest

from src.core import provider_capture
from src.gateway import credentials
from tests.gateway.conftest import ADMIN_SECRET, CALLER_TOKEN, posix_mode

TOKEN_FORMAT = re.compile(r"[A-Za-z0-9_-]{43}\n?")


def test_a_generated_token_is_one_file_with_the_agreed_format(gw):
    credentials.ensure()

    files = sorted(p.name for p in gw.tokens.iterdir())
    assert files == ["caller-token"]
    content = (gw.tokens / "caller-token").read_text(encoding="ascii")
    assert TOKEN_FORMAT.fullmatch(content)
    assert credentials.caller_token() == content.strip()


def test_the_token_survives_a_restart(gw):
    credentials.ensure()
    first = credentials.caller_token()
    admin = credentials.admin_secret()
    signing = credentials.signing_key()

    credentials.ensure()  # a restart runs the same start-up again

    assert credentials.caller_token() == first
    assert credentials.admin_secret() == admin
    assert credentials.signing_key() == signing


def test_a_supplied_token_is_used_and_no_file_is_written(gw, monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    credentials.ensure()

    assert credentials.caller_token() == CALLER_TOKEN
    assert not gw.tokens.exists() or list(gw.tokens.iterdir()) == []


def test_a_supplied_admin_secret_is_used_and_no_file_is_written(gw, monkeypatch):
    monkeypatch.setenv("LLM_ADMIN_SECRET", ADMIN_SECRET)
    credentials.ensure()

    assert credentials.admin_secret() == ADMIN_SECRET
    assert not (gw.state / "admin-secret").exists()


def test_a_generated_admin_secret_is_kept_in_the_state_directory(gw):
    credentials.ensure()

    assert (gw.state / "admin-secret").is_file()
    assert credentials.admin_secret() == (gw.state / "admin-secret").read_text().strip()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_secret_files_are_private_and_the_token_is_readable(gw):
    credentials.ensure()

    assert posix_mode(gw.state / "admin-secret") == 0o600
    assert posix_mode(gw.state / "signing.key") == 0o600
    assert posix_mode(gw.state / "fingerprint.key") == 0o600
    assert posix_mode(gw.tokens / "caller-token") == 0o644


def test_generated_credentials_differ(gw):
    credentials.ensure()

    assert credentials.caller_token() != credentials.admin_secret()
    assert credentials.credentials_distinct()


def test_equal_credentials_are_detected(gw, monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    monkeypatch.setenv("LLM_ADMIN_SECRET", CALLER_TOKEN)
    credentials.ensure()

    assert not credentials.credentials_distinct()


def test_a_damaged_token_file_is_replaced_not_trusted(gw):
    gw.tokens.mkdir(parents=True)
    (gw.tokens / "caller-token").write_text("short", encoding="ascii")

    credentials.ensure()

    assert TOKEN_FORMAT.fullmatch((gw.tokens / "caller-token").read_text())
    assert [p.name for p in gw.tokens.iterdir()] == ["caller-token"]


def test_rewriting_the_token_leaves_no_temporary_file(gw):
    credentials.ensure()
    for _ in range(3):
        credentials.write_token_file(credentials.new_token())

    assert [p.name for p in gw.tokens.iterdir()] == ["caller-token"]


def test_a_failed_write_keeps_the_old_token(gw, monkeypatch):
    credentials.ensure()
    before = (gw.tokens / "caller-token").read_text()

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError):
        credentials.write_token_file(credentials.new_token())

    assert (gw.tokens / "caller-token").read_text() == before
    assert [p.name for p in gw.tokens.iterdir()] == ["caller-token"]


def test_replacing_the_signing_key_keeps_the_fingerprint_key(gw):
    credentials.ensure()
    signing, fingerprint = credentials.signing_key(), credentials.fingerprint_key()

    credentials.replace_signing_key()

    assert credentials.signing_key() != signing
    assert credentials.fingerprint_key() == fingerprint


def test_keys_are_long_enough(gw):
    credentials.ensure()
    signing, fingerprint = credentials.signing_key(), credentials.fingerprint_key()

    assert signing is not None and len(signing) >= 32
    assert fingerprint is not None and len(fingerprint) >= 32


def test_an_unusable_token_directory_does_not_stop_start_up(gw, monkeypatch):
    blocker = gw.tmp / "a-file"
    blocker.write_text("x")
    monkeypatch.setenv("LLM_GATEWAY_TOKEN_DIR", str(blocker / "tokens"))

    credentials.ensure()  # must not raise

    assert credentials.caller_token() is None


def test_an_unusable_state_directory_disables_the_keys(gw, monkeypatch):
    blocker = gw.tmp / "a-file"
    blocker.write_text("x")
    monkeypatch.setenv("LLM_GATEWAY_STATE_DIR", str(blocker / "state"))

    credentials.ensure()

    assert credentials.signing_key() is None
    assert credentials.admin_secret() is None


def test_credentials_are_registered_for_redaction(gw):
    credentials.ensure()
    token = credentials.caller_token()
    admin = credentials.admin_secret()
    assert token is not None and admin is not None

    scrubbed = provider_capture.scrub_secrets(f"a {token} b {admin} c")

    assert token not in scrubbed
    assert admin not in scrubbed
