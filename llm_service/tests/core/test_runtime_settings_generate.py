# llm_service/tests/core/test_runtime_settings_generate.py
"""
Issue #489 (spec 021, R2): /generate accepts allowlisted per-request
settings, applies them to the provider-bound request, rejects what it cannot
apply before any provider call, and reports the effective values.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient

import src.core.llm_client as llm_client
from src.api.v1.main import app
from src.core import ollama_evidence
from src.core.model_registry import ModelRegistry

client = TestClient(app)


class _Msg:
    content = "ok"


class _Choice:
    message = _Msg()


class _FakeResponse:
    choices = [_Choice()]
    usage = None


@pytest.fixture()
def provider(monkeypatch):
    """Fake LiteLLM. `calls` records every provider call; `fail` names models
    that raise."""
    state = {"calls": [], "fail": set()}

    async def fake_acompletion(**kwargs):
        state["calls"].append(kwargs)
        if kwargs["model"] in state["fail"]:
            raise RuntimeError(f"{kwargs['model']} is down")
        return _FakeResponse()

    monkeypatch.setattr(llm_client.litellm, "acompletion", fake_acompletion)
    return state


def _registry(monkeypatch, config):
    registry = ModelRegistry(config)
    monkeypatch.setattr(llm_client, "get_registry", lambda: registry)
    return registry


CONFIG = {
    "models": {
        "main": "ollama/qwen3:4b",
        "backup": {"model": "openrouter/some/model"},
    },
    "endpoints": {
        "compat": {
            "provider": "openai",
            "api_base": "https://compat.example.invalid/v1",
            "api_key": "key-for-compat-489",
        }
    },
    "fallbacks": {"main": ["backup"]},
}


def _post(model, **body):
    return client.post(
        f"/generate?model={model}", json={"query": "q", "context": "c", **body}
    )


# ------------------------------------------------------------ applied settings


def test_settings_reach_the_provider_call(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    response = _post(
        "main",
        settings={"temperature": 0.3, "seed": 5, "reasoning": "off", "num_ctx": 2048},
    )
    assert response.status_code == 200, response.text
    sent = provider["calls"][0]
    assert sent["temperature"] == 0.3
    assert sent["seed"] == 5
    assert sent["think"] is False
    assert sent["num_ctx"] == 2048


def test_omitting_settings_changes_nothing(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    baseline = _post("main")
    assert baseline.status_code == 200
    sent = provider["calls"][0]
    for name in ("temperature", "top_p", "seed", "stop", "think", "num_ctx"):
        assert name not in sent
    assert sent["timeout"] == 120.0 or isinstance(sent["timeout"], float)


def test_custom_model_identifier_accepts_settings(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    response = _post("ollama/never-heard-of-it:1b", settings={"temperature": 0.9})
    assert response.status_code == 200
    assert provider["calls"][0]["model"] == "ollama/never-heard-of-it:1b"
    assert provider["calls"][0]["temperature"] == 0.9


def test_timeout_setting_replaces_the_candidate_timeout(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    _post("main", settings={"timeout_seconds": 17})
    assert provider["calls"][0]["timeout"] == 17


# ----------------------------------------------------------- explicit rejection


@pytest.mark.parametrize(
    "model,settings,field",
    [
        ("compat/some-model", {"num_ctx": 4096}, "num_ctx"),
        ("compat/some-model", {"reasoning": "off"}, "reasoning"),
        ("backup", {"reasoning": "on"}, "reasoning"),
        ("main", {"num_ctx": 10**9}, "num_ctx"),
        ("main", {"max_tokens": 10**9}, "max_tokens"),
    ],
)
def test_unsupported_setting_is_rejected_before_any_provider_call(
    monkeypatch, provider, model, settings, field
):
    _registry(monkeypatch, CONFIG)
    response = _post(model, settings=settings)
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "unsupported_setting"
    assert body["field"] == field
    assert body["detail"]
    assert provider["calls"] == []


@pytest.mark.parametrize(
    "settings",
    [{"temprature": 0.2}, {"temperature": 3}, {"stop": ["a"] * 5}],
)
def test_malformed_settings_are_rejected_before_any_provider_call(
    monkeypatch, provider, settings
):
    _registry(monkeypatch, CONFIG)
    response = _post("main", settings=settings)
    assert response.status_code == 422
    assert provider["calls"] == []


# ------------------------------------------------------------------- fallback


def test_allow_fallback_false_names_the_requested_model(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    provider["fail"] = {"ollama/qwen3:4b"}
    response = _post("main", settings={"allow_fallback": False})
    assert response.status_code == 503
    body = response.json()
    assert body["attempted_models"] == ["ollama/qwen3:4b"]
    assert "ollama/qwen3:4b" in body["error"]
    assert [c["model"] for c in provider["calls"]] == ["ollama/qwen3:4b"]


def test_fallback_is_used_by_default_and_reported(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    provider["fail"] = {"ollama/qwen3:4b"}
    response = _post("main", settings={"temperature": 0.2})
    assert response.status_code == 200
    effective = response.json()["effective"]
    assert effective["fallback_used"] is True
    assert effective["requested_model"] == "ollama/qwen3:4b"
    assert effective["model"] == "openrouter/some/model"
    assert effective["attempted_models"] == [
        "ollama/qwen3:4b",
        "openrouter/some/model",
    ]


def test_fallback_that_cannot_honor_a_setting_is_skipped_not_run(
    monkeypatch, provider
):
    """The primary accepts reasoning=off (Ollama); the fallback kind does not.
    It must not run with the setting silently dropped."""
    _registry(monkeypatch, CONFIG)
    provider["fail"] = {"ollama/qwen3:4b"}
    response = _post("main", settings={"reasoning": "off"})
    assert response.status_code == 503
    assert [c["model"] for c in provider["calls"]] == ["ollama/qwen3:4b"]
    body = response.json()
    assert "openrouter/some/model" in body["error"]
    assert "reasoning" in body["error"]


# ------------------------------------------------------------ effective record


def test_effective_record_without_settings(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    effective = _post("main").json()["effective"]
    assert effective == {
        "model": "ollama/qwen3:4b",
        "requested_model": "ollama/qwen3:4b",
        "alias": "main",
        "endpoint": None,
        "kind": "ollama",
        "hosted": False,
        "route": "litellm",
        "settings": {},
        "provider_params": {},
        "enforced": {},
        "fallback_used": False,
        "attempted_models": ["ollama/qwen3:4b"],
    }


def test_effective_record_reports_what_was_applied(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    effective = _post(
        "compat/m", settings={"temperature": 0.4, "reasoning": "high"}
    ).json()["effective"]
    assert effective["kind"] == "openai_compatible"
    assert effective["hosted"] is True
    # Issue #502: `<endpoint>/<model>` names an endpoint; a preset does not.
    assert (effective["alias"], effective["endpoint"]) == (None, "compat")
    assert effective["settings"] == {"temperature": 0.4, "reasoning": "high"}
    assert effective["provider_params"] == {
        "temperature": 0.4,
        "extra_body": {"reasoning_effort": "high"},
    }
    assert "key-for-compat-489" not in json.dumps(effective)


# ------------------------------- real LiteLLM against a local provider-shaped server


class _Server(BaseHTTPRequestHandler):
    seen: list = []
    shape = "openai"

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        _Server.seen.append(
            {"path": self.path, "body": body, "auth": self.headers.get("authorization")}
        )
        if _Server.shape == "ollama":
            out = {
                "model": body.get("model"),
                "created_at": "2025-01-01T00:00:00Z",
                "response": "ok",
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 1,
                "eval_count": 1,
            }
        else:
            out = {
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
        raw = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


@pytest.fixture()
def server():
    _Server.seen = []
    srv = HTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_settings_appear_in_the_real_ollama_request_body(monkeypatch, server):
    _Server.shape = "ollama"
    base = f"http://127.0.0.1:{server.server_address[1]}"
    _registry(
        monkeypatch,
        {"endpoints": {"loc": {"provider": "ollama", "api_base": base}}},
    )
    response = _post(
        "loc/qwen3:4b",
        settings={
            "temperature": 0.25,
            "top_p": 0.8,
            "seed": 11,
            "stop": ["STOP"],
            "max_tokens": 64,
            "num_ctx": 3072,
            "reasoning": "off",
        },
    )
    assert response.status_code == 200, response.text
    # LiteLLM also probes /api/show for model info; pick the generate call.
    body = [r for r in _Server.seen if r["path"].endswith("/api/generate")][-1]["body"]
    assert body["think"] is False
    assert body["options"] == {
        "temperature": 0.25,
        "top_p": 0.8,
        "seed": 11,
        "stop": ["STOP"],
        "num_predict": 64,
        "num_ctx": 3072,
    }


def test_settings_appear_in_the_real_openai_compatible_request_body(
    monkeypatch, server
):
    _Server.shape = "openai"
    base = f"http://127.0.0.1:{server.server_address[1]}/v1"
    _registry(
        monkeypatch,
        {
            "endpoints": {
                "compat": {
                    "provider": "openai",
                    "api_base": base,
                    "api_key": "key-compat-489",
                }
            }
        },
    )
    response = _post(
        "compat/custom-model",
        settings={"temperature": 0.6, "max_tokens": 32, "reasoning": "low"},
    )
    assert response.status_code == 200, response.text
    seen = _Server.seen[-1]
    assert seen["auth"] == "Bearer key-compat-489"
    assert seen["body"]["temperature"] == 0.6
    assert seen["body"]["max_tokens"] == 32
    assert seen["body"]["reasoning_effort"] == "low"


# ---------------------------------------------- evidence-admission (Ask) path


def _fake_ollama(requests, window=8192):
    digest = "a" * 64

    def serve(req):
        data = json.loads(req.content) if req.content else {}
        if req.url.path == "/api/version":
            payload = {"version": "0.32.1"}
        elif req.url.path == "/api/ps":
            payload = {
                "models": [
                    {"name": "qwen3:4b", "context_length": window, "digest": digest}
                ]
            }
        elif req.url.path == "/api/show":
            payload = {
                "model_info": {
                    "tokenizer.ggml.model": "gpt2",
                    "tokenizer.ggml.pre": "qwen2",
                }
            }
        elif data.get("_debug_render_only"):
            payload = {
                "done": False,
                "_debug_info": {"rendered_template": data["prompt"]},
            }
        elif "prompt" not in data:
            payload = {"done": True}
        else:
            requests.append(data)
            payload = {
                "model": "qwen3:4b",
                "done": True,
                "prompt_eval_count": 50,
                "eval_count": 4,
                "response": "answer",
            }
        return httpx.Response(200, json=payload)

    return serve


def _evidence_call(monkeypatch, requests, settings):
    monkeypatch.setattr(ollama_evidence, "_verified_until", {})
    real = httpx.AsyncClient
    monkeypatch.setattr(
        ollama_evidence,
        "_client",
        lambda **kw: real(transport=httpx.MockTransport(_fake_ollama(requests)), **kw),
    )
    _registry(
        monkeypatch,
        {
            "endpoints": {
                "loc": {"provider": "ollama", "api_base": "http://ollama.example.invalid"}
            }
        },
    )
    passages = ["alpha evidence", "beta evidence"]
    return client.post(
        "/generate?model=loc/qwen3:4b",
        json={
            "query": "Question?",
            "context": "\n\n".join(passages),
            "evidence_passages": passages,
            **({"settings": settings} if settings is not None else {}),
        },
        headers={"X-RAG-Capacity": "enlarged", "X-RAG-Output-Reserve": "128"},
    )


def test_settings_reach_the_native_evidence_request(monkeypatch):
    requests: list = []
    response = _evidence_call(
        monkeypatch,
        requests,
        {"temperature": 0.15, "seed": 9, "stop": ["END"], "max_tokens": 64,
         "reasoning": "off"},
    )
    assert response.status_code == 200, response.text
    wire = requests[-1]
    assert wire["think"] is False
    assert wire["options"]["temperature"] == 0.15
    assert wire["options"]["seed"] == 9
    assert wire["options"]["stop"] == ["END"]
    assert wire["options"]["num_predict"] == 64
    assert wire["options"]["num_ctx"] == 8192  # still capacity-admitted
    effective = response.json()["effective"]
    assert effective["route"] == "ollama_native"
    assert effective["settings"]["temperature"] == 0.15


def test_native_evidence_request_is_unchanged_without_settings(monkeypatch):
    requests: list = []
    response = _evidence_call(monkeypatch, requests, None)
    assert response.status_code == 200, response.text
    wire = requests[-1]
    assert "think" not in wire
    assert wire["options"] == {"num_ctx": 8192, "num_predict": 128}


@pytest.mark.parametrize(
    "settings,field",
    [({"num_ctx": 16384}, "num_ctx"), ({"max_tokens": 129}, "max_tokens")],
)
def test_capacity_owned_settings_are_rejected_with_no_provider_call(
    monkeypatch, settings, field
):
    requests: list = []
    response = _evidence_call(monkeypatch, requests, settings)
    assert response.status_code == 422
    assert response.json()["field"] == field
    assert requests == []



# ---------------------------------------- issue #502: enforced vs configured values


def _capacity_call(model, settings=None):
    return client.post(
        f"/generate?model={model}",
        json={
            "query": "q",
            "context": "c",
            **({"settings": settings} if settings is not None else {}),
        },
        headers={"X-RAG-Capacity": "compatibility", "X-RAG-Output-Reserve": "2048"},
    )


def test_unprofiled_primary_enforces_no_window_and_no_output_limit(
    monkeypatch, provider
):
    """The reserve header is an intent: with no capacity profile nothing is
    sent, and the record says so."""
    _registry(monkeypatch, CONFIG)
    body = _capacity_call("main").json()
    assert body["capacity"]["method"] == "unknown_legacy_primary"
    assert body["effective"]["enforced"] == {}
    sent = provider["calls"][-1]
    assert "num_ctx" not in sent and "max_tokens" not in sent


def test_a_user_output_limit_is_reported_as_enforced(monkeypatch, provider):
    _registry(monkeypatch, CONFIG)
    body = _capacity_call("main", {"max_tokens": 100}).json()
    assert body["effective"]["enforced"] == {"max_tokens": 100}
    assert provider["calls"][-1]["max_tokens"] == 100


def test_native_evidence_path_reports_the_window_and_reserve_it_sent(monkeypatch):
    requests: list = []
    response = _evidence_call(monkeypatch, requests, None)
    assert response.json()["effective"]["enforced"] == {
        "num_ctx": 8192,
        "max_tokens": 128,
    }
    assert requests[-1]["options"] == {"num_ctx": 8192, "num_predict": 128}


def test_native_evidence_path_reports_a_user_limit_over_the_reserve(monkeypatch):
    requests: list = []
    response = _evidence_call(monkeypatch, requests, {"max_tokens": 64})
    assert response.json()["effective"]["enforced"]["max_tokens"] == 64


def test_profile_admission_options_are_reported_as_enforced():
    from src.core.llm_client import _enforced_values
    from src.core.model_registry import ResolvedModel

    candidate = ResolvedModel(
        alias=None, model="ollama/m", api_base="http://h", timeout=1
    )
    options = {"num_ctx": 4096, "max_tokens": 2048}
    assert _enforced_values(options, None, candidate) == options
    from src.core.generation_settings import GenerationSettings

    explicit = GenerationSettings(max_tokens=10)
    assert _enforced_values(options, explicit, candidate) == {
        "num_ctx": 4096,
        "max_tokens": 10,
    }
    assert _enforced_values({}, GenerationSettings(temperature=0.2), candidate) == {}
