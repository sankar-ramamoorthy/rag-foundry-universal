"""Signed pins: issue and verify (FR-003, FR-004, FR-006, FR-007, FR-029,
FR-035, FR-049, FR-054; acceptance 3, 4, 9, 15, 16)."""

import base64
import copy
import hashlib
import hmac
import json

import pytest

from src.gateway import credentials, limits, pins, settings
from src.gateway.errors import GatewayError
from tests.gateway.conftest import (
    CONFIG,
    ENDPOINT_KEY,
    HEADER_SECRET,
    use_registry,
)

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def issue(model="local", run_seconds=300, **kwargs):
    return pins.issue(model, run_seconds=run_seconds, now=NOW, **kwargs)


def refused(call):
    with pytest.raises(GatewayError) as caught:
        call()
    return caught.value


def payload_of(token):
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_a_pin_verifies_and_carries_what_was_decided():
    issued = issue("local", 300, settings={"temperature": 0.2, "seed": 7})

    claims = pins.verify(issued.token, now=NOW + 1)

    assert claims.pin_id == issued.claims.pin_id
    assert claims.name == "local" and claims.identity_kind == "alias"
    assert claims.route == "ollama/qwen3:8b"
    assert claims.kind == "ollama"
    assert claims.settings == {"temperature": 0.2, "seed": 7}
    assert claims.max_output_tokens == limits.BUILTIN["max_output_tokens"]
    assert claims.timeout_seconds == limits.BUILTIN["timeout_seconds"]
    assert claims.max_request_bytes == limits.BUILTIN["max_request_bytes"]
    assert claims.run_seconds == 300


def test_the_pin_expires_sixty_seconds_after_the_run_ends():
    issued = issue(run_seconds=300)

    assert issued.claims.expires_at == NOW + 300 + 60
    pins.verify(issued.token, now=NOW + 359)
    assert refused(lambda: pins.verify(issued.token, now=NOW + 360)).code == (
        "pin_expired"
    )


def test_a_pin_holds_no_credential_and_no_readable_address(monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-synthetic-marker")
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]})

    issued = issue("wrapped", 100)
    everything = issued.token + json.dumps(payload_of(issued.token))

    for marker in (
        ENDPOINT_KEY,
        HEADER_SECRET,
        "compat.example",
        "http",
        "org-synthetic-marker",
        "team-a",
    ):
        assert marker not in everything


@pytest.mark.parametrize(
    "mutate",
    [
        lambda t: "",
        lambda t: "x",
        lambda t: "not.a.pin",
        lambda t: "fp1." + t.split(".")[1],  # no signature
        lambda t: t + "A",  # signature changed
        lambda t: t.replace("fp1.", "fp2.", 1),
        lambda t: t.split(".")[0] + "." + t.split(".")[1][::-1] + "." + t.split(".")[2],
        lambda t: t[:-4],  # truncated
        lambda t: t + "." + t.split(".")[2],  # extra part
        lambda t: t.replace(".", ".é", 1),  # not ASCII
        lambda t: "fp1." + "A" * 5000 + ".AAAA",  # oversized
    ],
)
def test_malformed_and_tampered_pins_are_refused(mutate):
    token = issue().token

    err = refused(lambda: pins.verify(mutate(token), now=NOW + 1))

    assert err.code == "pin_invalid" and err.status == 409


@pytest.mark.parametrize("value", [None, 5, b"fp1.a.b", ["fp1"]])
def test_a_pin_that_is_not_text_is_refused(value):
    err = refused(lambda: pins.verify(value, now=NOW))

    assert err.code == "pin_invalid"


def test_a_validly_signed_payload_that_is_not_a_pin_is_refused():
    key = credentials.signing_key()
    assert key is not None
    body = base64.urlsafe_b64encode(b'{"v": 1}').rstrip(b"=").decode()
    sig = hmac.new(key, f"fp1.{body}".encode(), hashlib.sha256).digest()
    token = f"fp1.{body}." + base64.urlsafe_b64encode(sig).rstrip(b"=").decode()

    assert refused(lambda: pins.verify(token, now=NOW)).code == "pin_invalid"


def test_revoking_every_pin_replaces_the_signing_key():
    issued = issue()
    pins.verify(issued.token, now=NOW + 1)

    credentials.replace_signing_key()

    assert refused(lambda: pins.verify(issued.token, now=NOW + 1)).code == (
        "pin_invalid"
    )
    pins.verify(issue().token, now=NOW + 1)  # a new pin works


def test_a_pin_survives_credential_rotation(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]})
    issued = issue("wrapped", 100)
    config = copy.deepcopy(CONFIG)
    config["models"]["wrapped"]["api_key"] = "rotated-synthetic-key-123456"
    config["models"]["wrapped"]["extra_headers"]["X-Api-Token"] = "rotated-header-1234"
    use_registry(monkeypatch, config)

    pins.verify(issued.token, now=NOW + 1)


