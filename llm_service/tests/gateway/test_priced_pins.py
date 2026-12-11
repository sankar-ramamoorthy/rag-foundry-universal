"""The priced pin (spec 022 slice 5, S5-2 and S5-3; FR-034 to FR-039, FR-057;
criteria 4 to 10, 12 to 14, 17; owner clarifications C1, C4 and C5).

The pin carries the administrator's assumption, fixed at issue. Nothing here
contacts a provider except the call-path tests, which use the loopback mock.
"""

import base64
import calendar
import copy
import json
import logging
import pathlib
import re
from datetime import datetime
from typing import Any, Dict

import pytest

from src.gateway import connections, credentials, limits, pins, prices, settings
from src.gateway.errors import GatewayError
from tests.gateway.conftest import (
    ADMIN,
    CALLER,
    CONFIG,
    use_registry,
)
from tests.gateway.test_pins import QUOTES, worst_case_registry

NOW = 1_800_000_000
VALID = "2027-03-01T00:00:00Z"  # 1803859200
PIN = "/v1/gateway/pins"
SETTINGS = "/v1/gateway/admin/settings"


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def declare(model="wrapped", currency="USD", i="5.00", o="15.00", until=VALID, now=NOW):
    entry = {
        "model": model,
        "currency": currency,
        "input_per_million": i,
        "output_per_million": o,
        "valid_until": until,
    }
    body: Dict[str, Any] = {"prices": {"declare": [entry]}}
    if model in ("wrapped", "fast", "grok", "big", "cloudy"):
        body["approve"] = [{"kind": "alias", "name": model}]
    return settings.apply_update(body, now=now)


def issue(model="wrapped", run_seconds=300, now=NOW, **kwargs):
    return pins.issue(model, run_seconds=run_seconds, now=now, **kwargs)


def price_of(claims) -> prices.PinPrice:
    assert claims.price is not None
    return claims.price


def refused(call) -> GatewayError:
    with pytest.raises(GatewayError) as caught:
        call()
    return caught.value


def payload_of(token):
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def forge(token, edit):
    """A correctly signed pin whose payload has been edited: the signature is
    right, so only the claim's own invariants can refuse it."""
    payload = payload_of(token)
    edit(payload)
    body = pins._b64(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    )
    sig = pins._b64(pins._sign(body, pins._key()))
    return f"{pins.PREFIX}.{body}.{sig}"


# ------------------------------------------------ 4: no currency, no change


def test_a_pin_without_a_currency_has_no_price():
    declare()

    issued = issue("wrapped")

    assert issued.claims.price is None
    assert "pr" not in payload_of(issued.token)
    assert pins.verify(issued.token, now=NOW + 1).price is None


def test_a_null_currency_is_the_same_as_none():
    declare()

    assert issue("wrapped", price_currency=None).claims.price is None


# --------------------------------------------- 5: the priced pin, exact times


def test_a_priced_pin_carries_the_assumption_in_its_signed_claim():
    declare()

    issued = issue("wrapped", price_currency="USD")

    assert payload_of(issued.token)["pr"] == {
        "c": "USD",
        "i": "5.00",
        "o": "15.00",
        "u": 1803859200,
    }
    claims = pins.verify(issued.token, now=NOW + 1)
    assert claims.price == issued.claims.price
    assert (
        price_of(claims).currency,
        price_of(claims).input_per_million,
        price_of(claims).output_per_million,
        price_of(claims).valid_until,
    ) == ("USD", "5.00", "15.00", 1803859200)


