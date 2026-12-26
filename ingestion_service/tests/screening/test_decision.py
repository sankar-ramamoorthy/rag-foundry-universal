"""#548 (spec 026 FR-006): the decision for one file fails closed."""

import hashlib

import pytest

from src.core.screening import decision

pytestmark = pytest.mark.unit

V = "Zq7xPlanted9"


def test_a_passing_file_has_the_digest_of_its_bytes():
    data = b"x = 1\r\n"
    got = decision.decide("a.py", data)
    assert (got.outcome, got.reason) == ("passed", None)
    assert got.digest == hashlib.sha256(data).hexdigest()


def test_a_credential_withholds_without_carrying_the_value():
    got = decision.decide("a.py", f'password = "{V}"\n'.encode())
    assert (got.outcome, got.reason) == ("withheld", "credential_detected")
    assert got.rule and got.digest is None
    assert V not in repr(got)


def test_a_screening_failure_withholds(monkeypatch):
    def broken(*args):
        raise RuntimeError(V)

    monkeypatch.setattr(decision, "screen_text", broken)
    got = decision.decide("a.py", b"x = 1\n")
    assert (got.outcome, got.reason) == ("withheld", "screening_failed")
    assert V not in repr(got)


def test_oversize_input_withholds():
    got = decision.decide("a.py", b"x" * 11, max_bytes=10)
    assert (got.outcome, got.reason) == ("withheld", "too_large")


@pytest.mark.parametrize("data", [b"\xff\xfe\x00", b"a\x00b"])
def test_what_is_not_text_is_not_eligible(data):
    got = decision.decide("a.py", data)
    assert (got.outcome, got.reason) == ("not_eligible", "not_text")


@pytest.mark.parametrize("path", [".env", "deploy/server.pem", "secrets/a.yml"])
def test_a_secret_file_name_withholds_unread(path):
    got = decision.decide(path, b"anything")
    assert (got.outcome, got.reason) == ("withheld", "secret_file_name")


def test_newlines_and_a_byte_order_mark_do_not_hide_a_credential():
    data = f'\ufeffx = 1\r\npassword = "{V}"\r\n'.encode()
    assert decision.decide("a.py", data).outcome == "withheld"


def test_extracted_document_text_is_judged_as_prose():
    assert decision.screen_document(f"Password: {V}")
    assert decision.screen_document("Token: see below for details") is None