def test_a_changed_address_stops_the_pin_before_anything_is_sent(monkeypatch):
    issued = issue()
    config = copy.deepcopy(CONFIG)
    config["models"]["local"]["api_base"] = "http://127.0.0.1:11434"
    use_registry(monkeypatch, config)

    err = refused(lambda: pins.verify(issued.token, now=NOW + 1))

    assert err.code == "pin_connection_changed" and err.status == 409


def test_a_changed_header_stops_the_pin(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]})
    issued = issue("wrapped", 100)
    config = copy.deepcopy(CONFIG)
    config["models"]["wrapped"]["extra_headers"]["X-Tenant"] = "team-b"
    use_registry(monkeypatch, config)

    assert refused(lambda: pins.verify(issued.token, now=NOW + 1)).code == (
        "pin_connection_changed"
    )


def test_repointing_an_alias_at_a_new_model_leaves_the_pin_on_the_old_one(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    issued = issue("fast", 100)
    config = copy.deepcopy(CONFIG)
    config["models"]["fast"] = "anthropic/claude-sonnet-5"
    use_registry(monkeypatch, config)

    claims = pins.verify(issued.token, now=NOW + 1)

    assert claims.route == "anthropic/claude-haiku-4-5"


def test_repointing_an_alias_at_a_new_provider_stops_the_pin(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    issued = issue("fast", 100)
    config = copy.deepcopy(CONFIG)
    config["models"]["fast"] = "groq/llama-3.1-8b-instant"
    use_registry(monkeypatch, config)

    assert refused(lambda: pins.verify(issued.token, now=NOW + 1)).code == (
        "pin_connection_changed"
    )


def test_withdrawing_the_approval_stops_the_pin():
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    issued = issue("fast", 100)
    settings.apply_update({"withdraw": [{"kind": "alias", "name": "fast"}]})

    err = refused(lambda: pins.verify(issued.token, now=NOW + 1))

    assert err.code == "connection_not_approved" and err.status == 403


def test_approving_again_does_not_revive_the_old_pin():
    body = {"approve": [{"kind": "alias", "name": "fast"}]}
    settings.apply_update(body)
    old = issue("fast", 100)
    settings.apply_update({"withdraw": [{"kind": "alias", "name": "fast"}]})
    settings.apply_update(body)

    assert refused(lambda: pins.verify(old.token, now=NOW + 1)).code == (
        "connection_not_approved"
    )
    pins.verify(issue("fast", 100).token, now=NOW + 1)  # a new one is fine


def test_renewing_the_local_approval_does_not_revive_the_old_pin():
    old = issue("local", 100)
    settings.apply_update({"local_ollama": False})
    assert refused(lambda: pins.verify(old.token, now=NOW + 1)).code == (
        "connection_not_approved"
    )
    settings.apply_update({"local_ollama": True})

    assert refused(lambda: pins.verify(old.token, now=NOW + 1)).code == (
        "connection_not_approved"
    )
    pins.verify(issue("local", 100).token, now=NOW + 1)


def test_a_connection_that_is_not_approved_gets_no_pin():
    for model in ("fast", "big", "cloudy", "groq/llama-3.1-8b-instant"):
        err = refused(lambda m=model: issue(m, 100))
        assert err.code == "connection_not_approved" and err.status == 403


def test_a_later_ceiling_change_does_not_alter_an_issued_pin():
    issued = issue()
    settings.apply_update({"ceilings": {"max_output_tokens": 100}})

    claims = pins.verify(issued.token, now=NOW + 1)

    assert claims.max_output_tokens == 8192
    assert issue().claims.max_output_tokens == 100  # a new pin gets the new one


def test_requested_maximums_lower_the_pin_and_cannot_raise_it():
    claims = issue(max_output_tokens=1000, timeout_seconds=30).claims

    assert (claims.max_output_tokens, claims.timeout_seconds) == (1000, 30)
    over = refused(lambda: issue(max_output_tokens=8193))
    assert (over.code, over.field, over.limit) == (
        "over_ceiling",
        "max_output_tokens",
        8192,
    )
    over = refused(lambda: issue(timeout_seconds=301))
    assert (over.code, over.field, over.limit) == (
        "over_ceiling",
        "timeout_seconds",
        300,
    )


def test_the_run_ceiling_starts_at_315_and_is_never_shortened():
    assert issue(run_seconds=315).claims.run_seconds == 315
    over = refused(lambda: issue(run_seconds=316))
    assert (over.code, over.field, over.limit) == ("over_ceiling", "run_seconds", 315)


def test_the_eventual_bound_works_in_isolated_settings_only():
    settings.apply_update({"ceilings": {"run_seconds": 3615}})

    top = issue(run_seconds=3615)
    assert top.claims.expires_at == NOW + 3615 + 60
    assert top.claims.expires_at - NOW == 3675
    over = refused(lambda: issue(run_seconds=3616))
    assert (over.code, over.limit) == ("over_ceiling", 3615)


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "300", None])
def test_run_seconds_must_be_a_positive_whole_number(value):
    err = refused(lambda: issue(run_seconds=value))

    assert (err.code, err.field) == ("invalid_request", "run_seconds")


