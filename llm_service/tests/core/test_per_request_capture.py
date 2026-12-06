# llm_service/tests/core/test_per_request_capture.py
"""
Issue #492 (spec 021, R5): provider capture for one request, without a
deployment change.

`X-LLM-Capture: true` records the provider-bound request for that request
only, under the runtime volume when no capture directory is configured. The
response names the record. Credential redaction is unchanged.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

import src.core.llm_client as llm_client
from src.api.v1.main import app
from src.core import provider_capture
from src.core.model_registry import ModelRegistry

KEY = "sk-sentinel-492-endpoint-key"
HEADER_SECRET = "tenant-secret-492-value"


class _Provider(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Provider.seen.append(body)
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

    def log_message(self, *args):
        pass


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """A credentialed OpenAI-compatible endpoint on a local server; no
    capture directory configured; the runtime directory is a temp path."""
    _Provider.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    registry = ModelRegistry(
        {
            "endpoints": {
                "compat": {
                    "provider": "openai",
                    "api_base": f"http://127.0.0.1:{server.server_address[1]}/v1",
                    "api_key": KEY,
                    "extra_headers": {"x-tenant-token": HEADER_SECRET},
                }
            }
        }
    )
    monkeypatch.setattr(llm_client, "get_registry", lambda: registry)
    monkeypatch.delenv("LLM_PROVIDER_CAPTURE_DIR", raising=False)
    monkeypatch.delenv("LLM_PROVIDER_CAPTURE_PER_REQUEST", raising=False)
    runtime = tmp_path / "provider-capture"
    monkeypatch.setenv("LLM_PROVIDER_CAPTURE_RUNTIME_DIR", str(runtime))
    yield runtime
    server.shutdown()
    server.server_close()


def _generate(client, *, capture, settings=None):
    headers = {"X-LLM-Capture": "true"} if capture else {}
    body = {"context": "c", "query": "q"}
    if settings is not None:
        body["settings"] = settings
    response = client.post("/generate?model=compat/m", json=body, headers=headers)
    client.portal.call(provider_capture.drain)
    return response


def _records(directory):
    return [json.loads(p.read_text("utf-8")) for p in directory.rglob("*.json")]


def test_a_request_can_capture_itself_without_any_configuration(env):
    with TestClient(app) as client:
        response = _generate(client, capture=True)
    assert response.status_code == 200, response.text
    [record] = _records(env)
    assert response.json()["effective"]["capture_ids"] == [record["capture_id"]]


def test_uncaptured_requests_write_nothing_and_name_nothing(env):
    with TestClient(app) as client:
        response = _generate(client, capture=False)
    assert response.status_code == 200
    assert not env.exists()
    assert "capture_ids" not in response.json()["effective"]


def test_capture_is_per_request_with_no_restart_in_between(env):
    with TestClient(app) as client:
        first = _generate(client, capture=True)
        second = _generate(client, capture=False)
        third = _generate(client, capture=True)
    assert len(_records(env)) == 2
    assert "capture_ids" in first.json()["effective"]
    assert "capture_ids" not in second.json()["effective"]
    assert "capture_ids" in third.json()["effective"]


def test_the_record_shows_the_changed_setting_that_reached_the_provider(env):
    with TestClient(app) as client:
        _generate(client, capture=True, settings={"temperature": 0.37, "seed": 4})
    [record] = _records(env)
    body = record["provider_request"]["body"]
    assert body["temperature"] == 0.37
    assert body["seed"] == 4
    # and the provider really received it
    assert _Provider.seen[-1]["temperature"] == 0.37


def test_stored_credentials_are_redacted_from_the_record(env):
    with TestClient(app) as client:
        _generate(client, capture=True)
    text = "".join(p.read_text("utf-8") for p in env.rglob("*.json"))
    assert text
    assert KEY not in text
    assert HEADER_SECRET not in text
    assert "<redacted>" in text


def test_the_response_never_carries_prompt_or_credential_material(env):
    with TestClient(app) as client:
        response = _generate(client, capture=True)
    assert KEY not in response.text
    assert HEADER_SECRET not in response.text
    assert not {"context", "messages", "prompt", "capture"} & set(response.json())


def test_per_request_capture_can_be_disabled_by_configuration(env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_CAPTURE_PER_REQUEST", "0")
    with TestClient(app) as client:
        response = _generate(client, capture=True)
    assert response.status_code == 200
    assert not env.exists()
    effective = response.json()["effective"]
    assert "capture_ids" not in effective
    assert "disabled" in effective["capture_note"]


def test_a_configured_capture_directory_still_captures_every_request(
    env, monkeypatch, tmp_path
):
    configured = tmp_path / "configured"
    monkeypatch.setenv("LLM_PROVIDER_CAPTURE_DIR", str(configured))
    with TestClient(app) as client:
        _generate(client, capture=False)
    assert len(_records(configured)) == 1
    assert not env.exists()
