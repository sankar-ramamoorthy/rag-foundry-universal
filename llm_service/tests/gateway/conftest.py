"""Shared fixtures for the gateway control plane (spec 022, slice 1).

Everything is synthetic: temporary state and token directories, made-up
credentials, a registry built from a dictionary, and a guard that fails any
test that touches the network.
"""

import asyncio
import copy
import logging
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from src.core import model_registry
from src.core.model_registry import ModelRegistry
from src.gateway import credentials, pins, transport
from tests.gateway import network_guard
from tests.gateway.mock_provider import MockProvider

CALLER_TOKEN = "caller-token-synthetic-0123456789abcdef"
ADMIN_SECRET = "admin-secret-synthetic-0123456789abcdef"
ENDPOINT_KEY = "synthetic-endpoint-key-0123456789"
HEADER_SECRET = "synthetic-header-secret-0123456789"

CONFIG: Dict[str, Any] = {
    "models": {
        "local": {"model": "ollama/qwen3:8b", "api_base": "http://localhost:11434"},
        "docker": {
            "model": "ollama/qwen3:8b",
            "api_base": "http://host.docker.internal:11434",
        },
        "big": {
            "model": "ollama/llama3:70b",
            "api_base": "http://gpu-box.example.invalid:11434",
        },
        "cloudy": {
            "model": "ollama/gpt-oss:120b-cloud",
            "api_base": "http://localhost:11434",
        },
        "fast": "anthropic/claude-haiku-4-5",
        "grok": "groq/llama-3.1-8b-instant",
        "wrapped": {
            "model": "openai/some-model",
            "api_base": "http://compat.example.invalid/v1",
            "api_key": ENDPOINT_KEY,
            "extra_headers": {
                "X-Tenant": "team-a",
                "X-Api-Token": HEADER_SECRET,
            },
            "credential_headers": ["X-Api-Token"],
        },
        "foreign": "bedrock/some-model",
    },
    "endpoints": {
        "lab": {"provider": "ollama", "api_base": "http://lab.example.invalid:11434"},
        "compat": {
            "provider": "openai",
            "api_base": "http://compat.example.invalid/v1",
            "api_key": ENDPOINT_KEY,
        },
    },
}


def use_registry(monkeypatch: pytest.MonkeyPatch, config: Dict[str, Any]) -> None:
    monkeypatch.setattr(model_registry, "_registry", ModelRegistry(config))


@pytest.fixture(scope="session")
def _tls_context():
    """Built once for the whole run, as the service builds it once at start-up."""
    transport.prepare()
    return transport.tls_context()


@pytest.fixture(autouse=True)
def tls_prepared(_tls_context, monkeypatch):
    """What ``gateway.start()`` leaves behind. A test of the unprepared state
    sets ``transport._context`` to None itself."""
    monkeypatch.setattr(transport, "_context", _tls_context)


@pytest.fixture(autouse=True)
def network(monkeypatch):
    guard = network_guard.install(monkeypatch)
    yield guard
    assert guard.attempts == [], f"network attempted: {guard.attempts}"


@pytest.fixture()
def gw(tmp_path: Path, monkeypatch):
    state = tmp_path / "state"
    tokens = tmp_path / "tokens"
    monkeypatch.setenv("LLM_GATEWAY_STATE_DIR", str(state))
    monkeypatch.setenv("LLM_GATEWAY_TOKEN_DIR", str(tokens))
    for name in (
        "LLM_GATEWAY_TOKEN",
        "LLM_DEFAULT_ALIAS",
        "LLM_ADMIN_SECRET",
        "OPENAI_ORGANIZATION",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
        "OPENAI_API_KEY",
        "OPENAI_API_BASE",
        "NVIDIA_API_KEY",
        "NVIDIA_NIM_API_KEY",
        "NVIDIA_NIM_API_BASE",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_API_BASE",
        "OLLAMA_API_KEY",
        "OLLAMA_API_BASE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MODEL_POLICY_PATH", str(tmp_path / "model-policy.json"))
    use_registry(monkeypatch, CONFIG)
    return SimpleNamespace(state=state, tokens=tokens, tmp=tmp_path)


