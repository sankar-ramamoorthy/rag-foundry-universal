"""Declared prices: the stored declaration, the administrative update and the view
(spec 022 slice 5, S5-1; FR-034 to FR-039, FR-056, FR-057; criteria 1 to 3, 8, 11,
13 to 15, 18 to 21; owner clarifications C1, C3 and C6).

No provider is ever contacted: a price is administrator data. Times are passed in,
so every boundary is exact.
"""

import calendar
import copy
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict

import pytest

from src.core import model_registry
from src.gateway import connections, credentials, prices, settings
from src.gateway.errors import GatewayError
from tests.gateway.conftest import ADMIN, CONFIG, ENDPOINT_KEY, use_registry

NOW = 1_800_000_000  # 2027-01-15T08:00:00Z
DAY = 86_400
VALID = "2027-03-01T00:00:00Z"  # 1803859200


def stamp(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def decl(
    model: Any = "wrapped",
    currency: Any = "USD",
    i: Any = "5.00",
    o: Any = "15.00",
    until: Any = VALID,
    **extra: Any,
):
    entry = {
        "model": model,
        "currency": currency,
        "input_per_million": i,
        "output_per_million": o,
        "valid_until": until,
    }
    entry.update(extra)
    return entry


def update(declare=None, withdraw=None, now: Any = NOW, **others: Any):
    body = dict(others)
    price = {}
    if declare is not None:
        price["declare"] = declare
    if withdraw is not None:
        price["withdraw"] = withdraw
    if price:
        body["prices"] = price
    return settings.apply_update(body, now=now)


def approve(*names, kind="alias") -> Dict[str, Any]:
    return {"approve": [{"kind": kind, "name": n} for n in names]}


def refused(call) -> GatewayError:
    with pytest.raises(GatewayError) as caught:
        call()
    return caught.value


def stored():
    return json.loads(settings.settings_path().read_text(encoding="utf-8"))


def held():
    return settings.load()["prices"]


def view(now=NOW):
    return settings.view(settings.load(), now=now)["prices"]


# ------------------------------------------------------- 1: declare and view


def test_a_declaration_is_stored_with_everything_decided_and_nothing_secret():
    update([decl()], **approve("wrapped"))

    (entry,) = held()
    assert entry["kind"] == "alias" and entry["name"] == "wrapped"
    assert entry["route"] == "openai/some-model" and entry["provider"] == "openai"
    assert (entry["currency"], entry["input_per_million"]) == ("USD", "5.00")
    assert entry["output_per_million"] == "15.00" and entry["valid_until"] == VALID
    assert entry["declared_at"] == stamp(NOW)  # the gateway's clock
    assert re.fullmatch(r"[0-9a-f]{64}", entry["fingerprint"])
    text = settings.settings_path().read_text(encoding="utf-8")
    assert ENDPOINT_KEY not in text and "compat.example" not in text


def test_the_view_shows_the_declaration_and_its_status_but_not_its_fingerprint():
    update([decl()], **approve("wrapped"))

    (shown,) = view()

    assert shown == {
        "kind": "alias",
        "name": "wrapped",
        "route": "openai/some-model",
        "provider": "openai",
        "currency": "USD",
        "input_per_million": "5.00",
        "output_per_million": "15.00",
        "declared_at": stamp(NOW),
        "valid_until": VALID,
        "status": "in_force",
    }
    assert "fingerprint" not in json.dumps(settings.view(settings.load(), now=NOW))


def test_a_declaration_survives_a_reload_and_an_unrelated_update():
    update([decl()], **approve("wrapped"))

    settings.apply_update({"ceilings": {"max_output_tokens": 4096}}, now=NOW)

    assert [e["name"] for e in held()] == ["wrapped"]


def test_the_declaration_time_is_the_gateways_never_the_callers():
    err = refused(lambda: update([decl(declared_at="2020-01-01T00:00:00Z")]))

    assert err.field == "prices.declare[0].declared_at"


# ------------------------------------------- 2: every invalid part, atomically

BAD_DECLARATIONS = {
    "currency-lower-case": (decl(currency="usd"), "currency"),
    "currency-padded": (decl(currency=" USD"), "currency"),
    "currency-not-text": (decl(currency=5), "currency"),
    "currency-unlisted": (decl(currency="QQQ"), "currency"),
    "currency-fund": (decl(currency="CHE"), "currency"),
    "currency-metal": (decl(currency="XAU"), "currency"),
    "currency-none-code": (decl(currency="XXX"), "currency"),
    "rate-number": (decl(i=5), "input_per_million"),
    "rate-float": (decl(o=15.5), "output_per_million"),
    "rate-bool": (decl(i=True), "input_per_million"),
    "rate-null": (decl(o=None), "output_per_million"),
    "rate-empty": (decl(i=""), "input_per_million"),
    "rate-signed": (decl(i="-1"), "input_per_million"),
    "rate-plus": (decl(i="+1"), "input_per_million"),
    "rate-exponent": (decl(i="1e3"), "input_per_million"),
    "rate-leading-zero": (decl(i="01"), "input_per_million"),
    "rate-seven-digits": (decl(o="1.1234567"), "output_per_million"),
    "rate-ten-integer-digits": (decl(i="1234567890"), "input_per_million"),
    "rate-trailing-dot": (decl(i="1."), "input_per_million"),
    "rate-bare-dot": (decl(i=".5"), "input_per_million"),
    "rate-space": (decl(i="5 "), "input_per_million"),
    "rate-newline": (decl(i="5\n"), "input_per_million"),
    "rate-comma": (decl(i="1,000"), "input_per_million"),
    "rate-arabic-indic-digit": (decl(i="٥"), "input_per_million"),
    "until-past": (decl(until=stamp(NOW - 1)), "valid_until"),
    "until-now": (decl(until=stamp(NOW)), "valid_until"),
    "until-400-days-and-a-second": (
        decl(until=stamp(NOW + 400 * DAY + 1)),
        "valid_until",
    ),
    "until-offset": (decl(until="2027-03-01T00:00:00+00:00"), "valid_until"),
    "until-fraction": (decl(until="2027-03-01T00:00:00.5Z"), "valid_until"),
    "until-date-only": (decl(until="2027-03-01"), "valid_until"),
    "until-impossible-date": (decl(until="2027-02-30T00:00:00Z"), "valid_until"),
    "until-second-sixty": (decl(until="2027-03-01T00:00:60Z"), "valid_until"),
    "until-not-text": (decl(until=1803859200), "valid_until"),
    "model-unknown": (decl(model="no-such-model"), "model"),
    "model-not-text": (decl(model=7), "model"),
    "model-unsupported-provider": (decl(model="foreign"), "model"),
    "model-not-approved": (decl(model="grok"), "model"),
    "model-openrouter": (decl(model="openrouter/anthropic/some-model"), "model"),
    "zero-input-on-a-hosted-provider": (decl(i="0"), "input_per_million"),
    "zero-output-on-a-hosted-provider": (decl(o="0.000000"), "output_per_million"),
    "extra-field": (decl(note="x"), "note"),
}


@pytest.mark.parametrize("name", sorted(BAD_DECLARATIONS))
def test_each_invalid_part_is_refused_by_field_and_changes_nothing_else(name):
    bad, field = BAD_DECLARATIONS[name]
    model = bad.get("model") if isinstance(bad.get("model"), str) else ""
    approvals = approve("wrapped")
    if model == "openrouter/anthropic/some-model":
        approvals = {
            "approve": [
                {"kind": "alias", "name": "wrapped"},
                {"kind": "provider", "name": "openrouter"},
            ]
        }

    err = refused(
        lambda: update(
            [decl(model="wrapped", until=VALID), bad],
            ceilings={"max_output_tokens": 4096},
            **approvals,
        )
    )

    assert err.code == "invalid_request", err.message
    assert err.field == f"prices.declare[1].{field}"
    assert not settings.settings_path().exists()  # nothing at all was written
    current = settings.load()
    assert current["prices"] == [] and current["approvals"] == []
    assert current["ceilings"]["max_output_tokens"] == 8192


def test_a_valid_declaration_is_not_kept_when_another_part_of_the_update_is_bad():
    err = refused(
        lambda: update(
            [decl()], ceilings={"max_output_tokens": 0}, **approve("wrapped")
        )
    )

    assert err.field == "ceilings.max_output_tokens"
    assert held() == [] and settings.load()["approvals"] == []


def test_prices_must_be_an_object_of_two_lists():
    for body, field in (
        ("x", "prices"),
        ({"set": []}, "prices.set"),
        ({"declare": "x"}, "prices.declare"),
        ({"withdraw": {"model": "local"}}, "prices.withdraw"),
        ({"declare": ["x"]}, "prices.declare[0]"),
    ):
        err = refused(lambda: settings.apply_update({"prices": body}, now=NOW))
        assert (err.code, err.field) == ("invalid_request", field)


def test_the_two_hundred_and_fifty_seventh_declaration_is_refused():
    approvals = {"approve": [{"kind": "endpoint", "name": "compat"}]}
    many = [decl(model=f"compat/m{n}") for n in range(256)]
    update(many, **approvals)
    assert len(held()) == 256

    err = refused(lambda: update([decl(model="compat/one-more")]))

    assert err.code == "invalid_request"
    assert len(held()) == 256
    update([decl(model="compat/m0", i="6.00")])  # replacing one is not a new one
    assert len(held()) == 256


# ------------------------- 3: a declaration needs the approval it is made under


def test_a_connection_can_be_approved_and_priced_in_one_update():
    update([decl()], **approve("wrapped"))

    assert [a["name"] for a in settings.load()["approvals"]] == ["wrapped"]
    assert [e["name"] for e in held()] == ["wrapped"]


def test_a_price_for_a_connection_the_same_update_unapproves_is_refused_whole():
    update([decl()], **approve("wrapped"))
    before = settings.settings_path().read_text(encoding="utf-8")

    err = refused(
        lambda: settings.apply_update(
            {
                "withdraw": [{"kind": "alias", "name": "wrapped"}],
                "prices": {"declare": [decl(i="9.00")]},
            },
            now=NOW,
        )
    )

    assert err.field == "prices.declare[0].model"
    assert settings.settings_path().read_text(encoding="utf-8") == before


def test_the_built_in_local_ollama_approval_covers_a_price_for_it():
    update([decl(model="local", i="0", o="0")])

    assert [e["name"] for e in held()] == ["local"]


def test_a_price_for_the_built_in_approval_the_same_update_withdraws_is_refused():
    err = refused(
        lambda: settings.apply_update(
            {
                "local_ollama": False,
                "prices": {"declare": [decl("local", i="0", o="0")]},
            },
            now=NOW,
        )
    )

    assert err.field == "prices.declare[0].model"
    assert settings.load()["local_ollama"]["enabled"] is True


# ------------------------------------------------- one registry reading (C3)


def test_the_whole_update_uses_one_registry_reading(monkeypatch):
    reads = []
    original = connections.get_registry

    def counting():
        reads.append(1)
        return original()

    monkeypatch.setattr(connections, "get_registry", counting)

    update(
        [decl("wrapped"), decl("compat/m1")],
        **{
            "approve": [
                {"kind": "alias", "name": "wrapped"},
                {"kind": "endpoint", "name": "compat"},
            ]
        },
    )
    assert len(reads) == 1

    del reads[:]
    settings.view(settings.load(), now=NOW)
    assert len(reads) == 1


def test_a_registry_that_changes_during_the_update_is_not_observed(client, monkeypatch):
    first = model_registry.ModelRegistry(copy.deepcopy(CONFIG))
    other = copy.deepcopy(CONFIG)
    del other["models"]["wrapped"]
    second = model_registry.ModelRegistry(other)
    served = [first, second, second, second]
    monkeypatch.setattr(connections, "get_registry", lambda: served.pop(0))
    monkeypatch.setattr(settings.time, "time", lambda: float(NOW))

    # approving and pricing "wrapped" would fail if any step read the second registry
    response = client.put(
        "/v1/gateway/admin/settings",
        headers=ADMIN,
        json={
            **approve("wrapped"),
            "prices": {"declare": [decl()]},
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["prices"][0]["status"] == "in_force"
    assert len(served) == 3

    assert [e["name"] for e in held()] == ["wrapped"]


def test_failed_admin_response_preserves_settings(client, monkeypatch):
    settings.apply_update({"ceilings": {"run_seconds": 240}})
    before = settings.settings_path().read_bytes()

    def unavailable(*args):
        raise GatewayError.of("gateway_unavailable", "price status unavailable")

    monkeypatch.setattr(prices, "view", unavailable)
    response = client.put(
        "/v1/gateway/admin/settings",
        headers=ADMIN,
        json={"ceilings": {"run_seconds": 120}},
    )
    assert response.status_code == 503
    assert settings.settings_path().read_bytes() == before


# ------------------------------------------ replacing, withdrawing, duplicates


def test_declaring_a_held_key_replaces_it():
    update([decl()], **approve("wrapped"))

    update([decl(i="6.00", o="18.00", currency="EUR")], now=NOW + 60)

    (entry,) = held()
    assert (entry["currency"], entry["input_per_million"]) == ("EUR", "6.00")
    assert entry["declared_at"] == stamp(NOW + 60)


def test_the_same_key_twice_in_one_update_is_refused_by_the_later_entry():
    err = refused(lambda: update([decl(), decl(i="6.00")], **approve("wrapped")))

    assert err.field == "prices.declare[1]"
    assert held() == []


def test_a_key_declared_and_withdrawn_in_one_update_is_refused():
    update([decl()], **approve("wrapped"))

    err = refused(lambda: update([decl(i="6.00")], withdraw=[{"model": "wrapped"}]))

    assert err.field == "prices.declare[0]"
    assert held()[0]["input_per_million"] == "5.00"


def test_withdrawing_by_model_removes_the_declaration():
    update([decl()], **approve("wrapped"))

    update(withdraw=[{"model": "wrapped"}])

    assert held() == []


def test_withdrawing_a_key_that_is_not_held_is_refused():
    err = refused(lambda: update(withdraw=[{"model": "local"}]))

    assert (err.code, err.field) == ("invalid_request", "prices.withdraw[0]")


IDENTITY = {"kind": "alias", "name": "wrapped", "route": "openai/some-model"}


@pytest.mark.parametrize(
    "withdraw",
    [
        [{"model": "wrapped"}, {"model": "wrapped"}],
        [{"model": "wrapped"}, dict(IDENTITY)],
        [dict(IDENTITY), {"model": "wrapped"}],
        [dict(IDENTITY), dict(IDENTITY)],
    ],
    ids=["model-model", "model-identity", "identity-model", "identity-identity"],
)
def test_duplicate_withdrawals_are_refused_naming_the_later_one(withdraw):
    update([decl()], **approve("wrapped"))

    err = refused(lambda: update(withdraw=withdraw))

    assert (err.code, err.field) == ("invalid_request", "prices.withdraw[1]")
    assert "already withdrawn" in err.message  # a repeat, not an absent key
    assert len(held()) == 1  # not merged, and nothing withdrawn


@pytest.mark.parametrize(
    "item",
    [
        {},
        {"model": "wrapped", "kind": "alias"},
        {"kind": "alias", "name": "wrapped"},
        {"kind": "bogus", "name": "wrapped", "route": "openai/some-model"},
        {"kind": "alias", "name": "wrapped", "route": 5},
        {"model": 5},
        "wrapped",
    ],
)
def test_a_withdrawal_must_name_a_model_or_a_whole_identity(item):
    update([decl()], **approve("wrapped"))

    err = refused(lambda: update(withdraw=[item]))

    assert err.code == "invalid_request"
    assert (err.field or "").startswith("prices.withdraw[0]")


def test_a_declaration_is_withdrawn_by_stored_identity_when_it_is_expired():
    update([decl()], **approve("wrapped"))

    update(withdraw=[dict(IDENTITY)], now=NOW + 400 * DAY)

    assert held() == []


def test_a_declaration_is_withdrawn_by_stored_identity_when_it_is_not_approved():
    update([decl()], **approve("wrapped"))
    settings.apply_update({"withdraw": [{"kind": "alias", "name": "wrapped"}]}, now=NOW)
    assert view()[0]["status"] == "not_approved"

    update(withdraw=[dict(IDENTITY)])

    assert held() == []


def test_a_declaration_is_withdrawn_by_stored_identity_when_its_alias_was_removed(
    monkeypatch,
):
    update([decl()], **approve("wrapped"))
    gone = copy.deepcopy(CONFIG)
    del gone["models"]["wrapped"]
    use_registry(monkeypatch, gone)
    assert view()[0]["status"] == "unresolvable"
    assert refused(lambda: update(withdraw=[{"model": "wrapped"}])).code == (
        "invalid_request"
    )

    update(withdraw=[dict(IDENTITY)])

    assert held() == []


# ----------------------------------------------- status and its precedence (C3)


def altered(monkeypatch, *, remove=False, header=None):
    config = copy.deepcopy(CONFIG)
    if remove:
        del config["models"]["wrapped"]
    if header and not remove:
        config["models"]["wrapped"]["extra_headers"]["X-Tenant"] = header
    use_registry(monkeypatch, config)


def status_of(now=NOW):
    return view(now)[0]["status"]


def test_the_status_is_in_force_until_something_changes(monkeypatch):
    update([decl()], **approve("wrapped"))

    assert status_of() == "in_force"
    assert status_of(1803859199) == "in_force"  # the last second
    assert status_of(1803859200) == "expired"  # the moment it ends


@pytest.mark.parametrize(
    "remove, header, unapprove, late, expected",
    [
        (True, True, True, True, "unresolvable"),
        (True, False, False, False, "unresolvable"),
        (False, True, True, True, "not_approved"),
        (False, False, True, False, "not_approved"),
        (False, True, False, True, "connection_changed"),
        (False, True, False, False, "connection_changed"),
        (False, False, False, True, "expired"),
        (False, False, False, False, "in_force"),
    ],
)
def test_the_status_is_the_first_row_of_the_precedence_that_applies(
    monkeypatch, remove, header, unapprove, late, expected
):
    update([decl()], **approve("wrapped"))
    if unapprove:
        settings.apply_update(
            {"withdraw": [{"kind": "alias", "name": "wrapped"}]}, now=NOW
        )
    altered(monkeypatch, remove=remove, header="team-b" if header else None)

    assert status_of(1803859200 if late else NOW) == expected


def test_an_alias_repointed_to_another_model_is_connection_changed(monkeypatch):
    update([decl()], **approve("wrapped"))
    config = copy.deepcopy(CONFIG)
    config["models"]["wrapped"]["model"] = "openai/another-model"
    use_registry(monkeypatch, config)

    assert status_of() == "connection_changed"


def test_rotating_credentials_leaves_the_declaration_in_force(monkeypatch):
    update([decl()], **approve("wrapped"))
    config = copy.deepcopy(CONFIG)
    config["models"]["wrapped"]["api_key"] = "a-new-synthetic-key-0123456789"
    config["models"]["wrapped"]["extra_headers"]["X-Api-Token"] = "rotated-0123456789"
    use_registry(monkeypatch, config)

    assert status_of() == "in_force"


def test_a_replaced_fingerprint_key_makes_a_declaration_connection_changed():
    # the built-in local approval does not depend on the key, so only the routing
    # fingerprint moves (explicit approvals are keyed by it too, and would read
    # as not approved first)
    update([decl("local", i="0", o="0")])
    (credentials.state_dir() / credentials.FINGERPRINT_FILE).write_text(
        credentials.new_token(), encoding="utf-8"
    )

    assert status_of() == "connection_changed"


# -------------------------------- the stored file, validated like the input (C6)


def good_entry():
    update([decl()], **approve("wrapped"))
    return stored()["prices"][0]


def rewrite(entries, **top):
    data = stored()
    data["prices"] = entries
    data.update(top)
    settings.settings_path().write_text(json.dumps(data), encoding="utf-8")


def damaged(**changes):
    entry = good_entry()
    entry.update(changes)
    return entry


STORED_DEFECTS = {
    "missing-field": lambda e: e.pop("currency") and e,
    "extra-field": lambda e: {**e, "note": "x"},
    "bad-kind": lambda e: {**e, "kind": "ollama"},
    "empty-name": lambda e: {**e, "name": ""},
    "non-ascii-route": lambda e: {**e, "route": "openai/modél"},
    "long-route": lambda e: {**e, "route": "openai/" + "m" * 250},
    "unknown-provider": lambda e: {**e, "provider": "bedrock"},
    "openrouter-provider": lambda e: {**e, "provider": "openrouter"},
    "short-fingerprint": lambda e: {**e, "fingerprint": "ab"},
    "upper-case-fingerprint": lambda e: {**e, "fingerprint": "A" * 64},
    "bad-currency": lambda e: {**e, "currency": "usd"},
    "fund-currency": lambda e: {**e, "currency": "BOV"},
    "bad-rate": lambda e: {**e, "input_per_million": "1e3"},
    "rate-not-text": lambda e: {**e, "output_per_million": 15},
    "zero-on-a-hosted-provider": lambda e: {**e, "input_per_million": "0"},
    "bad-declared-at": lambda e: {**e, "declared_at": "2027-01-15"},
    "bad-valid-until": lambda e: {**e, "valid_until": "soon"},
    "declared-at-not-before-valid-until": lambda e: {
        **e,
        "declared_at": e["valid_until"],
    },
    "lifetime-over-400-days": lambda e: {
        **e,
        "declared_at": "2025-01-01T00:00:00Z",
        "valid_until": "2027-03-01T00:00:00Z",
    },
}


@pytest.mark.parametrize("defect", sorted(STORED_DEFECTS))
def test_a_stored_declaration_that_breaks_a_rule_fails_closed(defect):
    entry = STORED_DEFECTS[defect](good_entry())

    rewrite([entry])

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()
    err = refused(lambda: update(**approve("grok")))
    assert err.code == "gateway_unavailable"  # nothing falls back to "no prices"


def test_a_zero_rate_on_an_ollama_cloud_route_in_the_file_fails_closed():
    good_entry()
    entry = dict(stored()["prices"][0])
    entry.update(
        provider="ollama", route="ollama/gpt-oss:120b-cloud", input_per_million="0"
    )

    rewrite([entry])

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


def test_a_zero_rate_on_an_ollama_route_in_the_file_is_accepted():
    entry = good_entry()
    entry.update(provider="ollama", route="ollama/qwen3:8b", input_per_million="0")

    rewrite([entry])

    assert held()[0]["input_per_million"] == "0"


def test_duplicate_keys_and_too_many_entries_in_the_file_fail_closed():
    entry = good_entry()

    rewrite([entry, dict(entry)])
    with pytest.raises(settings.SettingsUnreadable):
        settings.load()

    rewrite([{**entry, "route": f"openai/m{n}"} for n in range(257)])
    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


@pytest.mark.parametrize("value", [None, {}, "x", 5])
def test_a_prices_member_that_is_not_a_list_fails_closed(value):
    good_entry()
    data = stored()
    data["prices"] = value
    settings.settings_path().write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


def test_a_file_without_prices_loads_as_none():
    update(**approve("wrapped"))
    data = stored()
    data.pop("prices", None)
    settings.settings_path().write_text(json.dumps(data), encoding="utf-8")

    assert settings.load()["prices"] == []


def test_an_expired_declaration_is_valid_and_visible_not_malformed():
    update([decl()], **approve("wrapped"))

    assert settings.load()["prices"]  # loads long after valid_until
    assert (
        settings.view(settings.load(), now=NOW + 2000 * DAY)["prices"][0]["status"]
        == "expired"
    )


# --------------------------------------------------- 11, 13, 14, 15: the numbers


@pytest.mark.parametrize(
    "rate",
    ["0.000001", "5.00", "999999999.999999", "1", "10", "0.5", "123456789.1"],
)
def test_rates_come_back_exactly_as_declared(rate):
    update([decl(i=rate, o=rate)], **approve("wrapped"))

    assert held()[0]["input_per_million"] == rate
    assert view()[0]["output_per_million"] == rate


def test_the_validity_boundaries_are_exact():
    update([decl(until=stamp(NOW + 1))], **approve("wrapped"))  # one second ahead
    update([decl(until=stamp(NOW + 400 * DAY))])  # exactly 400 days
    assert held()[0]["valid_until"] == stamp(NOW + 400 * DAY)
    assert refused(lambda: update([decl(until=stamp(NOW + 400 * DAY + 1))])).field == (
        "prices.declare[0].valid_until"
    )


# ------------------------------------------ 13: zero by the resolved provider (C1)

ZERO_CASES = {
    "alias": ("local", {}, "alias"),
    "endpoint": ("lab/some-model", approve("lab", kind="endpoint"), "endpoint"),
    "provider": ("ollama/qwen3:8b", {}, "provider"),
    "remote-alias": ("big", approve("big"), "alias"),
}


@pytest.mark.parametrize("name", sorted(ZERO_CASES))
def test_zero_is_accepted_for_native_ollama_of_each_identity_kind(name):
    model, approvals, kind = ZERO_CASES[name]

    update([decl(model, i="0", o="0")], **approvals)

    (entry,) = held()
    assert (entry["input_per_million"], entry["output_per_million"]) == ("0", "0")
    assert entry["kind"] == kind and entry["provider"] == "ollama"


def test_one_zero_rate_alone_is_accepted():
    update([decl("local", i="0", o="2.50")])
    update([decl("local", i="1.00", o="0.00")])

    assert held()[0]["output_per_million"] == "0.00"


def test_an_ollama_cloud_route_may_not_be_priced_at_zero_but_may_at_a_rate():
    approvals = approve("cloudy")

    err = refused(lambda: update([decl("cloudy", i="0", o="1")], **approvals))
    assert err.field == "prices.declare[0].input_per_million"
    update([decl("cloudy", i="1", o="1")], **approvals)

    assert held()[0]["route"] == "ollama/gpt-oss:120b-cloud"


@pytest.mark.parametrize("model", ["wrapped", "fast", "grok"])
def test_zero_is_refused_for_every_hosted_provider(model):
    err = refused(lambda: update([decl(model, i="0", o="0")], **approve(model)))

    assert err.code == "invalid_request"
    assert err.field == "prices.declare[0].input_per_million"


def test_a_missing_price_is_not_a_zero_price():
    update(**approve("wrapped"))

    assert held() == []  # approving prices nothing


# ---------------------------------------------- 14: OpenRouter has no price in V1


def test_an_openrouter_route_cannot_be_priced():
    approvals = {"approve": [{"kind": "provider", "name": "openrouter"}]}

    err = refused(
        lambda: update([decl("openrouter/anthropic/some-model")], **approvals)
    )

    assert (err.code, err.field) == ("invalid_request", "prices.declare[0].model")
    assert "not supported for this provider" in err.message


# --------------------------------------------------- 21: the currency allowlist


def test_the_currency_list_is_the_recorded_iso_4217_list_one():
    assert prices.SOURCE == "ISO 4217 List One, SIX Financial Information"
    assert prices.EFFECTIVE == "2026-09-17"
    assert len(prices.CURRENCIES) == 155
    assert len(prices.EXCLUDED) == 23
    assert not prices.CURRENCIES & prices.EXCLUDED


@pytest.mark.parametrize(
    "code",
    "BOV CHE CHW CLF COU MXV USN UYI UYW XAG XAU XPD XPT XTS XXX XAD XBA XBB XBC "
    "XBD XDR XSU XUA".split(),
)
def test_each_excluded_code_is_refused(code):
    err = refused(lambda: update([decl(currency=code)], **approve("wrapped")))

    assert err.field == "prices.declare[0].currency"


@pytest.mark.parametrize("code", "USD EUR GBP JPY CHF XAF XCD XCG XOF XPF".split())
def test_listed_currencies_are_accepted(code):
    update([decl(currency=code)], **approve("wrapped"))

    assert held()[0]["currency"] == code


# ------------------------------------------------------------- exact times (C5)


@pytest.mark.parametrize(
    "text",
    [
        "2027-03-01T00:00:00Z",
        "2026-12-31T00:00:00Z",
        "2028-02-29T12:34:56Z",
        "2028-12-31T23:59:59Z",
        "2029-01-01T00:00:00Z",
    ],
)
def test_a_time_round_trips_exactly_through_epoch_seconds(text):
    expected = calendar.timegm(
        datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").timetuple()
    )

    assert prices.parse_time(text) == expected
    assert prices.format_time(expected) == text


def test_the_documented_epochs_are_the_documented_dates():
    assert prices.parse_time("2027-03-01T00:00:00Z") == 1803859200
    assert prices.parse_time("2026-12-31T00:00:00Z") == 1798675200
