"""Persistent settings: approvals and ceilings (FR-018, FR-019, FR-026, FR-054,
FR-055; acceptance 2 and 9)."""

import json
import os

import pytest

from src.gateway import credentials, limits, settings
from src.gateway.errors import GatewayError


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def test_defaults_apply_while_the_file_is_absent(gw):
    current = settings.load()

    assert current["ceilings"] == limits.BUILTIN
    assert current["local_ollama"] == {"enabled": True, "id": "builtin"}
    assert current["approvals"] == []
    assert not settings.settings_path().exists()


def test_a_ceiling_change_persists_and_reloads(gw):
    settings.apply_update({"ceilings": {"max_output_tokens": 4096}})

    assert settings.settings_path().is_file()
    assert settings.load()["ceilings"]["max_output_tokens"] == 4096
    assert settings.load()["ceilings"]["timeout_seconds"] == 300  # untouched


def test_the_file_is_plain_json_without_secrets(gw):
    settings.apply_update({"approve": [{"kind": "provider", "name": "groq"}]})

    stored = json.loads(settings.settings_path().read_text(encoding="utf-8"))
    assert stored["version"] == 1
    assert stored["approvals"][0]["provider"] == "groq"
    assert "api.groq.com" not in json.dumps(stored)  # a keyed fingerprint only


@pytest.mark.parametrize(
    "content",
    ["{not json", "[]", '{"version": 99}', '{"version": 1, "ceilings": []}'],
)
def test_an_unreadable_file_refuses_instead_of_falling_back(gw, content):
    settings.settings_path().write_text(content, encoding="utf-8")

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


@pytest.mark.parametrize(
    "body",
    [
        {"ceilings": {"max_output_tokens": 0}},
        {"ceilings": {"max_output_tokens": -5}},
        {"ceilings": {"max_output_tokens": 1.5}},
        {"ceilings": {"max_output_tokens": True}},
        {"ceilings": {"max_output_tokens": "9"}},
        {"ceilings": {"run_seconds": 3616}},
        {"ceilings": {"nope": 1}},
        {"ceilings": [1]},
        {"unknown": 1},
        {"approve": [{"kind": "alias", "name": "missing"}]},
        {"approve": [{"kind": "provider", "name": "bedrock"}]},
        {"approve": [{"kind": "alias"}]},
        {"withdraw": [{"kind": "alias", "name": "fast"}]},
        {"local_ollama": "yes"},
        {
            "ceilings": {"max_output_tokens": 5000},
            "approve": [{"kind": "alias", "name": "missing"}],
        },
        {
            "ceilings": {"max_output_tokens": 5000},
            "withdraw": [{"kind": "alias", "name": "fast"}],
        },
        {"ceilings": {"max_output_tokens": 5000}, "local_ollama": "yes"},
        {"ceilings": {"max_output_tokens": 5000, "timeout_seconds": 0}},
        {"approve": [{"kind": "alias", "name": "fast"}], "local_ollama": 3},
    ],
)
def test_an_invalid_update_changes_nothing(gw, body):
    settings.apply_update({"ceilings": {"max_output_tokens": 4096}})
    before = settings.settings_path().read_bytes()

    with pytest.raises(GatewayError) as caught:
        settings.apply_update(body)

    assert caught.value.status == 422
    assert settings.settings_path().read_bytes() == before
    assert settings.load()["ceilings"]["max_output_tokens"] == 4096
    assert settings.load()["approvals"] == []


def test_error_codes_name_the_field_and_limit(gw):
    with pytest.raises(GatewayError) as low:
        settings.apply_update({"ceilings": {"max_output_tokens": 0}})
    assert low.value.code == "invalid_request"
    assert low.value.field == "ceilings.max_output_tokens"

    with pytest.raises(GatewayError) as high:
        settings.apply_update({"ceilings": {"run_seconds": 3616}})
    assert high.value.code == "over_ceiling"
    assert high.value.field == "ceilings.run_seconds"
    assert high.value.limit == 3615


def test_the_highest_value_can_be_set_in_isolated_settings(gw):
    settings.apply_update({"ceilings": {"run_seconds": 3615}})

    assert settings.load()["ceilings"]["run_seconds"] == 3615


def test_a_failed_write_keeps_the_previous_file(gw, monkeypatch):
    settings.apply_update({"ceilings": {"max_output_tokens": 4096}})
    before = settings.settings_path().read_bytes()

    def broken(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(GatewayError) as caught:
        settings.apply_update({"ceilings": {"max_output_tokens": 5000}})

    assert caught.value.code == "gateway_unavailable"
    assert settings.settings_path().read_bytes() == before
    assert [p.name for p in gw.state.iterdir() if p.suffix == ".tmp"] == []


def test_an_approval_persists_and_can_be_withdrawn(gw):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    assert [a["name"] for a in settings.load()["approvals"]] == ["fast"]

    settings.apply_update({"withdraw": [{"kind": "alias", "name": "fast"}]})
    assert settings.load()["approvals"] == []


def test_approving_again_keeps_the_identifier_when_nothing_changed(gw):
    body = {"approve": [{"kind": "alias", "name": "fast"}]}
    settings.apply_update(body)
    first = settings.load()["approvals"][0]["id"]

    settings.apply_update(body)

    assert settings.load()["approvals"][0]["id"] == first


def test_withdrawing_then_approving_gives_a_new_identifier(gw):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    first = settings.load()["approvals"][0]["id"]
    settings.apply_update({"withdraw": [{"kind": "alias", "name": "fast"}]})
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})

    assert settings.load()["approvals"][0]["id"] != first


