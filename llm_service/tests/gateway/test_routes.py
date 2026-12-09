"""The control-plane routes (FR-001, FR-002, FR-019, FR-020, FR-035, FR-052,
FR-053, FR-055; acceptance 1, 2, 9, 19)."""

import logging

import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app
from src.gateway import credentials, pins, settings
from tests.gateway.conftest import ADMIN, ADMIN_SECRET, CALLER, CALLER_TOKEN

PIN = "/v1/gateway/pins"
LIMITS = "/v1/gateway/limits"
SETTINGS = "/v1/gateway/admin/settings"
REVOKE = "/v1/gateway/admin/revoke"

CALLER_ROUTES = [("post", PIN), ("get", LIMITS)]
ADMIN_ROUTES = [("put", SETTINGS), ("post", REVOKE)]


def call(client, method, path, headers=None, **kwargs):
    return getattr(client, method)(path, headers=headers or {}, **kwargs)


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert body["foundry"] == {"provider_attempt": "not_sent", "provider_status": None}
    return body["error"]


def pin_request(**changes):
    body = {"model": "local", "run_seconds": 300}
    body.update(changes)
    return body


# --- authentication ----------------------------------------------------------


@pytest.mark.parametrize("method,path", CALLER_ROUTES)
def test_the_caller_routes_refuse_a_missing_or_wrong_token(client, method, path):
    kwargs = {"json": pin_request()} if method == "post" else {}
    for headers in (
        {},
        {"Authorization": "Bearer wrong-synthetic-token-0123456789"},
        {"Authorization": "Basic " + CALLER_TOKEN},
        {"Authorization": CALLER_TOKEN},
        {"Authorization": "Bearer "},
    ):
        response = call(client, method, path, headers, **kwargs)
        assert_error(response, 401, "unauthorized")


@pytest.mark.parametrize("method,path", CALLER_ROUTES)
def test_the_admin_secret_does_not_open_the_caller_routes(client, method, path):
    headers = {"Authorization": f"Bearer {ADMIN_SECRET}", **ADMIN}
    kwargs = {"json": pin_request()} if method == "post" else {}

    assert_error(call(client, method, path, headers, **kwargs), 401, "unauthorized")


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_the_caller_token_does_not_open_the_admin_routes(client, method, path):
    kwargs = {"json": {}} if method == "put" else {}

    for headers in ({}, CALLER, {"X-Admin-Secret": "wrong-synthetic-secret-123"}):
        response = call(client, method, path, headers, **kwargs)
        assert_error(response, 403, "admin_unauthorized")


def test_the_401_response_names_the_scheme(client):
    response = client.get(LIMITS)

    assert response.headers["www-authenticate"] == "Bearer"


def test_a_caller_route_is_disabled_when_no_token_can_be_read(gw, monkeypatch):
    blocker = gw.tmp / "a-file"
    blocker.write_text("x")
    monkeypatch.setenv("LLM_GATEWAY_TOKEN_DIR", str(blocker / "tokens"))
    monkeypatch.setenv("LLM_ADMIN_SECRET", ADMIN_SECRET)
    client = TestClient(app)

    response = client.get(LIMITS, headers=CALLER)

    assert_error(response, 503, "gateway_unavailable")
    assert client.get(LIMITS).status_code == 503  # not even without a header


def test_an_admin_route_is_disabled_when_no_secret_can_be_kept(gw, monkeypatch):
    blocker = gw.tmp / "a-file"
    blocker.write_text("x")
    monkeypatch.setenv("LLM_GATEWAY_STATE_DIR", str(blocker / "state"))
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    client = TestClient(app)

    response = client.put(SETTINGS, json={}, headers=ADMIN)

    assert_error(response, 503, "gateway_unavailable")