@pytest.fixture()
def creds(gw, monkeypatch):
    """Operator-supplied credentials, for deterministic route tests."""
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", CALLER_TOKEN)
    monkeypatch.setenv("LLM_ADMIN_SECRET", ADMIN_SECRET)
    credentials.ensure()  # what the application does once at start-up
    return gw


@pytest.fixture()
def client(creds):
    from src.api.v1.main import app

    return TestClient(app)


CALLER = {"Authorization": f"Bearer {CALLER_TOKEN}"}
ADMIN = {"X-Admin-Secret": ADMIN_SECRET}


def posix_mode(path: Path) -> int:
    return os.stat(path).st_mode & 0o777


# ------------------------------------------------------------- mock provider


def provider_config(url: str) -> Dict[str, Any]:
    """The registry with connections that point at the mock provider."""
    config = copy.deepcopy(CONFIG)
    config["models"]["mock"] = {
        "model": "openai/mock-model",
        "api_base": f"{url}/v1",
        "api_key": ENDPOINT_KEY,
        "extra_headers": {"X-Tenant": "team-a", "X-Api-Token": HEADER_SECRET},
        "credential_headers": ["X-Api-Token"],
    }
    config["models"]["mock-plain"] = {
        "model": "openai/mock-model",
        "api_base": f"{url}/v1",
    }
    config["models"]["mock-other"] = {
        "model": "openai/other-model",
        "api_base": f"{url}/v1",
        "api_key": ENDPOINT_KEY,
        "extra_headers": {"X-Tenant": "team-a", "X-Api-Token": HEADER_SECRET},
        "credential_headers": ["X-Api-Token"],
    }
    config["endpoints"]["mockep"] = {
        "provider": "openai",
        "api_base": f"{url}/v1",
        "api_key": ENDPOINT_KEY,
    }
    return config


@pytest.fixture()
def provider(network):
    """A mock OpenAI-compatible provider; the guard allows this one address."""
    server = MockProvider()
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    network.allow("127.0.0.1", server.port)
    yield server
    server.stop()
    thread.join(timeout=5)


APPROVED = ("mock", "mock-plain", "mock-other")


@pytest.fixture()
def served(creds, provider, monkeypatch):
    """Operator credentials, the mock provider, approved aliases and a client."""
    from src.api.v1.main import app

    use_registry(monkeypatch, provider_config(provider.url))
    api = TestClient(app)
    approvals = [{"kind": "alias", "name": n} for n in APPROVED]
    approvals.append({"kind": "endpoint", "name": "mockep"})
    response = api.put(
        "/v1/gateway/admin/settings", json={"approve": approvals}, headers=ADMIN
    )
    assert response.status_code == 200, response.text
    state = SimpleNamespace(client=api, provider=provider, monkeypatch=monkeypatch)

    def pin(model: str = "mock", run_seconds: int = 300, **options: Any) -> str:
        return pins.issue(model, run_seconds=run_seconds, **options).token

    def call(body=None, *, token=None, headers=None, model: str = "mock", **extra):
        sent = {**CALLER, "X-Foundry-Pin": token or pin(model)}
        sent.update(headers or {})
        payload = {"messages": [{"role": "user", "content": "hello"}]}
        payload.update(body or {})
        return api.post("/v1/chat/completions", json=payload, headers=sent, **extra)

    state.pin = pin
    state.call = call
    return state


@pytest.fixture()
def run(served, caplog):
    """Run an async scenario on a fresh loop and check the invariants after it."""
    caplog.set_level(logging.INFO, logger="src.gateway.completions")

    def go(scenario):
        async def main():
            before = set(asyncio.all_tasks())
            result = await scenario(served)
            await asyncio.sleep(0.05)  # let finished tasks be collected
            leaked = [
                t
                for t in asyncio.all_tasks() - before
                if t is not asyncio.current_task() and not t.done()
            ]
            assert leaked == [], f"tasks survived the call: {leaked}"
            return result

        return asyncio.run(main())

    return go
