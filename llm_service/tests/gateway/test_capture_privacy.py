"""What capture may disclose, and Ask beside it (spec 022, slice 6, task S6-3;
FR-021, FR-022, FR-023, FR-024, FR-060; requirement C3).

The scenarios are the ones the slice 2 privacy test already uses: every way a call
can end, each carrying distinct synthetic markers for content and for credentials.
Here they run with capture off and on, and the records themselves are searched.
"""

import json
import logging
import os
from pathlib import Path

import pytest

import src.core.llm_client as llm_client
from src.core import provider_capture
from src.gateway import capture, credentials
from tests.gateway.conftest import (
    ADMIN_SECRET,
    CALLER_TOKEN,
    ENDPOINT_KEY,
    HEADER_SECRET,
)
from tests.gateway.mock_provider import completion
from tests.gateway.test_completions_privacy import (
    CONTENT_MARKERS,
    CREDENTIALS,
    MESSAGE,
    PROVIDER_BODY,
    REPLY,
    scenarios,
    userinfo_alias,  # noqa: F401  (a fixture)
)

CAPTURE_DIR = "LLM_PROVIDER_CAPTURE_DIR"


def stored_text(directory: Path) -> str:
    """Every path and every byte under the capture directory."""
    parts = []
    for path in sorted(directory.rglob("*")):
        parts.append(str(path.relative_to(directory)))
        if path.is_file():
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def key_material():
    state = credentials.state_dir()
    keys = [
        p.read_text(encoding="ascii").strip()
        for p in (state / "signing.key", state / "fingerprint.key")
    ]
    assert all(len(k) == 43 for k in keys)
    return keys


def run_all(served, caplog):
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    with caplog.at_level(logging.DEBUG):
        replies = scenarios(served)
        served.provider.reply_with({"json": completion(REPLY)})
        replies.append(
            served.call({"messages": [{"role": "user", "content": MESSAGE}]})
        )
    assert capture.drain(5)
    pins = [r.request.headers.get("x-foundry-pin", "") for r in replies]
    logs = "\n".join(r.getMessage() for r in caplog.records)
    return replies, [p for p in pins if p], logs


@pytest.mark.usefixtures("userinfo_alias")
def test_with_capture_off_nothing_is_stored_and_nothing_leaks(
    served,
    caplog,
    monkeypatch,
    tmp_path,  # noqa: F811
):
    monkeypatch.delenv(CAPTURE_DIR, raising=False)
    monkeypatch.setenv("LLM_PROVIDER_CAPTURE_RUNTIME_DIR", str(tmp_path / "rt"))
    _, pins, logs = run_all(served, caplog)
    assert not (tmp_path / "rt").exists()  # no record, no directory
    for secret in CREDENTIALS + CONTENT_MARKERS + pins:
        assert secret not in logs


@pytest.mark.usefixtures("userinfo_alias")
def test_records_hold_content_but_no_authentication_material(
    served,
    caplog,
    monkeypatch,
    tmp_path,  # noqa: F811
):
    store = tmp_path / "capture"
    monkeypatch.setenv(CAPTURE_DIR, str(store))
    replies, pins, logs = run_all(served, caplog)
    stored = stored_text(store)
    assert stored

    # authentication material: absent from every record and every path, even here
    forbidden = CREDENTIALS + pins + key_material() + [CALLER_TOKEN, ADMIN_SECRET]
    for secret in forbidden:
        assert secret not in stored, f"{secret[:10]}... was captured"
    for word in ("Authorization", "Bearer", "X-Foundry-Pin", "x-api-key"):
        assert word.lower() not in stored.lower(), f"{word} was captured"
    assert "127.0.0.1" not in stored and "api_base" not in stored  # no address

    # the permitted content is there (this is the disclosure the operator opted into)
    assert MESSAGE in stored and REPLY in stored

    # and the logs and error replies are as clean as with capture off
    for secret in CREDENTIALS + CONTENT_MARKERS + pins:
        assert secret not in logs
    for reply in replies:
        for secret in CREDENTIALS + pins:
            assert secret not in reply.text


