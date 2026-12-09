"""No credential, key or pin in a log or an error reply (FR-021, FR-022;
acceptance 11), and Ask is untouched (FR-024; acceptance 12)."""

import logging

import pytest

import src.core.llm_client as llm_client
from src.gateway import credentials
from tests.gateway.conftest import ADMIN, ADMIN_SECRET, CALLER, CALLER_TOKEN

PIN = "/v1/gateway/pins"
LIMITS = "/v1/gateway/limits"
SETTINGS = "/v1/gateway/admin/settings"
REVOKE = "/v1/gateway/admin/revoke"


def test_nothing_secret_reaches_a_log_or_an_error_reply(client, gw, caplog):
    credentials.ensure()
    signing = credentials.signing_key()
    assert signing is not None
    key_text = (gw.state / "signing.key").read_text().strip()
    replies = []
    with caplog.at_level(logging.DEBUG):
        good = client.post(
            PIN, json={"model": "local", "run_seconds": 100}, headers=CALLER
        )
        pin = good.json()["pin"]
        replies += [
            client.post(
                PIN, json={"model": "fast", "run_seconds": 100}, headers=CALLER
            ),
            client.post(PIN, json={"model": "local"}, headers=CALLER),
            client.post(
                PIN,
                json={"model": "x", "run_seconds": 1},
                headers={"Authorization": "Bearer wrong"},
            ),
            client.put(
                SETTINGS, json={"ceilings": {"run_seconds": 9999}}, headers=ADMIN
            ),
            client.put(SETTINGS, json={}, headers={"X-Admin-Secret": "wrong"}),
            client.get(LIMITS, headers=CALLER),
            client.post(REVOKE, headers=ADMIN),
        ]
        # a caller that puts a secret in the model name gets no echo of it
        for secret in (CALLER_TOKEN, ADMIN_SECRET, pin):
            replies.append(
                client.post(
                    PIN,
                    json={"model": f"provider/{secret}", "run_seconds": 100},
                    headers=CALLER,
                )
            )

    secrets = [CALLER_TOKEN, ADMIN_SECRET, signing.hex(), key_text, pin]
    for reply in replies:
        assert reply.status_code in (200, 401, 403, 422), reply.text
        for secret in secrets:
            assert secret not in reply.text
    assert good.status_code == 200
    for secret in secrets:
        assert secret not in caplog.text


def test_logs_carry_the_pin_identifier_and_the_model_only(client, caplog):
    with caplog.at_level(logging.DEBUG):
        body = client.post(
            PIN, json={"model": "local", "run_seconds": 100}, headers=CALLER
        ).json()

    gateway_lines = [r.getMessage() for r in caplog.records if "gateway" in r.name]
    assert any(
        body["pin_id"] in line and "ollama/qwen3:8b" in line for line in gateway_lines
    )
    assert not any(body["pin"] in line for line in gateway_lines)


# --- Ask ---------------------------------------------------------------------


class _Usage:
    prompt_tokens = 1
    completion_tokens = 1
    total_tokens = 2


class _Message:
    content = " answer "


class _Choice:
    message = _Message()


class _Response:
    choices = [_Choice()]
    usage = _Usage()


@pytest.fixture()
def provider_calls(monkeypatch):
    calls = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        return _Response()

    monkeypatch.setattr(llm_client.litellm, "acompletion", fake_acompletion)
    return calls


async def test_generate_sends_the_same_provider_request_after_gateway_use(
    client, provider_calls
):
    before = await llm_client.generate_completion(context="c", query="q", model="local")
    client.post(PIN, json={"model": "local", "run_seconds": 100}, headers=CALLER)
    client.put(SETTINGS, json={"ceilings": {"max_output_tokens": 100}}, headers=ADMIN)
    client.post(REVOKE, headers=ADMIN)
    after = await llm_client.generate_completion(context="c", query="q", model="local")

    assert len(provider_calls) == 2
    assert provider_calls[0] == provider_calls[1]
    assert before["response"] == after["response"]


def test_the_gateway_made_no_provider_call_at_all(client, provider_calls):
    client.post(PIN, json={"model": "local", "run_seconds": 100}, headers=CALLER)
    client.get(LIMITS, headers=CALLER)
    client.put(SETTINGS, json={}, headers=ADMIN)

    assert provider_calls == []


def test_the_existing_admin_routes_are_unchanged(client, gw):
    response = client.put("/v1/admin/policy/fast", json={"model": "x/y"})

    assert response.status_code in (401, 503)  # as before: no gateway secret opens it
    assert (
        client.put(
            "/v1/admin/policy/fast",
            json={"model": "groq/llama-3.1-8b-instant"},
            headers={"X-Admin-Secret": ADMIN_SECRET},
        ).status_code
        == 200
    )
