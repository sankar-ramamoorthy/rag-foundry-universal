"""The error envelope for calls that may reach a provider (spec 022 FR-009,
FR-050, FR-051), and the connection snapshot's account selectors."""

import dataclasses

import pytest

from src.gateway import connections, credentials, pins
from src.gateway.errors import GatewayError
from tests.gateway.conftest import CONFIG, use_registry


def test_an_error_is_not_sent_by_default():
    body = GatewayError.of("invalid_request", "bad", field="messages").body()

    assert body["foundry"] == {"provider_attempt": "not_sent", "provider_status": None}
    assert "usage" not in body["foundry"]


@pytest.mark.parametrize("attempt", ["not_sent", "response_received", "possibly_sent"])
def test_an_error_states_the_attempt_and_the_provider_status(attempt):
    err = GatewayError.of(
        "provider_error", "no", provider_attempt=attempt, provider_status=429
    )

    assert err.body()["foundry"] == {
        "provider_attempt": attempt,
        "provider_status": 429,
    }
    assert err.status == 502


def test_an_error_carries_the_usage_the_provider_stated():
    usage = {"source": "unknown", "input_tokens": 5, "output_tokens": None}
    err = GatewayError.of(
        "provider_error",
        "no",
        provider_attempt="response_received",
        provider_status=500,
        usage=usage,
    )

    assert err.body()["foundry"]["usage"] == usage


def test_an_unknown_attempt_state_is_a_programming_error():
    with pytest.raises(ValueError):
        GatewayError.of("provider_error", "no", provider_attempt="maybe")


def test_a_limit_may_be_fractional():
    body = GatewayError.of("over_ceiling", "x", field="timeout_seconds", limit=2.5)

    assert body.body()["error"]["limit"] == 2.5


# ------------------------------------------------- the snapshot's selectors


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def test_a_connection_carries_the_selectors_it_was_resolved_with(monkeypatch):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-one")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-one")

    connection = connections.resolve("wrapped")

    assert connection.selectors == {
        "OPENAI_ORGANIZATION": "org-one",
        "OPENAI_PROJECT_ID": "proj-one",
    }


def test_other_routes_have_no_selectors(monkeypatch):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-one")

    assert connections.resolve("local").selectors == {}


def test_the_fingerprint_follows_the_snapshot_not_the_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-one")
    connection = connections.resolve("wrapped")
    before = connections.fingerprint_of(connection)

    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-two")

    assert connections.fingerprint_of(connection) == before
    assert connections.fingerprint_of(connections.resolve("wrapped")) != before


def test_a_different_snapshot_selector_changes_the_fingerprint(monkeypatch):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-one")
    connection = connections.resolve("wrapped")
    swapped = dataclasses.replace(connection, selectors={"OPENAI_ORGANIZATION": "x"})

    assert connections.fingerprint_of(swapped) != connections.fingerprint_of(connection)


def test_a_pin_follows_the_selectors_at_verification(monkeypatch):
    use_registry(monkeypatch, CONFIG)
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-one")
    from src.gateway import settings

    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]})
    token = pins.issue("wrapped", run_seconds=300).token
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-two")

    with pytest.raises(GatewayError) as caught:
        pins.verify_connection(token)

    assert caught.value.code == "pin_connection_changed"