def test_a_provider_that_echoes_credentials_is_scrubbed_in_the_record(
    served, caplog, monkeypatch, tmp_path
):
    store = tmp_path / "capture"
    monkeypatch.setenv(CAPTURE_DIR, str(store))
    echoed = f"{ENDPOINT_KEY} {HEADER_SECRET} {CALLER_TOKEN} {ADMIN_SECRET}"
    served.provider.reply_with(
        {"status": 500, "json": {"error": {"message": f"{PROVIDER_BODY} {echoed}"}}}
    )
    response = served.call()
    assert response.status_code == 502
    assert capture.drain(5)
    stored = stored_text(store)
    assert PROVIDER_BODY in stored  # the provider's words are evidence
    for secret in (ENDPOINT_KEY, HEADER_SECRET, CALLER_TOKEN, ADMIN_SECRET):
        assert secret not in stored
    assert "<redacted>" in stored


def test_a_record_is_built_from_named_fields_only():
    """Structural exclusion: the observation has no place for a credential, a header
    or an address, so none can reach serialization."""
    names = set(capture.Observation.__dataclass_fields__)
    assert names == {
        "model", "provider", "connection", "pin_id", "outcome", "attempt", "status",
        "latency_ms", "request_body", "reply_body", "reply_status", "finish_reason",
        "usage_source", "usage", "tool_calls",
    }  # fmt: skip
    assert not any(
        word in name
        for name in names
        for word in ("header", "token", "secret", "key", "url", "address", "auth")
        if name != "pin_id"
    )


def test_a_failure_while_scrubbing_drops_the_record(
    served, caplog, monkeypatch, tmp_path
):
    store = tmp_path / "capture"
    monkeypatch.setenv(CAPTURE_DIR, str(store))

    def explode(record):
        raise RuntimeError("synthetic scrubber failure")

    token = served.pin()
    monkeypatch.setattr(provider_capture, "_serialize", explode)
    with caplog.at_level(logging.INFO):
        response = served.call(token=token)
    assert response.status_code == 200  # the call is untouched
    assert capture.drain(5)
    assert not list(store.rglob("*.json"))  # an unscrubbed record is never written
    assert "synthetic scrubber failure" not in "\n".join(
        r.getMessage() for r in caplog.records
    )


def test_a_record_file_is_owner_only_on_posix(served, monkeypatch, tmp_path):
    if os.name == "nt":
        pytest.skip("POSIX modes are not meaningful on native Windows")
    store = tmp_path / "capture"
    monkeypatch.setenv(CAPTURE_DIR, str(store))
    served.call()
    assert capture.drain(5)
    (file,) = list(store.rglob("*.json"))
    assert file.stat().st_mode & 0o777 == 0o600
    assert store.stat().st_mode & 0o777 == 0o700


# ------------------------------------------------------------------- Ask


class _Message:
    content = "ok"
    reasoning_content = None


class _Choice:
    message = _Message()
    finish_reason = "stop"


class _Usage:
    prompt_tokens, completion_tokens, total_tokens = 1, 1, 2


class _Response:
    choices = [_Choice()]
    usage = _Usage()


async def test_generate_is_identical_before_and_after_a_captured_gateway_call(
    served, monkeypatch, tmp_path
):
    calls = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        return _Response()

    monkeypatch.setattr(llm_client.litellm, "acompletion", fake_acompletion)
    monkeypatch.delenv(CAPTURE_DIR, raising=False)
    context_before = (
        provider_capture.capture_requested(),
        provider_capture.request_capture_ids(),
    )
    before = await llm_client.generate_completion(context="c", query="q", model="local")

    monkeypatch.setenv(CAPTURE_DIR, str(tmp_path / "capture"))
    served.call(headers={"X-LLM-Capture": "true"})  # a captured gateway call
    served.call({"timeout_seconds": 1})
    monkeypatch.delenv(CAPTURE_DIR)

    after = await llm_client.generate_completion(context="c", query="q", model="local")
    assert len(calls) == 2 and calls[0] == calls[1]
    assert before["response"] == after["response"]
    # the gateway left no per-request state behind for Ask
    assert (
        provider_capture.capture_requested(),
        provider_capture.request_capture_ids(),
    ) == context_before  # whatever it was (other tests share the thread), unchanged
    assert provider_capture.is_enabled() is False
    assert capture.drain(5)


def test_the_gateway_never_sets_the_ask_capture_context(served, monkeypatch, tmp_path):
    seen = []
    real = provider_capture.capture_dir

    def spy():
        seen.append(provider_capture.capture_requested())
        return real()

    monkeypatch.setattr(provider_capture, "capture_dir", spy)
    served.call(headers={"X-LLM-Capture": "true"})
    assert capture.drain(5)
    assert not any(seen)  # the gateway used its own decision, not Ask's context
    assert json.dumps(capture.stats()._asdict())  # the counters are plain numbers
