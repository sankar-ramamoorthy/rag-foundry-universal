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
