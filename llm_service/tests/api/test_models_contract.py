# llm_service/tests/api/test_models_contract.py
"""
Issue #490 (spec 021, R3): what llm_service tells the product API so the UI
can render model selection and settings from server truth.

Selection is never gated: nothing here marks a model as qualified, and the
catalogue stays advisory.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app
from src.core import generation_settings as gs
from src.core.model_catalog import reset_catalog_cache
from src.core.model_registry import ModelRegistry, reset_registry
from src.core.generation_settings import GenerationSettings, SettingsError

KEY = "sk-sentinel-490-endpoint-key"


class _Models(BaseHTTPRequestHandler):
    seen_auth: list = []

    def do_GET(self):  # noqa: N802 - http.server API
        _Models.seen_auth.append(self.headers.get("authorization"))
        if self.headers.get("authorization") != f"Bearer {KEY}":
            self.send_response(401)
            self.end_headers()
            return
        out = json.dumps(
            {"object": "list", "data": [{"id": "zeta-model"}, {"id": "alpha-model"}]}
        ).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


@pytest.fixture()
def menu(monkeypatch, tmp_path):
    import yaml

    _Models.seen_auth = []
    server = HTTPServer(("127.0.0.1", 0), _Models)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = tmp_path / "models.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "models": {
                    "pick": {
                        "model": "openai/pick-model",
                        "api_base": f"http://127.0.0.1:{server.server_address[1]}/v1",
                        "api_key": KEY,
                    },
                    "local": "ollama/qwen3:4b",
                },
                "endpoints": {
                    "near": {
                        "provider": "openai",
                        "api_base": f"http://127.0.0.1:{server.server_address[1]}/v1",
                        "api_key": KEY,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MODELS_CONFIG_PATH", str(path))
    monkeypatch.setenv("MODEL_POLICY_PATH", str(tmp_path / "policy.json"))
    reset_registry()
    reset_catalog_cache()
    yield TestClient(app)
    reset_registry()
    reset_catalog_cache()
    server.shutdown()
    server.server_close()


# -------------------------------------------------------------- the model menu


def test_presets_and_endpoints_carry_kind_and_hosted(menu):
    body = menu.get("/v1/models").json()
    aliases = {m["alias"]: m for m in body["models"]}
    assert (aliases["local"]["kind"], aliases["local"]["hosted"]) == ("ollama", False)
    assert aliases["pick"]["kind"] == "openai_compatible"
    assert aliases["pick"]["hosted"] is True
    endpoints = {e["name"]: e for e in body["endpoints"]}
    assert endpoints["near"]["kind"] == "openai_compatible"
    assert endpoints["near"]["hosted"] is True


def test_openai_compatible_endpoint_discovery_uses_its_own_key(menu):
    body = menu.get("/v1/models").json()
    near = {e["name"]: e for e in body["endpoints"]}["near"]
    assert near["available_models"] == ["alpha-model", "zeta-model"]
    assert set(_Models.seen_auth) == {f"Bearer {KEY}"}


def test_discovery_failure_degrades_without_hiding_the_endpoint(menu, monkeypatch):
    monkeypatch.setattr(_Models, "do_GET", lambda self: self.send_response(500))
    body = menu.get("/v1/models").json()
    near = {e["name"]: e for e in body["endpoints"]}["near"]
    assert near["available_models"] is None
    assert near["api_key_configured"] is True


def test_no_credential_value_appears_in_the_menu(menu):
    assert KEY not in menu.get("/v1/models").text


# ------------------------------------------------------------------ resolution


def test_resolve_reports_kind_for_any_acceptable_identifier(menu):
    known = menu.get("/v1/models/resolve", params={"model": "pick"}).json()
    assert known["kind"] == "openai_compatible"
    assert known["known_alias"] is True

    custom_on_endpoint = menu.get(
        "/v1/models/resolve", params={"model": "near/never-listed"}
    ).json()
    assert custom_on_endpoint["resolved_model"] == "openai/never-listed"
    assert custom_on_endpoint["endpoint"] == "near"
    assert custom_on_endpoint["known_alias"] is False

    raw = menu.get(
        "/v1/models/resolve", params={"model": "ollama/anything:1b"}
    ).json()
    assert raw["kind"] == "ollama"
    assert raw["hosted"] is False


def test_resolve_rejects_an_identifier_nothing_can_route(menu):
    response = menu.get("/v1/models/resolve", params={"model": "nonsense"})
    assert response.status_code == 400
    assert "pick" in response.json()["valid_aliases"]


def test_resolve_never_returns_a_credential(menu):
    assert KEY not in menu.get("/v1/models/resolve", params={"model": "pick"}).text


# ---------------------------------------------------------------- settings schema


def test_settings_schema_matches_what_validation_enforces(monkeypatch):
    """The schema is derived from the same rules validate_for applies, so the
    UI can never offer a setting the server would reject."""
    schema = TestClient(app).get("/v1/generation-settings").json()
    probes = {
        "ollama": gs_resolved("ollama/m", "http://h"),
        "openai_compatible": gs_resolved("openai/m", "https://h/v1"),
        "native": gs_resolved("openrouter/m", None),
    }
    values = {
        "temperature": 0.5,
        "top_p": 0.5,
        "max_tokens": 10,
        "seed": 1,
        "stop": ["x"],
        "timeout_seconds": 5,
        "num_ctx": 1024,
    }
    for kind, candidate in probes.items():
        supported = set(schema["kinds"][kind]["supported"])
        for name, value in values.items():
            settings = GenerationSettings(**{name: value})
            try:
                gs.validate_for(settings, candidate, None)
                accepted = True
            except SettingsError:
                accepted = False
            assert accepted == (name in supported), (kind, name)
        for level in schema["kinds"][kind]["reasoning"]:
            gs.validate_for(GenerationSettings(reasoning=level), candidate, None)
        for level in {"default", "off", "on", "low", "medium", "high"} - set(
            schema["kinds"][kind]["reasoning"]
        ):
            with pytest.raises(SettingsError):
                gs.validate_for(GenerationSettings(reasoning=level), candidate, None)


def test_settings_schema_reports_the_administrative_ceilings(monkeypatch):
    monkeypatch.setenv("LLM_SETTINGS_MAX_OUTPUT_TOKENS", "123")
    monkeypatch.setenv("LLM_SETTINGS_MAX_TIMEOUT_SECONDS", "45")
    monkeypatch.setenv("LLM_SETTINGS_MAX_NUM_CTX", "6789")
    ceilings = TestClient(app).get("/v1/generation-settings").json()["ceilings"]
    assert ceilings == {
        "max_tokens": 123,
        "timeout_seconds": 45,
        "num_ctx": 6789,
    }


def gs_resolved(model, api_base):
    from src.core.model_registry import ResolvedModel

    return ResolvedModel(alias=None, model=model, api_base=api_base, timeout=60.0)


def test_registry_describe_stays_free_of_credentials():
    registry = ModelRegistry(
        {"endpoints": {"near": {"provider": "openai", "api_base": "https://h/v1",
                                "api_key": KEY}}}
    )
    assert KEY not in json.dumps(registry.describe_endpoints())
