# rag_orchestrator/tests/test_product_models.py
"""
Issue #490 (spec 021, R3): the product API's model and settings contract.

llm_service is replaced by a mock transport. The contract lists presets,
endpoints, per-kind settings support, administrative bounds and the Ask
evidence-capacity constraints; it never gates selection and never carries a
credential or an endpoint address.
"""

import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app

pytestmark = pytest.mark.unit

KEY = "sk-sentinel-490"

MENU = {
    "models": [
        {
            "alias": "default",
            "model": "ollama/qwen3:4b",
            "is_default": True,
            "overridden_by_policy": False,
            "kind": "ollama",
            "hosted": False,
        },
        {
            "alias": "fast",
            "model": "openrouter/some/model",
            "is_default": False,
            "overridden_by_policy": False,
            "kind": "native",
            "hosted": True,
        },
    ],
    "default": "default",
    "endpoints": [
        {
            "name": "local",
            "provider": "ollama",
            "api_base": "http://private.example.invalid:11434",
            "api_key_configured": False,
            "kind": "ollama",
            "hosted": False,
            "available_models": ["qwen3:4b", "llama3:8b"],
        },
        {
            "name": "near",
            "provider": "openai",
            "api_base": "https://near.example.invalid/v1",
            "api_key_configured": True,
            "kind": "openai_compatible",
            "hosted": True,
            "available_models": None,
        },
        {
            "name": "nvidia_nim",
            "provider": "nvidia_nim",
            "api_base": "https://nim.example.invalid/v1",
            "api_key_configured": False,
            "kind": "native",
            "hosted": True,
        },
    ],
    "providers": [
        {
            "name": "openrouter",
            "configured": True,
            "catalog_stale": True,
            "catalog": [{"id": "a/b:free", "free": True}, {"id": "c/d", "free": False}],
        },
        {"name": "groq", "configured": False, "catalog": [], "catalog_stale": False},
    ],
}
SCHEMA = {
    "kinds": {
        "ollama": {
            "supported": ["temperature", "num_ctx", "reasoning"],
            "reasoning": ["default", "off", "on", "low", "medium", "high"],
        },
        "openai_compatible": {
            "supported": ["temperature", "reasoning"],
            "reasoning": ["default", "low", "medium", "high"],
        },
        "native": {
            "supported": ["temperature", "reasoning"],
            "reasoning": ["default", "low", "medium", "high"],
        },
    },
    "ceilings": {"max_tokens": 8192, "timeout_seconds": 600, "num_ctx": 32768},
    "capture": {"per_request": True},
}


@pytest.fixture()
def llm(monkeypatch):
    state = {"down": False, "calls": []}

    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"].append(request.url.path)
        if state["down"]:
            raise httpx.ConnectError("down")
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=MENU)
        if request.url.path == "/v1/generation-settings":
            return httpx.Response(200, json=SCHEMA)
        if request.url.path == "/v1/models/resolve":
            model = request.url.params["model"]
            if model == "nonsense":
                return httpx.Response(
                    400,
                    json={"error": "Unknown model alias", "valid_aliases": ["default"]},
                )
            return httpx.Response(
                200,
                json={
                    "requested": model,
                    "resolved_model": "openai/" + model,
                    "alias": None,
                    "endpoint": "near",
                    "kind": "openai_compatible",
                    "hosted": True,
                    "known_alias": False,
                },
            )
        return httpx.Response(404)

    real = httpx.AsyncClient

    def patched(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched)
    state["client"] = TestClient(app)
    return state


def test_models_contract_lists_presets_endpoints_kinds_and_bounds(llm):
    body = llm["client"].get("/v1/product/models").json()
    assert body["default_alias"] == "default"
    assert [p["alias"] for p in body["presets"]] == ["default", "fast"]
    assert body["presets"][1]["hosted"] is True
    endpoints = {e["name"]: e for e in body["endpoints"]}
    assert endpoints["near"]["credential_configured"] is True
    assert endpoints["near"]["kind"] == "openai_compatible"
    assert endpoints["local"]["discoverable"] is True
    assert body["kinds"]["ollama"]["reasoning"][1] == "off"
    assert body["bounds"] == {
        "max_tokens": 8192,
        "timeout_seconds": 600,
        "num_ctx": 32768,
    }
    assert body["capture"] == {"per_request": True}


def test_the_contract_exposes_no_address_and_no_credential(llm):
    text = llm["client"].get("/v1/product/models").text
    assert "private.example.invalid" not in text
    assert "api_base" not in text
    assert KEY not in text


def test_ask_capacity_constraints_are_part_of_the_contract(llm):
    body = llm["client"].get("/v1/product/models").json()
    capacity = body["ask_capacity"]
    assert capacity["context_window_governed"] is True
    assert capacity["output_reserve_tokens"] == 2048  # orchestrator default
    assert capacity["max_tokens_limit"] == 2048  # the lower of reserve and ceiling


def test_ask_max_tokens_limit_is_the_lower_of_reserve_and_ceiling(llm, monkeypatch):
    schema = {**SCHEMA, "ceilings": {**SCHEMA["ceilings"], "max_tokens": 512}}
    monkeypatch.setattr(sys.modules[__name__], "SCHEMA", schema)
    body = llm["client"].get("/v1/product/models").json()
    assert body["ask_capacity"]["max_tokens_limit"] == 512


def test_unreachable_model_service_gives_the_stable_error(llm):
    llm["down"] = True
    response = llm["client"].get("/v1/product/models")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"


# ------------------------------------------------------------------ catalogue


def test_endpoint_catalogue_offers_select_values(llm):
    body = llm["client"].get("/v1/product/models/local/catalog").json()
    assert body["status"] == "available"
    assert [m["value"] for m in body["models"]] == ["local/qwen3:4b", "local/llama3:8b"]


def test_provider_catalogue_carries_free_flags_and_staleness(llm):
    body = llm["client"].get("/v1/product/models/openrouter/catalog").json()
    assert body["stale"] is True
    assert body["models"][0] == {
        "id": "a/b:free",
        "value": "openrouter/a/b:free",
        "free": True,
    }


def test_discovery_that_failed_is_reported_not_hidden(llm):
    body = llm["client"].get("/v1/product/models/near/catalog").json()
    assert body["status"] == "unavailable"
    assert body["models"] == []


def test_unconfigured_provider_is_unavailable(llm):
    body = llm["client"].get("/v1/product/models/groq/catalog").json()
    assert body["status"] == "unavailable"


def test_endpoint_without_a_list_route_is_unsupported(llm):
    body = llm["client"].get("/v1/product/models/nvidia_nim/catalog").json()
    assert body["status"] == "unsupported"


def test_unknown_source_is_not_found(llm):
    response = llm["client"].get("/v1/product/models/nope/catalog")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# ----------------------------------------------------------------- resolution


def test_any_identifier_the_registry_accepts_resolves_unlisted_or_not(llm):
    body = (
        llm["client"]
        .get("/v1/product/models/resolve", params={"model": "near/never-listed"})
        .json()
    )
    assert body["kind"] == "openai_compatible"
    assert body["known_alias"] is False
    assert body["endpoint"] == "near"


def test_an_unroutable_identifier_is_an_invalid_request_with_the_menu(llm):
    response = llm["client"].get(
        "/v1/product/models/resolve", params={"model": "nonsense"}
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert error["details"]["valid_aliases"] == ["default"]