def test_the_local_ollama_approval_can_be_withdrawn_and_it_survives(gw):
    settings.apply_update({"local_ollama": False})

    assert settings.load()["local_ollama"]["enabled"] is False
    # a later, unrelated update does not bring it back
    settings.apply_update({"ceilings": {"max_output_tokens": 4096}})
    assert settings.load()["local_ollama"]["enabled"] is False


def test_enabling_the_local_ollama_again_gives_a_new_identifier(gw):
    settings.apply_update({"local_ollama": False})
    settings.apply_update({"local_ollama": True})

    again = settings.load()["local_ollama"]
    assert again["enabled"] is True
    assert again["id"] != "builtin"


def test_the_view_hides_fingerprints(gw):
    settings.apply_update({"approve": [{"kind": "provider", "name": "groq"}]})

    shown = settings.view(settings.load())

    assert set(shown["approvals"][0]) == {
        "id",
        "kind",
        "name",
        "provider",
        "approved_at",
    }
    assert shown["local_ollama"] == {"enabled": True}
    assert shown["ceilings"] == limits.BUILTIN


# --- stored settings must be complete (review of 38eef7e, correction 2) -----


def good_file():
    return {
        "version": 1,
        "ceilings": dict(limits.BUILTIN),
        "local_ollama": {"enabled": True, "id": "builtin"},
        "approvals": [],
    }


def write(data):
    settings.settings_path().write_text(json.dumps(data), encoding="utf-8")


def test_a_complete_file_is_accepted(gw):
    write(good_file())

    assert settings.load()["ceilings"] == limits.BUILTIN


@pytest.mark.parametrize("missing", sorted(limits.BUILTIN))
def test_a_file_missing_one_ceiling_is_refused_not_restored(gw, missing):
    data = good_file()
    del data["ceilings"][missing]
    write(data)

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("ceilings"),
        lambda d: d.update(ceilings={}),
        lambda d: d["ceilings"].update(unknown=5),
        lambda d: d["ceilings"].update(run_seconds="315"),
        lambda d: d["ceilings"].update(run_seconds=3616),
        lambda d: d["ceilings"].update(run_seconds=0),
        lambda d: d.pop("local_ollama"),
        lambda d: d.pop("approvals"),
    ],
)
def test_other_incomplete_or_bad_files_are_refused(gw, mutate):
    data = good_file()
    mutate(data)
    write(data)

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


def test_an_incomplete_file_closes_the_routes_and_is_not_rewritten(client, gw):
    data = good_file()
    del data["ceilings"]["max_output_tokens"]
    write(data)
    before = settings.settings_path().read_bytes()
    pin_request = {"model": "local", "run_seconds": 300}
    headers = {"Authorization": f"Bearer {credentials.caller_token()}"}
    admin = {"X-Admin-Secret": credentials.admin_secret()}

    responses = [
        client.get("/v1/gateway/limits", headers=headers),
        client.post("/v1/gateway/pins", json=pin_request, headers=headers),
        client.put("/v1/gateway/admin/settings", json={}, headers=admin),
        client.put(
            "/v1/gateway/admin/settings",
            json={"ceilings": {"timeout_seconds": 60}},
            headers=admin,
        ),
    ]

    for response in responses:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "gateway_unavailable"
    assert settings.settings_path().read_bytes() == before


def test_a_missing_file_and_a_missing_directory_both_mean_defaults(gw):
    assert not gw.state.joinpath("settings.json").exists()
    assert settings.load()["ceilings"] == limits.BUILTIN

    import shutil

    shutil.rmtree(gw.state)  # the whole directory is absent too
    assert settings.load()["ceilings"] == limits.BUILTIN


def test_a_directory_where_the_file_should_be_is_refused_not_defaults(gw):
    settings.settings_path().mkdir()

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


@pytest.mark.parametrize("error", [PermissionError, OSError, IsADirectoryError])
def test_an_access_error_is_refused_not_defaults(gw, monkeypatch, error):
    from pathlib import Path

    write(good_file())  # a valid file that cannot be read must not become defaults

    def refuse(self, *args, **kwargs):
        raise error("denied")

    monkeypatch.setattr(Path, "read_text", refuse)

    with pytest.raises(settings.SettingsUnreadable):
        settings.load()


def test_an_access_error_is_a_503_over_http_not_a_server_error(client, gw, monkeypatch):
    from pathlib import Path

    write(good_file())
    token = {"Authorization": f"Bearer {credentials.caller_token()}"}
    real = Path.read_text

    def refuse(self, *args, **kwargs):
        if self.name == "settings.json":
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", refuse)

    response = client.get("/v1/gateway/limits", headers=token)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "gateway_unavailable"


def test_absence_is_decided_by_reading_not_by_a_stat_call(client, gw, monkeypatch):
    """Path.exists() raises on a permission error and returned False on others, so
    it could turn an unreadable directory into defaults or a server error. Only a
    read that finds no file means defaults."""
    from pathlib import Path

    write(good_file())

    def refuse(self, *args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "exists", refuse)
    headers = {"Authorization": f"Bearer {credentials.caller_token()}"}

    response = client.get("/v1/gateway/limits", headers=headers)

    assert response.status_code == 200  # the readable file decided, not exists()
