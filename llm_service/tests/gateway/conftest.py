"""Shared fixtures for the gateway control plane (spec 022, slice 1).

Everything is synthetic: temporary state and token directories, made-up
credentials, a registry built from a dictionary, and a guard that fails any
test that touches the network.
"""

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from src.core import model_registry
from src.core.model_registry import ModelRegistry
from src.gateway import credentials
from tests.gateway import network_guard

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
        "LLM_ADMIN_SECRET",
        "OPENAI_ORGANIZATION",
        "OPENAI_ORG_ID",
        "OPENAI_PROJECT_ID",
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
