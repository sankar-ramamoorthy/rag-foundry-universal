# llm_service/tests/core/test_endpoint_credentials.py
"""
Issue #488 (spec 021, R1): per-endpoint credentials.

A named endpoint may carry its own ``api_key`` and ``extra_headers``. They
are passed on each call to that endpoint and to no other, so two
OpenAI-compatible services (for example NEAR AI and any other) no longer
collide on OPENAI_API_KEY. Provider-prefixed integrations keep their
environment-key behavior.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import src.core.llm_client as llm_client
from src.core import provider_capture
from src.core.model_registry import ModelRegistry, reset_registry

SENTINEL = "sk-sentinel-488-do-not-leak"


def _config(**endpoint_extra):
    return {
        "endpoints": {
            "near": {
                "provider": "openai",
                "api_base": "https://near.example.invalid/v1",
                **endpoint_extra,
            },
            "plain": {
                "provider": "openai",
                "api_base": "https://plain.example.invalid/v1",
            },
        }
    }


# ---------------------------------------------------------------- registry


def test_endpoint_resolution_carries_its_key_and_headers():
    registry = ModelRegistry(
        _config(api_key=SENTINEL, extra_headers={"x-tenant": "t1"})
    )
    resolved = registry.resolve(None, "near/some-model")
    assert resolved.model == "openai/some-model"
    assert resolved.api_base == "https://near.example.invalid/v1"
    assert resolved.api_key == SENTINEL
    assert resolved.extra_headers == {"x-tenant": "t1"}


def test_other_endpoints_and_raw_strings_carry_no_credentials():
    registry = ModelRegistry(_config(api_key=SENTINEL))
    for requested in ("plain/some-model", "openai/gpt-4o", "ollama/qwen3:4b"):
        resolved = registry.resolve(None, requested)
        assert resolved.api_key is None
        assert resolved.extra_headers is None


def test_alias_entry_may_carry_its_own_key():
    registry = ModelRegistry(
        {
            "models": {
                "hosted": {
                    "model": "openai/some-model",
                    "api_base": "https://near.example.invalid/v1",
                    "api_key": SENTINEL,
                }
            }
        }
    )
    assert registry.resolve(None, "hosted").api_key == SENTINEL


def test_declared_but_unset_key_removes_the_endpoint(monkeypatch):
    """`api_key: ${NEAR_API_KEY:}` with the variable unset: the endpoint
    does not exist, like an endpoint whose api_base variable is unset.
    Without this the call would fall back to OPENAI_API_KEY and send the
    wrong credential to a third party."""
    monkeypatch.delenv("NEAR_API_KEY", raising=False)
    registry = ModelRegistry(_config(api_key="${NEAR_API_KEY:}"))
    names = [e["name"] for e in registry.describe_endpoints()]
    assert "near" not in names
    assert "plain" in names
    # resolves as an unknown prefix -> raw LiteLLM string, no endpoint creds
    resolved = registry.resolve(None, "near/some-model")
    assert resolved.api_base is None
    assert resolved.api_key is None


def test_key_from_environment_is_interpolated(monkeypatch):
    monkeypatch.setenv("NEAR_API_KEY", SENTINEL)
    registry = ModelRegistry(_config(api_key="${NEAR_API_KEY:}"))
    assert registry.resolve(None, "near/m").api_key == SENTINEL


def test_resolved_model_repr_never_shows_the_key():
    registry = ModelRegistry(
        _config(api_key=SENTINEL, extra_headers={"x-tenant": SENTINEL})
    )
    resolved = registry.resolve(None, "near/m")
    assert SENTINEL not in repr(resolved)
    assert SENTINEL not in str(resolved)


def test_describe_endpoints_reports_configured_but_never_the_key():
    registry = ModelRegistry(
        _config(api_key=SENTINEL, extra_headers={"x-tenant": SENTINEL})
    )
    described = {e["name"]: e for e in registry.describe_endpoints()}
    assert described["near"]["api_key_configured"] is True
    assert described["plain"]["api_key_configured"] is False
    assert SENTINEL not in json.dumps(described)


def test_registry_registers_endpoint_secrets_for_capture_scrubbing():
    ModelRegistry(
        _config(api_key=SENTINEL, extra_headers={"x-tenant": SENTINEL + "-h"})
    )
    scrubbed = provider_capture.scrub_secrets(f"a {SENTINEL} b {SENTINEL}-h c")
    assert SENTINEL not in scrubbed
    assert scrubbed.count("<redacted>") == 2


# ------------------------------------------------------ call-time passthrough


class _FakeResponse:
    class _Msg:
        content = "ok"

    class _Choice:
        message = None

    _Choice.message = _Msg()
    choices = [_Choice()]
    usage = None


@pytest.fixture()
def calls(monkeypatch):
    seen = []

    async def fake_acompletion(**kwargs):
        seen.append(kwargs)
        return _FakeResponse()

    monkeypatch.setattr(llm_client.litellm, "acompletion", fake_acompletion)
    return seen


@pytest.fixture()
def endpoint_config(monkeypatch, tmp_path):
    import yaml

    path = tmp_path / "models.yaml"
    path.write_text(
        yaml.safe_dump(
            _config(api_key=SENTINEL, extra_headers={"x-tenant": "t1"})
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MODELS_CONFIG_PATH", str(path))
    monkeypatch.setenv("MODEL_POLICY_PATH", str(tmp_path / "policy.json"))
    reset_registry()
    yield
    reset_registry()


async def test_call_to_credentialed_endpoint_passes_key_and_headers(
    calls, endpoint_config
):
    await llm_client.generate_completion(context="c", query="q", model="near/m")
    assert calls[0]["api_key"] == SENTINEL
    assert calls[0]["extra_headers"] == {"x-tenant": "t1"}
    assert calls[0]["api_base"] == "https://near.example.invalid/v1"


async def test_call_to_other_endpoint_passes_no_key(calls, endpoint_config):
    await llm_client.generate_completion(context="c", query="q", model="plain/m")
    assert "api_key" not in calls[0]
    assert "extra_headers" not in calls[0]


# ------------------------------------------- real LiteLLM against a local server


class _Recorder(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Recorder.seen.append(
            {
                "port": self.server.server_address[1],
                "auth": self.headers.get("authorization"),
                "tenant": self.headers.get("x-tenant"),
                "body": body,
            }
        )
        out = json.dumps(
            {
                "id": "1",
                "object": "chat.completion",
                "created": 1,
                "model": body.get("model"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            }
        ).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):  # silence
        pass


@pytest.fixture()
def two_servers():
    _Recorder.seen = []
    servers = [HTTPServer(("127.0.0.1", 0), _Recorder) for _ in range(2)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield servers
    for server in servers:
        server.shutdown()
        server.server_close()


async def test_two_endpoints_send_only_their_own_key(
    two_servers, monkeypatch, tmp_path
):
    import yaml

    a, b = two_servers
    path = tmp_path / "models.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "endpoints": {
                    "alpha": {
                        "provider": "openai",
                        "api_base": f"http://127.0.0.1:{a.server_address[1]}/v1",
                        "api_key": "key-alpha-488",
                        "extra_headers": {"x-tenant": "ta"},
                    },
                    "beta": {
                        "provider": "openai",
                        "api_base": f"http://127.0.0.1:{b.server_address[1]}/v1",
                        "api_key": "key-beta-488",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MODELS_CONFIG_PATH", str(path))
    monkeypatch.setenv("MODEL_POLICY_PATH", str(tmp_path / "policy.json"))
    monkeypatch.setenv("OPENAI_API_KEY", "key-process-env-488")
    reset_registry()
    try:
        await llm_client.generate_completion(context="c", query="q", model="alpha/m1")
        await llm_client.generate_completion(context="c", query="q", model="beta/m2")
    finally:
        reset_registry()

    by_port = {s["port"]: s for s in _Recorder.seen}
    assert by_port[a.server_address[1]]["auth"] == "Bearer key-alpha-488"
    assert by_port[a.server_address[1]]["tenant"] == "ta"
    assert by_port[b.server_address[1]]["auth"] == "Bearer key-beta-488"
    assert by_port[b.server_address[1]]["tenant"] is None
    assert all("key-process-env-488" not in str(s["auth"]) for s in _Recorder.seen)


# ------------------------------------------------------------- listing API


def test_models_listing_reports_configured_never_the_key(monkeypatch, tmp_path):
    import yaml
    from fastapi.testclient import TestClient

    from src.api.v1.main import app

    path = tmp_path / "models.yaml"
    path.write_text(
        yaml.safe_dump(_config(api_key=SENTINEL, extra_headers={"x-t": SENTINEL})),
        encoding="utf-8",
    )
    monkeypatch.setenv("MODELS_CONFIG_PATH", str(path))
    monkeypatch.setenv("MODEL_POLICY_PATH", str(tmp_path / "policy.json"))
    reset_registry()
    try:
        response = TestClient(app).get("/v1/models")
    finally:
        reset_registry()
    assert response.status_code == 200
    assert SENTINEL not in response.text
    endpoints = {e["name"]: e for e in response.json()["endpoints"]}
    assert endpoints["near"]["api_key_configured"] is True
    assert endpoints["plain"]["api_key_configured"] is False


# ------------------------------------- issue #505: passwords inside api_base

URL_PASSWORD = "synthetic-url-password-505"
URL_WITH_PASSWORD = f"http://svc:{URL_PASSWORD}@box.example.invalid:11434"


def test_a_password_inside_api_base_is_treated_as_a_credential():
    ModelRegistry(
        {"endpoints": {"box": {"provider": "ollama", "api_base": URL_WITH_PASSWORD}}}
    )

    assert URL_PASSWORD not in provider_capture.scrub_secrets(URL_WITH_PASSWORD)


@pytest.mark.asyncio
async def test_endpoint_listing_hides_the_password_but_discovery_still_uses_it(
    monkeypatch,
):
    from src.api.v1 import main

    ModelRegistry(
        {"endpoints": {"box": {"provider": "ollama", "api_base": URL_WITH_PASSWORD}}}
    )
    used = []

    async def catalog(name, family, entry):
        used.append(entry["api_base"])
        return [], False, True

    monkeypatch.setattr(main.model_catalog, "get_catalog", catalog)

    listed = await main._endpoint_inventory(
        {"name": "box", "provider": "ollama", "api_base": URL_WITH_PASSWORD}
    )

    assert used == [URL_WITH_PASSWORD]
    assert URL_PASSWORD not in json.dumps(listed)
    assert listed["api_base"].endswith("@box.example.invalid:11434")
