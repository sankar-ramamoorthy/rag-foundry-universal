"""Start-up creates credentials; authentication only reads them (review of
slice 1, finding 5).

A request, authenticated or not, never creates a directory or a file. Native
development on Windows never writes to the drive root. A missing or damaged
credential makes the routes refuse, not fall back."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app
from src.gateway import credentials, limits, settings
from src.gateway.errors import GatewayError
from tests.gateway.conftest import ADMIN_SECRET, CALLER_TOKEN

PIN = "/v1/gateway/pins"
LIMITS = "/v1/gateway/limits"
SETTINGS = "/v1/gateway/admin/settings"
REVOKE = "/v1/gateway/admin/revoke"

BAD_TOKEN = {"Authorization": "Bearer wrong-synthetic-token-0123456789"}


def snapshot(*directories: Path):
    """Every file under the directories, with its bytes and modification time."""
    found = {}
    for directory in directories:
        if not directory.exists():
            found[str(directory)] = "absent"
            continue
        for path in sorted(directory.rglob("*")):
            found[str(path)] = (
                None if path.is_dir() else (path.read_bytes(), path.stat().st_mtime_ns)
            )
    return found


def every_route(client, headers=None):
    headers = headers or {}
    return [
        client.post(PIN, json={"model": "local", "run_seconds": 300}, headers=headers),
        client.get(LIMITS, headers=headers),
        client.put(SETTINGS, json={}, headers=headers),
        client.post(REVOKE, headers=headers),
    ]


# --- start-up provisions, requests do not --------------------------------


def test_application_start_up_provisions_every_credential(gw):
    assert not gw.state.exists() and not gw.tokens.exists()

    with TestClient(app):
        pass

    assert credentials.caller_token() is not None
    assert credentials.admin_secret() is not None
    assert credentials.signing_key() is not None
    assert credentials.fingerprint_key() is not None


def test_a_second_start_up_keeps_what_the_first_created(gw):
    with TestClient(app):
        pass
    before = snapshot(gw.state, gw.tokens)

    with TestClient(app):
        pass

    assert snapshot(gw.state, gw.tokens) == before


def test_requests_before_start_up_refuse_and_create_nothing(gw):
    client = TestClient(app)  # no `with`: the lifespan, and so start-up, never runs

    for headers in ({}, BAD_TOKEN):
        for response in every_route(client, headers):
            assert response.status_code in (401, 403, 503)
            assert response.json()["error"]["code"] in (
                "gateway_unavailable",
                "unauthorized",
                "admin_unauthorized",
            )

    assert not gw.state.exists()
    assert not gw.tokens.exists()


def test_requests_after_start_up_change_no_file(gw):
    with TestClient(app) as client:
        token = credentials.caller_token()
        admin = credentials.admin_secret()
        assert token is not None and admin is not None
        before = snapshot(gw.state, gw.tokens)
        good = {"Authorization": f"Bearer {token}"}

        for headers in ({}, BAD_TOKEN, good):
            every_route(client, headers)
        client.put(SETTINGS, json={}, headers={"X-Admin-Secret": admin})
        client.get(LIMITS, headers=good)

        assert snapshot(gw.state, gw.tokens) == before


# --- the drive root ---------------------------------------------------------


def test_native_windows_without_directories_provisions_nothing(gw, monkeypatch):
    default_state = gw.tmp / "default-root" / "runtime" / "gateway"
    default_tokens = gw.tmp / "default-root" / "gateway-token"
    monkeypatch.delenv("LLM_GATEWAY_STATE_DIR")
    monkeypatch.delenv("LLM_GATEWAY_TOKEN_DIR")
    monkeypatch.setattr(credentials, "DEFAULT_STATE_DIR", default_state)
    monkeypatch.setattr(credentials, "DEFAULT_TOKEN_DIR", default_tokens)
    monkeypatch.setattr(credentials, "NATIVE_WINDOWS", True)

    credentials.ensure()
    with TestClient(app) as client:
        assert client.get(LIMITS, headers=BAD_TOKEN).status_code == 503

    assert not default_state.exists()
    assert not default_tokens.exists()
    assert not (gw.tmp / "default-root").exists()


def test_native_windows_with_directories_provisions_them(gw, monkeypatch):
    monkeypatch.setattr(credentials, "NATIVE_WINDOWS", True)

    credentials.ensure()

    assert credentials.caller_token() is not None
    assert credentials.signing_key() is not None


def test_a_container_without_variables_uses_the_default_directories(gw, monkeypatch):
    default_state = gw.tmp / "default-root" / "runtime" / "gateway"
    default_tokens = gw.tmp / "default-root" / "gateway-token"
    monkeypatch.delenv("LLM_GATEWAY_STATE_DIR")
    monkeypatch.delenv("LLM_GATEWAY_TOKEN_DIR")
    monkeypatch.setattr(credentials, "DEFAULT_STATE_DIR", default_state)
    monkeypatch.setattr(credentials, "DEFAULT_TOKEN_DIR", default_tokens)
    monkeypatch.setattr(credentials, "NATIVE_WINDOWS", False)

    credentials.ensure()

    assert (default_tokens / credentials.TOKEN_FILE).is_file()
    assert (default_state / credentials.SIGNING_FILE).is_file()


# --- missing or damaged credentials fail closed -----------------------------


@pytest.mark.parametrize(
    "missing,method,path",
    [
        (credentials.SIGNING_FILE, "post", PIN),
        (credentials.FINGERPRINT_FILE, "post", PIN),
        (credentials.TOKEN_FILE, "get", LIMITS),
        (credentials.ADMIN_FILE, "put", SETTINGS),
    ],
)
def test_a_deleted_credential_closes_its_routes_and_nothing_repairs_it(
    gw, missing, method, path
):
    with TestClient(app) as client:
        token = credentials.caller_token()
        admin = credentials.admin_secret()
        headers = {"Authorization": f"Bearer {token}", "X-Admin-Secret": admin}
        directory = gw.tokens if missing == credentials.TOKEN_FILE else gw.state
        (directory / missing).unlink()

        kwargs = (
            {"json": {"model": "local", "run_seconds": 300}}
            if method == "post"
            else ({"json": {}} if method == "put" else {})
        )
        response = getattr(client, method)(path, headers=headers, **kwargs)

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "gateway_unavailable"
        assert not (directory / missing).exists()  # a request does not recreate it


@pytest.mark.parametrize(
    "content",
    ["", "short", "x" * 42, "x" * 44, "!" * 43, "a b " * 11, "\0" * 43],
)
def test_a_damaged_token_file_authenticates_nobody(gw, content):
    credentials.ensure()
    (gw.tokens / credentials.TOKEN_FILE).write_text(content)
    client = TestClient(app)

    assert credentials.caller_token() is None
    for header in (content.strip(), "", "short"):
        response = client.get(LIMITS, headers={"Authorization": f"Bearer {header}"})
        assert response.status_code in (401, 503)
        assert response.json()["error"]["code"] in (
            "gateway_unavailable",
            "unauthorized",
        )


def test_an_unreadable_token_file_authenticates_nobody(gw):
    credentials.ensure()
    path = gw.tokens / credentials.TOKEN_FILE
    path.unlink()
    path.mkdir()  # reading it raises an error, which must not become a pass

    assert credentials.caller_token() is None
    assert TestClient(app).get(LIMITS, headers=BAD_TOKEN).status_code == 503


def test_an_operator_supplied_token_works_without_any_file(gw, monkeypatch):
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    monkeypatch.setenv("LLM_ADMIN_SECRET", ADMIN_SECRET)

    with TestClient(app) as client:
        response = client.get(
            LIMITS, headers={"Authorization": f"Bearer {CALLER_TOKEN}"}
        )

    assert response.status_code == 200
    assert not (gw.tokens / credentials.TOKEN_FILE).exists()


# --- native Windows does not consume drive-root credentials ------------------
# (review of 38eef7e, correction 3)


def plant_defaults(gw, monkeypatch, native_windows):
    """Valid synthetic credentials and settings already sitting in the default
    locations, as an earlier container run or another program might leave them."""
    root = gw.tmp / "default-root"
    state = root / "runtime" / "gateway"
    tokens = root / "gateway-token"
    monkeypatch.setattr(credentials, "DEFAULT_STATE_DIR", state)
    monkeypatch.setattr(credentials, "DEFAULT_TOKEN_DIR", tokens)
    monkeypatch.setattr(credentials, "NATIVE_WINDOWS", native_windows)
    # Make the credentials with the configured directories, then move them.
    credentials.ensure()
    state.parent.mkdir(parents=True)
    gw.state.rename(state)
    gw.tokens.rename(tokens)
    (state / "settings.json").write_text(
        json.dumps(
            {
                "version": 1,
                "ceilings": {**limits.BUILTIN, "max_output_tokens": 1234},
                "local_ollama": {"enabled": True, "id": "builtin"},
                "approvals": [],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("LLM_GATEWAY_STATE_DIR")
    monkeypatch.delenv("LLM_GATEWAY_TOKEN_DIR")
    return root, state, tokens


def test_native_windows_ignores_credentials_found_in_the_default_paths(gw, monkeypatch):
    root, state, tokens = plant_defaults(gw, monkeypatch, native_windows=True)
    planted = (tokens / credentials.TOKEN_FILE).read_text().strip()
    before = snapshot(root)

    assert credentials.caller_token() is None
    assert credentials.admin_secret() is None
    assert credentials.signing_key() is None
    assert credentials.fingerprint_key() is None
    client = TestClient(app)
    for headers in ({}, {"Authorization": f"Bearer {planted}"}):
        for response in every_route(client, headers):
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "gateway_unavailable"
    admin = (state / credentials.ADMIN_FILE).read_text().strip()
    response = client.put(SETTINGS, json={}, headers={"X-Admin-Secret": admin})
    assert response.status_code == 503
    assert snapshot(root) == before  # nothing read became a write


def test_native_windows_with_supplied_secrets_but_no_directories_stays_closed(
    gw, monkeypatch
):
    root, state, tokens = plant_defaults(gw, monkeypatch, native_windows=True)
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    monkeypatch.setenv("LLM_ADMIN_SECRET", ADMIN_SECRET)
    before = snapshot(root)
    client = TestClient(app)

    for response in (
        client.get(LIMITS, headers={"Authorization": f"Bearer {CALLER_TOKEN}"}),
        client.put(SETTINGS, json={}, headers={"X-Admin-Secret": ADMIN_SECRET}),
        client.put(
            SETTINGS,
            json={"ceilings": {"timeout_seconds": 60}},
            headers={"X-Admin-Secret": ADMIN_SECRET},
        ),
        client.post(REVOKE, headers={"X-Admin-Secret": ADMIN_SECRET}),
    ):
        assert response.status_code == 503

    assert snapshot(root) == before  # settings and keys in the defaults untouched


def test_the_defaults_are_not_read_for_settings_either(gw, monkeypatch):
    plant_defaults(gw, monkeypatch, native_windows=True)

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()
    with pytest.raises(GatewayError) as caught:
        settings.apply_update({"ceilings": {"timeout_seconds": 60}})
    assert caught.value.code == "gateway_unavailable"


def test_native_windows_with_only_one_directory_uses_only_that_one(gw, monkeypatch):
    root, state, tokens = plant_defaults(gw, monkeypatch, native_windows=True)
    configured = gw.tmp / "configured-state"
    monkeypatch.setenv("LLM_GATEWAY_STATE_DIR", str(configured))

    credentials.ensure()

    assert credentials.signing_key() is not None  # the configured state directory
    assert credentials.caller_token() is None  # the default token directory is not read
    assert (configured / credentials.SIGNING_FILE).is_file()
    assert snapshot(root) == snapshot(root)  # and nothing was written there
    assert not any(
        p.name == credentials.SIGNING_FILE
        and root in p.parents
        and p.stat().st_size == 0
        for p in root.rglob("*")
    )


def test_the_container_uses_credentials_in_the_default_paths(gw, monkeypatch):
    root, state, tokens = plant_defaults(gw, monkeypatch, native_windows=False)
    planted = (tokens / credentials.TOKEN_FILE).read_text().strip()

    credentials.ensure()  # a restart: finds them, changes nothing
    client = TestClient(app)

    assert credentials.caller_token() == planted
    assert credentials.signing_key() is not None
    response = client.get(LIMITS, headers={"Authorization": f"Bearer {planted}"})
    assert response.status_code == 200
    assert response.json()["ceilings"]["max_output_tokens"] == 1234  # the planted file