@pytest.mark.parametrize(
    "bad,field",
    [
        ({"temperature": 3}, "settings.temperature"),
        ({"temperature": -0.1}, "settings.temperature"),
        ({"temperature": True}, "settings.temperature"),
        ({"top_p": 0}, "settings.top_p"),
        ({"top_p": 1.5}, "settings.top_p"),
        ({"seed": 1.5}, "settings.seed"),
        ({"seed": True}, "settings.seed"),
        ({"reasoning": 5}, "settings.reasoning"),
        ({"context_window": 0}, "settings.context_window"),
        ({"stop": ["x"]}, "settings.stop"),
    ],
)
def test_invalid_settings_are_refused_naming_the_field(bad, field):
    err = refused(lambda: issue("local", 100, settings=bad))

    assert (err.code, err.field) == ("invalid_request", field)


@pytest.mark.parametrize("value", ["on", "low", "medium", "high"])
def test_only_default_and_off_reasoning_are_accepted(value):
    err = refused(lambda: issue("local", 100, settings={"reasoning": value}))

    assert (err.code, err.field) == ("unsupported_setting", "settings.reasoning")


def test_off_reasoning_is_for_ollama_only():
    assert issue("local", 100, settings={"reasoning": "off"}).claims.settings == {
        "reasoning": "off"
    }
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    err = refused(lambda: issue("fast", 100, settings={"reasoning": "off"}))
    assert (err.code, err.field) == ("unsupported_setting", "settings.reasoning")
    assert issue("fast", 100, settings={"reasoning": "default"}).claims.settings == {
        "reasoning": "default"
    }


def test_a_context_window_is_for_ollama_only_and_within_its_ceiling():
    assert issue("local", 100, settings={"context_window": 8192}).claims.settings == {
        "context_window": 8192
    }
    over = refused(lambda: issue("local", 100, settings={"context_window": 40000}))
    assert (over.code, over.field, over.limit) == (
        "over_ceiling",
        "settings.context_window",
        32768,
    )
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    err = refused(lambda: issue("fast", 100, settings={"context_window": 8192}))
    assert (err.code, err.field) == ("unsupported_setting", "settings.context_window")


def test_a_currency_with_no_declaration_is_price_not_declared():
    # Slice 5 replaced the earlier refusal (unsupported_setting: "money enforcement
    # is not available yet"). The priced paths are in test_priced_pins.py.
    err = refused(lambda: issue("local", 100, price_currency="USD"))

    assert (err.code, err.field) == ("price_not_declared", "price_currency")


# --- size --------------------------------------------------------------------

QUOTES = '"' * 128  # JSON must escape every one of these
SLASHES = "\\" * 249  # and these: 7 + 249 = 256


def worst_case_registry(monkeypatch, name=QUOTES, model="ollama/" + SLASHES):
    config = copy.deepcopy(CONFIG)
    config["models"][name] = {"model": model, "api_base": "http://localhost:11434"}
    use_registry(monkeypatch, config)


def test_the_worst_case_pin_fits_in_4096_bytes(monkeypatch):
    settings.apply_update(
        {
            "ceilings": {
                "max_output_tokens": 1000000,
                "timeout_seconds": 3615,
                "context_window": 4194304,
                "max_request_bytes": 33554432,
                "run_seconds": 3615,
            }
        }
    )
    worst_case_registry(monkeypatch)

    issued = pins.issue(
        QUOTES,
        run_seconds=3615,
        settings={
            "temperature": 1.7976931348623157,
            "top_p": 0.9999999999999999,
            "seed": 9223372036854775807,
            "reasoning": "default",
            "context_window": 4194304,
        },
        max_output_tokens=1000000,
        timeout_seconds=3614.123456789,
        now=NOW,
    )

    assert len(issued.token.encode("ascii")) <= limits.MAX_PIN_BYTES
    assert pins.verify(issued.token, now=NOW + 1).name == QUOTES


def test_names_that_could_not_fit_are_refused_not_truncated(monkeypatch):
    worst_case_registry(monkeypatch, name='"' * 129)
    assert refused(lambda: issue('"' * 129, 100)).field == "model"

    worst_case_registry(monkeypatch, name="long", model="ollama/" + "m" * 250)
    err = refused(lambda: issue("long", 100))
    assert (err.code, err.field) == ("invalid_request", "model")


def test_a_name_that_is_not_plain_ascii_is_refused(monkeypatch):
    worst_case_registry(monkeypatch, name="café", model="ollama/m")

    assert refused(lambda: issue("café", 100)).code == "invalid_request"


def test_verification_makes_no_network_request(network):
    issued = issue()
    pins.verify(issued.token, now=NOW + 1)

    assert network.attempts == []