def test_equal_credentials_refuse_every_gateway_route(gw, monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    monkeypatch.setenv("LLM_ADMIN_SECRET", CALLER_TOKEN)
    client = TestClient(app)

    same = {"Authorization": f"Bearer {CALLER_TOKEN}", "X-Admin-Secret": CALLER_TOKEN}
    for method, path in CALLER_ROUTES + ADMIN_ROUTES:
        kwargs = {"json": {}} if method in ("post", "put") else {}
        assert_error(
            call(client, method, path, same, **kwargs), 503, "gateway_unavailable"
        )


def test_generated_credentials_work_end_to_end(gw):
    client = TestClient(app)
    credentials.ensure()
    token = (gw.tokens / "caller-token").read_text().strip()
    admin = (gw.state / "admin-secret").read_text().strip()

    assert (
        client.get(LIMITS, headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )
    assert (
        client.put(SETTINGS, json={}, headers={"X-Admin-Secret": admin}).status_code
        == 200
    )


def test_start_up_creates_the_credentials_and_never_fails(gw):
    levels = {name: logging.getLogger(name).level for name in ("", "src", "shared")}
    try:
        with TestClient(app):
            pass
    finally:
        for name, level in levels.items():
            logging.getLogger(name).setLevel(level)

    assert (gw.tokens / "caller-token").is_file()


def test_a_start_up_failure_is_logged_without_stopping_the_service(
    gw, monkeypatch, caplog
):
    def broken():
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(credentials, "ensure", broken)
    from src import gateway

    with caplog.at_level(logging.WARNING):
        gateway.start()

    assert "synthetic failure" not in caplog.text  # exception text is never logged


# --- POST /v1/gateway/pins ---------------------------------------------------


def test_a_pin_for_the_standard_local_ollama_on_a_new_installation(client):
    response = client.post(PIN, json=pin_request(), headers=CALLER)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "pin",
        "pin_id",
        "expires_at",
        "connection",
        "model",
        "context_window",
        "max_output_tokens",
        "max_request_bytes",
        "timeout_seconds",
        "price",
    }
    assert body["connection"] == "local"
    assert body["model"] == "ollama/qwen3:8b"
    assert body["context_window"] is None
    assert body["max_output_tokens"] == 8192
    assert body["timeout_seconds"] == 300
    assert body["max_request_bytes"] == 1048576
    assert body["price"] is None
    assert body["expires_at"].endswith("+00:00")
    assert pins.verify(body["pin"]).pin_id == body["pin_id"]


def test_the_context_window_is_reported_only_when_it_is_applied(client):
    body = client.post(
        PIN, json=pin_request(settings={"context_window": 8192}), headers=CALLER
    ).json()

    assert body["context_window"] == 8192


@pytest.mark.parametrize("model", ["fast", "big", "cloudy", "groq/llama-3.1-8b"])
def test_other_connections_are_refused_until_approved(client, model):
    response = client.post(PIN, json=pin_request(model=model), headers=CALLER)

    assert_error(response, 403, "connection_not_approved")


def test_an_administrator_approval_opens_one_connection(client):
    refused = client.post(PIN, json=pin_request(model="fast"), headers=CALLER)
    assert refused.status_code == 403

    client.put(
        SETTINGS,
        json={"approve": [{"kind": "alias", "name": "fast"}]},
        headers=ADMIN,
    )
    assert (
        client.post(PIN, json=pin_request(model="fast"), headers=CALLER).status_code
        == 200
    )

    client.put(
        SETTINGS,
        json={"withdraw": [{"kind": "alias", "name": "fast"}]},
        headers=ADMIN,
    )
    assert (
        client.post(PIN, json=pin_request(model="fast"), headers=CALLER).status_code
        == 403
    )


def test_withdrawing_approval_stops_an_issued_pin(client):
    pin = client.post(PIN, json=pin_request(), headers=CALLER).json()["pin"]
    pins.verify(pin)

    client.put(SETTINGS, json={"local_ollama": False}, headers=ADMIN)

    from src.gateway.errors import GatewayError

    with pytest.raises(GatewayError) as caught:
        pins.verify(pin)
    assert caught.value.code == "connection_not_approved"
    assert_error(
        client.post(PIN, json=pin_request(), headers=CALLER),
        403,
        "connection_not_approved",
    )


@pytest.mark.parametrize(
    "body,status,code,field",
    [
        ({"run_seconds": 300}, 422, "invalid_request", "model"),
        ({"model": "local"}, 422, "invalid_request", "run_seconds"),
        (pin_request(model=5), 422, "invalid_request", "model"),
        (pin_request(model=""), 422, "invalid_request", "model"),
        (pin_request(model="nothing-like-it"), 422, "invalid_request", "model"),
        (pin_request(model="foreign"), 422, "unsupported_provider", None),
        (pin_request(run_seconds=316), 422, "over_ceiling", "run_seconds"),
        (pin_request(max_output_tokens=8193), 422, "over_ceiling", "max_output_tokens"),
        (pin_request(timeout_seconds=301), 422, "over_ceiling", "timeout_seconds"),
        (
            pin_request(settings={"context_window": 99999}),
            422,
            "over_ceiling",
            "settings.context_window",
        ),
        (
            pin_request(settings={"reasoning": "high"}),
            422,
            "unsupported_setting",
            "settings.reasoning",
        ),
        (
            pin_request(settings={"temperature": 9}),
            422,
            "invalid_request",
            "settings.temperature",
        ),
        (pin_request(settings=[1]), 422, "invalid_request", "settings"),
        (pin_request(surprise=1), 422, "invalid_request", "surprise"),
        (
            pin_request(price_currency="USD"),
            422,
            "unsupported_setting",
            "price_currency",
        ),
    ],
)
def test_each_refusal_names_what_is_wrong(client, body, status, code, field):
    response = client.post(PIN, json=body, headers=CALLER)

    error = assert_error(response, status, code)
    if field:
        assert error["field"] == field
    if code == "over_ceiling":
        assert isinstance(error["limit"], int)


def test_an_over_ceiling_error_states_the_limit(client):
    error = assert_error(
        client.post(PIN, json=pin_request(run_seconds=316), headers=CALLER),
        422,
        "over_ceiling",
    )

    assert error["limit"] == 315


@pytest.mark.parametrize(
    "content", [b"{not json", b"[]", b'"text"', b"", b"null", b"\xff\xfe"]
)
def test_a_body_that_is_not_a_json_object_is_refused(client, content):
    response = client.post(
        PIN, content=content, headers={**CALLER, "Content-Type": "application/json"}
    )

    assert_error(response, 422, "invalid_request")


def test_an_oversized_body_is_refused(client):
    response = client.post(
        PIN,
        content=b'{"model": "' + b"a" * 70000 + b'"}',
        headers={**CALLER, "Content-Type": "application/json"},
    )

    assert_error(response, 413, "request_too_large")


def test_a_refused_pin_request_issues_nothing(client, caplog):
    with caplog.at_level(logging.DEBUG):
        client.post(PIN, json=pin_request(price_currency="USD"), headers=CALLER)

    assert "pin issued" not in caplog.text


# --- GET /v1/gateway/limits --------------------------------------------------


def test_limits_list_the_ceilings_the_margin_and_each_connection(client):
    body = client.get(LIMITS, headers=CALLER).json()

    assert body["ceilings"] == {
        "max_output_tokens": 8192,
        "timeout_seconds": 300,
        "context_window": 32768,
        "max_request_bytes": 1048576,
        "run_seconds": 315,
    }
    assert body["pin_margin_seconds"] == 60
    connections = {(c["type"], c["name"]): c["kind"] for c in body["connections"]}
    assert connections[("alias", "local")] == "ollama"
    assert ("alias", "fast") not in connections


def test_limits_show_a_connection_once_it_is_approved(client):
    client.put(
        SETTINGS,
        json={
            "approve": [
                {"kind": "alias", "name": "wrapped"},
                {"kind": "provider", "name": "anthropic"},
            ]
        },
        headers=ADMIN,
    )

    body = client.get(LIMITS, headers=CALLER).json()

    connections = {(c["type"], c["name"]): c["kind"] for c in body["connections"]}
    assert connections[("alias", "wrapped")] == "hosted"
    assert connections[("provider", "anthropic")] == "hosted"


def test_limits_carry_no_address_or_credential(client):
    text = client.get(LIMITS, headers=CALLER).text

    for marker in ("example.invalid", "synthetic", "http://", "https://"):
        assert marker not in text


# --- the admin routes --------------------------------------------------------


def test_an_empty_update_shows_the_current_settings(client):
    response = client.put(SETTINGS, json={}, headers=ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body["local_ollama"] == {"enabled": True}
    assert body["approvals"] == []
    assert body["ceilings"]["run_seconds"] == 315


def _state_files():
    directory = credentials.state_dir()
    return {
        path.name: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(directory.iterdir())
    }


def test_an_empty_update_writes_nothing_when_no_settings_exist(client):
    pin = client.post(PIN, json=pin_request(), headers=CALLER).json()["pin"]
    before = _state_files()

    assert client.put(SETTINGS, json={}, headers=ADMIN).status_code == 200

    assert _state_files() == before  # no settings file created, no key touched
    assert not settings.settings_path().exists()
    assert pins.verify(pin).name == "local"
    assert CALLER_TOKEN == credentials.caller_token()


def test_an_empty_update_leaves_an_existing_settings_file_and_pins_alone(client):
    client.put(SETTINGS, json={"ceilings": {"max_output_tokens": 5000}}, headers=ADMIN)
    pin = client.post(PIN, json=pin_request(), headers=CALLER).json()["pin"]
    before = _state_files()

    assert client.put(SETTINGS, json={}, headers=ADMIN).status_code == 200

    assert _state_files() == before  # bytes and modification times identical
    assert pins.verify(pin).name == "local"
    assert credentials.admin_secret() == ADMIN_SECRET


def test_a_ceiling_change_applies_to_new_pins_and_not_to_issued_ones(client):
    old = client.post(PIN, json=pin_request(), headers=CALLER).json()["pin"]

    changed = client.put(
        SETTINGS, json={"ceilings": {"max_output_tokens": 1000}}, headers=ADMIN
    )
    assert changed.json()["ceilings"]["max_output_tokens"] == 1000

    assert pins.verify(old).max_output_tokens == 8192
    new = client.post(PIN, json=pin_request(), headers=CALLER).json()
    assert new["max_output_tokens"] == 1000
    assert (
        client.get(LIMITS, headers=CALLER).json()["ceilings"]["max_output_tokens"]
        == 1000
    )


def test_lowering_a_ceiling_refuses_a_pin_request_above_it(client):
    client.put(SETTINGS, json={"ceilings": {"run_seconds": 200}}, headers=ADMIN)

    response = client.post(PIN, json=pin_request(run_seconds=300), headers=CALLER)

    assert response.json()["error"]["limit"] == 200


def test_an_invalid_update_is_refused_and_changes_nothing(client):
    client.put(SETTINGS, json={"ceilings": {"max_output_tokens": 1000}}, headers=ADMIN)

    response = client.put(
        SETTINGS,
        json={"ceilings": {"max_output_tokens": 2000, "run_seconds": 4000}},
        headers=ADMIN,
    )

    error = assert_error(response, 422, "over_ceiling")
    assert error["field"] == "ceilings.run_seconds" and error["limit"] == 3615
    assert (
        client.put(SETTINGS, json={}, headers=ADMIN).json()["ceilings"][
            "max_output_tokens"
        ]
        == 1000
    )


def test_the_run_ceiling_can_be_raised_to_the_eventual_bound_and_no_further(client):
    ok = client.put(SETTINGS, json={"ceilings": {"run_seconds": 3615}}, headers=ADMIN)
    assert ok.status_code == 200
    assert (
        client.post(PIN, json=pin_request(run_seconds=3615), headers=CALLER).status_code
        == 200
    )
    bad = client.put(SETTINGS, json={"ceilings": {"run_seconds": 3616}}, headers=ADMIN)
    assert_error(bad, 422, "over_ceiling")


def test_approvals_are_listed_without_addresses(client):
    response = client.put(
        SETTINGS,
        json={"approve": [{"kind": "alias", "name": "wrapped"}]},
        headers=ADMIN,
    )

    approvals = response.json()["approvals"]
    assert [(a["kind"], a["name"], a["provider"]) for a in approvals] == [
        ("alias", "wrapped", "openai")
    ]
    assert "example.invalid" not in response.text


def test_revoking_stops_every_pin_and_keeps_the_approvals(client):
    client.put(
        SETTINGS, json={"approve": [{"kind": "alias", "name": "fast"}]}, headers=ADMIN
    )
    pin = client.post(PIN, json=pin_request(model="fast"), headers=CALLER).json()["pin"]

    response = client.post(REVOKE, headers=ADMIN)

    assert response.status_code == 200 and response.json() == {"revoked": True}
    from src.gateway.errors import GatewayError

    with pytest.raises(GatewayError) as caught:
        pins.verify(pin)
    assert caught.value.code == "pin_invalid"
    assert (
        client.post(PIN, json=pin_request(model="fast"), headers=CALLER).status_code
        == 200
    )


def test_an_unreadable_settings_file_refuses_new_pins_and_is_not_overwritten(client):
    settings.settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings.settings_path().write_text("{not json", encoding="utf-8")

    assert_error(
        client.post(PIN, json=pin_request(), headers=CALLER), 503, "gateway_unavailable"
    )
    assert_error(client.get(LIMITS, headers=CALLER), 503, "gateway_unavailable")
    assert_error(
        client.put(SETTINGS, json={}, headers=ADMIN), 503, "gateway_unavailable"
    )
    assert settings.settings_path().read_text(encoding="utf-8") == "{not json"


def test_the_service_stays_up_with_an_unreadable_settings_file(client):
    settings.settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings.settings_path().write_text("{not json", encoding="utf-8")

    assert client.get("/health").status_code == 200