@pytest.mark.parametrize(
    "now, text",
    [
        (1_790_000_000, "2026-12-31T00:00:00Z"),
        (NOW, "2027-03-01T00:00:00Z"),
        (1_800_000_000, "2028-02-29T12:34:56Z"),
        (1_800_000_000, "2028-12-31T23:59:59Z"),
        (1_800_000_000, "2029-01-01T00:00:00Z"),
    ],
)
def test_the_time_round_trips_from_declaration_to_claim_to_reply(client, now, text):
    now = prices.parse_time(text) - 30 * 86400
    declare(until=text, now=now)
    epoch = calendar.timegm(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").timetuple())

    issued = issue("wrapped", price_currency="USD", now=now)
    assert payload_of(issued.token)["pr"]["u"] == epoch
    assert price_of(issued.claims).valid_until == epoch

    assert settings.view(settings.load(), now=now)["prices"][0]["valid_until"] == text
    assert prices.format_time(price_of(issued.claims).valid_until) == text


def test_the_pin_reply_states_the_price_as_declared(client, monkeypatch):
    declare()
    monkeypatch.setattr(pins.time, "time", lambda: float(NOW))

    response = client.post(
        PIN,
        json={"model": "wrapped", "run_seconds": 300, "price_currency": "USD"},
        headers=CALLER,
    )

    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["price"] == {
        "currency": "USD",
        "input_per_million": "5.00",
        "output_per_million": "15.00",
        "valid_until": "2027-03-01T00:00:00Z",
    }
    assert reply["max_output_tokens"] == limits.BUILTIN["max_output_tokens"]


def test_an_unpriced_pin_reply_still_says_null_for_the_price(client):
    response = client.post(
        PIN, json={"model": "local", "run_seconds": 300}, headers=CALLER
    )

    assert response.json()["price"] is None


# ---------------------------------------------------- 6: the refusals, in order


@pytest.mark.parametrize(
    "value", ["usd", " USD", "XXX", "XAU", "", "US", "USDX", 5, ["USD"], {"c": 1}, True]
)
def test_a_value_that_is_not_a_recognized_code_is_invalid_request(value):
    declare()

    err = refused(lambda: issue("wrapped", price_currency=value))

    assert (err.code, err.field) == ("invalid_request", "price_currency")


def test_no_declaration_is_price_not_declared_never_zero():
    err = refused(lambda: issue("local", price_currency="USD"))

    assert (err.code, err.field) == ("price_not_declared", "price_currency")


def test_a_declaration_is_for_one_alias_and_one_route(monkeypatch):
    declare()
    config = copy.deepcopy(CONFIG)
    config["models"]["twin"] = dict(config["models"]["wrapped"])
    config["models"]["wrapped2"] = {**config["models"]["wrapped"], "model": "openai/x"}
    use_registry(monkeypatch, config)
    settings.apply_update(
        {
            "approve": [
                {"kind": "alias", "name": "twin"},
                {"kind": "alias", "name": "wrapped2"},
            ]
        },
        now=NOW,
    )

    for model in ("twin", "wrapped2"):
        err = refused(lambda: issue(model, price_currency="USD"))
        assert (err.code, err.field) == ("price_not_declared", "price_currency")
    assert issue("wrapped", price_currency="USD").claims.price is not None


def test_another_currency_is_a_mismatch_with_no_conversion():
    declare(currency="EUR")

    err = refused(lambda: issue("wrapped", price_currency="USD"))

    assert (err.code, err.field) == ("price_currency_mismatch", "price_currency")


def test_the_declaration_must_cover_the_whole_pin_to_the_second():
    expires = NOW + 300 + 60
    declare(until=prices.format_time(expires))
    assert (
        price_of(issue("wrapped", price_currency="USD").claims).valid_until == expires
    )

    declare(until=prices.format_time(expires - 1))
    err = refused(lambda: issue("wrapped", price_currency="USD"))

    assert (err.code, err.field) == ("price_expires_too_soon", "price_currency")


def test_a_longer_run_needs_a_longer_declaration():
    declare(
        until=prices.format_time(NOW + 361)
    )  # a 300 s run ends at +360, 315 s at +375

    assert issue("wrapped", run_seconds=300, price_currency="USD")
    err = refused(lambda: issue("wrapped", run_seconds=315, price_currency="USD"))
    assert err.code == "price_expires_too_soon"


def test_when_two_refusals_apply_the_earlier_step_is_reported():
    declare(currency="EUR", until=prices.format_time(NOW + 10))

    assert refused(lambda: issue("wrapped", price_currency="usd")).code == (
        "invalid_request"
    )
    # a mismatch and an expiry both apply: the mismatch comes first
    assert refused(lambda: issue("wrapped", price_currency="USD")).code == (
        "price_currency_mismatch"
    )
    # nothing declared at all and the currency fine: not declared
    assert refused(lambda: issue("local", price_currency="EUR")).code == (
        "price_not_declared"
    )


def test_a_refusal_sends_nothing_and_issues_no_pin(served, caplog):
    with caplog.at_level(logging.DEBUG):
        response = served.client.post(
            PIN,
            json={"model": "mock", "run_seconds": 300, "price_currency": "USD"},
            headers=CALLER,
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "price_not_declared"
    assert response.json()["error"]["field"] == "price_currency"
    assert served.provider.requests == []
    assert "pin issued" not in caplog.text


# --------------------------------------------------------- 7: fixed in the pin


def test_the_issued_pin_does_not_change_when_the_price_does(monkeypatch):
    declare()
    issued = issue("wrapped", price_currency="USD")

    declare(i="9.00", o="99.00", currency="EUR")
    claims = pins.verify(issued.token, now=NOW + 1)
    assert (price_of(claims).currency, price_of(claims).input_per_million) == (
        "USD",
        "5.00",
    )

    settings.apply_update({"prices": {"withdraw": [{"model": "wrapped"}]}}, now=NOW)
    assert pins.verify(issued.token, now=NOW + 1).price == issued.claims.price

    # a new pin sees the new state
    assert refused(lambda: issue("wrapped", price_currency="USD")).code == (
        "price_not_declared"
    )


def test_a_pin_outlives_the_expiry_of_its_declaration_only_by_its_own_margin():
    expires = NOW + 360
    declare(until=prices.format_time(expires))
    issued = issue("wrapped", price_currency="USD")

    # the declaration ends exactly when the pin does; the pin is still usable until then
    assert price_of(pins.verify(issued.token, now=expires - 1)).valid_until == expires
    assert refused(lambda: pins.verify(issued.token, now=expires)).code == "pin_expired"


# ----------------------------- 8: binding to the fingerprint, and restoration


def reconfigure(monkeypatch, edit):
    config = copy.deepcopy(CONFIG)
    edit(config["models"]["wrapped"])
    use_registry(monkeypatch, config)


ROUTING_CHANGES = {
    "address": lambda m: m.update(api_base="http://other.example.invalid/v1"),
    "header-value": lambda m: m["extra_headers"].update({"X-Tenant": "team-b"}),
    "added-header": lambda m: m["extra_headers"].update({"X-Extra": "1"}),
    "removed-header": lambda m: m["extra_headers"].pop("X-Tenant"),
}


@pytest.mark.parametrize("change", sorted(ROUTING_CHANGES))
def test_a_routing_change_makes_the_price_unused_and_restoring_it_uses_it_again(
    monkeypatch, change
):
    declare()
    assert issue("wrapped", price_currency="USD")
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)

    reconfigure(monkeypatch, ROUTING_CHANGES[change])
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)
    err = refused(lambda: issue("wrapped", price_currency="USD"))
    assert err.code == "price_not_declared"
    assert settings.view(settings.load(), now=NOW)["prices"][0]["status"] == (
        "connection_changed"
    )

    use_registry(monkeypatch, CONFIG)
    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)
    assert issue("wrapped", price_currency="USD").claims.price is not None


def test_an_alias_repointed_to_another_model_is_not_priced(monkeypatch):
    declare()

    reconfigure(monkeypatch, lambda m: m.update(model="openai/another-model"))

    assert refused(lambda: issue("wrapped", price_currency="USD")).code == (
        "price_not_declared"
    )


def test_rotating_a_credential_keeps_the_price(monkeypatch):
    declare()
    pin = issue("wrapped", price_currency="USD")

    def rotate(m):
        m["api_key"] = "a-new-synthetic-key-0123456789"
        m["extra_headers"]["X-Api-Token"] = "rotated-0123456789"

    reconfigure(monkeypatch, rotate)

    assert issue("wrapped", price_currency="USD").claims.price is not None
    assert pins.verify(pin.token, now=NOW + 1).price is not None


def test_a_replaced_fingerprint_key_makes_the_price_unused():
    declare("local", i="0", o="0")  # the built-in approval does not use the key
    (credentials.state_dir() / credentials.FINGERPRINT_FILE).write_text(
        credentials.new_token(), encoding="utf-8"
    )

    assert refused(lambda: issue("local", price_currency="USD")).code == (
        "price_not_declared"
    )


def test_pricing_is_not_authorization_restoring_it_revives_nothing():
    declare()
    old = issue("wrapped", price_currency="USD")

    settings.apply_update({"withdraw": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)
    assert refused(lambda: issue("wrapped", price_currency="USD")).code == (
        "connection_not_approved"
    )
    assert refused(lambda: pins.verify(old.token, now=NOW + 1)).code == (
        "connection_not_approved"
    )
    assert settings.view(settings.load(), now=NOW)["prices"][0]["status"] == (
        "not_approved"
    )

    settings.apply_update({"approve": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)

    # the declaration applies again, and the approval is a new one
    assert settings.view(settings.load(), now=NOW)["prices"][0]["status"] == "in_force"
    assert refused(lambda: pins.verify(old.token, now=NOW + 1)).code == (
        "connection_not_approved"
    )  # the old pin is not revived
    fresh = issue("wrapped", price_currency="USD")
    assert pins.verify(fresh.token, now=NOW + 1).price is not None
    assert fresh.claims.approval_id != old.claims.approval_id


def test_a_price_never_stands_in_for_an_approval():
    declare()
    settings.apply_update({"withdraw": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)

    assert refused(lambda: issue("wrapped")).code == "connection_not_approved"
    assert refused(lambda: issue("wrapped", price_currency="USD")).code == (
        "connection_not_approved"
    )


# ------------------------------------- 17: the signed claim's own invariants


def priced():
    declare()
    return issue("wrapped", price_currency="USD")


def test_a_correctly_signed_priced_pin_still_verifies_after_a_round_trip():
    issued = priced()

    assert pins.verify(forge(issued.token, lambda p: None), now=NOW + 1).price


BAD_CLAIMS = {
    "until-after-400-days": lambda p: p["pr"].update(u=p["iat"] + 400 * 86400 + 1),
    "until-year-10000": lambda p: (
        p.update(iat=253402300440, exp=253402300800),
        p["pr"].update(u=253402300800),
    ),
    "until-huge": lambda p: p["pr"].update(u=10**30),
    "extra-key": lambda p: p["pr"].update(x=1),
    "missing-key": lambda p: p["pr"].pop("o"),
    "not-an-object": lambda p: p.update(pr=["USD"]),
    "null": lambda p: p.update(pr=None),
    "currency-lower-case": lambda p: p["pr"].update(c="usd"),
    "currency-excluded": lambda p: p["pr"].update(c="XAU"),
    "currency-not-text": lambda p: p["pr"].update(c=5),
    "rate-exponent": lambda p: p["pr"].update(i="1e3"),
    "rate-number": lambda p: p["pr"].update(o=15),
    "rate-too-long": lambda p: p["pr"].update(i="1234567890"),
    "until-text": lambda p: p["pr"].update(u="1803859200"),
    "until-boolean": lambda p: p["pr"].update(u=True),
    "until-float": lambda p: p["pr"].update(u=1803859200.5),
    "until-one-second-before-the-pin-expires": lambda p: p["pr"].update(u=p["exp"] - 1),
    "until-at-the-issue-time": lambda p: p["pr"].update(u=p["iat"]),
    "an-openrouter-pin": lambda p: p.update(pv="openrouter"),
    "zero-on-a-hosted-provider": lambda p: p["pr"].update(i="0"),
}


@pytest.mark.parametrize("name", sorted(BAD_CLAIMS))
def test_a_signed_price_claim_that_breaks_an_invariant_is_pin_invalid(name):
    token = forge(priced().token, BAD_CLAIMS[name])

    err = refused(lambda: pins.verify(token, now=NOW + 1))

    assert err.code == "pin_invalid"


def test_a_claim_ending_exactly_when_the_pin_does_is_accepted():
    token = forge(priced().token, lambda p: p["pr"].update(u=p["exp"]))

    assert price_of(pins.verify(token, now=NOW + 1)).valid_until == NOW + 360


def test_a_zero_rate_is_accepted_in_a_claim_for_native_ollama_only():
    settings.apply_update(
        {
            "prices": {
                "declare": [
                    {
                        "model": "local",
                        "currency": "USD",
                        "input_per_million": "0",
                        "output_per_million": "0",
                        "valid_until": VALID,
                    }
                ]
            }
        },
        now=NOW,
    )
    token = issue("local", price_currency="USD").token
    assert price_of(pins.verify(token, now=NOW + 1)).input_per_million == "0"

    bad = forge(token, lambda p: p.update(pv="openai"))
    assert refused(lambda: pins.verify(bad, now=NOW + 1)).code == "pin_invalid"
    cloud = forge(token, lambda p: p.update(r="ollama/gpt-oss:120b-cloud"))
    assert refused(lambda: pins.verify(cloud, now=NOW + 1)).code == "pin_invalid"


# ----------------------------------------------------------------- 9: size


def test_the_worst_case_priced_pin_fits_in_4096_bytes(monkeypatch, capsys):
    settings.apply_update(
        {
            "ceilings": {
                "max_output_tokens": 1000000,
                "timeout_seconds": 3615,
                "context_window": 4194304,
                "max_request_bytes": 33554432,
                "run_seconds": 3615,
            }
        },
        now=NOW,
    )
    worst_case_registry(monkeypatch)
    settings.apply_update(
        {
            "prices": {
                "declare": [
                    {
                        "model": QUOTES,
                        "currency": "USD",
                        "input_per_million": "999999999.999999",
                        "output_per_million": "999999999.999999",
                        "valid_until": prices.format_time(NOW + 400 * 86400),
                    }
                ]
            }
        },
        now=NOW,
    )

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
        price_currency="USD",
        now=NOW,
    )

    size = len(issued.token.encode("ascii"))
    with capsys.disabled():
        print(f"\nWORST-CASE PRICED PIN: {size} bytes of {limits.MAX_PIN_BYTES}")
    assert size <= limits.MAX_PIN_BYTES
    assert price_of(pins.verify(issued.token, now=NOW + 1)).input_per_million == (
        "999999999.999999"
    )


# ------------------------------------------- 10, 12: no money in a call, no leaks


def test_a_priced_pin_sends_the_same_request_and_gets_the_same_reply_as_an_unpriced_one(
    served,
):
    served.client.put(
        SETTINGS,
        json={
            "prices": {
                "declare": [
                    {
                        "model": "mock",
                        "currency": "USD",
                        "input_per_million": "5.00",
                        "output_per_million": "15.00",
                        "valid_until": VALID,
                    }
                ]
            }
        },
        headers=ADMIN,
    )
    unpriced = served.call(token=served.pin("mock"))
    priced = served.call(token=served.pin("mock", price_currency="USD"))

    assert unpriced.status_code == priced.status_code == 200
    assert served.provider.requests[0]["json"] == served.provider.requests[1]["json"]
    one, two = unpriced.json(), priced.json()
    for reply in (one, two):
        text = json.dumps(reply).lower()
        assert "price" not in text and "cost" not in text and "per_million" not in text
    assert set(one) == set(two) and set(one["foundry"]) == set(two["foundry"])


FORBIDDEN = (
    "completion_cost",
    "cost_per_token",
    "model_cost",
    "get_model_info",
    "token_counter",
    "get_max_tokens",
    "register_model",
)


def test_no_gateway_module_uses_the_model_librarys_cost_or_price_table():
    root = pathlib.Path(pins.__file__).parent
    offenders = [
        f"{path.name}: {word}"
        for path in sorted(root.glob("*.py"))
        for word in FORBIDDEN
        if word in path.read_text(encoding="utf-8")
    ]

    assert offenders == []


def test_nothing_secret_or_routing_is_in_the_view_the_reply_or_the_log(client, caplog):
    declare()
    shown = json.dumps(settings.view(settings.load(), now=NOW))
    fingerprint = json.loads(settings.settings_path().read_text("utf-8"))["prices"][0][
        "fingerprint"
    ]
    with caplog.at_level(logging.DEBUG):
        reply = client.post(
            PIN,
            json={"model": "wrapped", "run_seconds": 300, "price_currency": "USD"},
            headers=CALLER,
        )
    assert reply.status_code in (200, 422)

    for text in (shown, reply.text, caplog.text):
        assert fingerprint not in text
        assert "compat.example" not in text
        assert "synthetic-endpoint-key" not in text
        assert "synthetic-header-secret" not in text
    pin_lines = [
        r.getMessage() for r in caplog.records if "pin issued" in r.getMessage()
    ]
    assert all(
        re.fullmatch(r"gateway pin issued pin_id=\S+ model=\S+", m) for m in pin_lines
    )


# ----------------------------------------------------- 13: zero is declared


def test_a_local_ollama_pin_is_priced_at_zero_only_when_zero_was_declared():
    assert refused(lambda: issue("local", price_currency="USD")).code == (
        "price_not_declared"
    )
    declare("local", i="0", o="0")

    price = price_of(issue("local", price_currency="USD").claims)

    assert (price.input_per_million, price.output_per_million) == ("0", "0")


# --------------------------------------------------------- 14: OpenRouter


def test_an_openrouter_pin_cannot_be_priced_and_an_unpriced_one_is_unchanged(
    monkeypatch,
):
    config = copy.deepcopy(CONFIG)
    config["models"]["router"] = "openrouter/anthropic/some-model"
    use_registry(monkeypatch, config)
    settings.apply_update({"approve": [{"kind": "alias", "name": "router"}]}, now=NOW)

    err = refused(lambda: issue("router", price_currency="USD"))
    assert (err.code, err.field) == ("price_not_declared", "price_currency")
    unpriced = issue("router")
    assert unpriced.claims.price is None
    assert pins.verify(unpriced.token, now=NOW + 1).provider == "openrouter"


def test_the_pin_step_refuses_an_openrouter_declaration_even_if_one_were_held(
    monkeypatch,
):
    # Defense in depth: such a declaration cannot be stored (the file fails closed
    # on load), so this reaches the pin step with a hand-built settings snapshot.
    config = copy.deepcopy(CONFIG)
    config["models"]["router"] = "openrouter/anthropic/some-model"
    use_registry(monkeypatch, config)
    registry = connections.get_registry()
    connection = connections.resolve("router", registry)
    fingerprint = connections.fingerprint_of(connection)
    held = {
        "kind": connection.identity_kind,
        "name": connection.name,
        "route": connection.route,
        "provider": "openrouter",
        "fingerprint": fingerprint,
        "currency": "USD",
        "input_per_million": "1",
        "output_per_million": "2",
        "declared_at": prices.format_time(NOW),
        "valid_until": prices.format_time(NOW + 86400),
    }

    err = refused(
        lambda: prices.price_for_pin(
            {"prices": [held]}, connection, fingerprint, "USD", NOW + 360
        )
    )

    assert err.code == "price_not_declared"
