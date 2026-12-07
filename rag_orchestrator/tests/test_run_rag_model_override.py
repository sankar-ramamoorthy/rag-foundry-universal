# rag_orchestrator/tests/test_run_rag_model_override.py
"""
Issue TBD: direct run_rag() callers (e.g. a model-comparison eval harness)
must be able to pass an arbitrary raw LiteLLM model string straight through
to llm_service's /generate call, unchanged by any alias/slot logic in the
orchestrator layer -- the same guarantee HTTP callers already get via
RAGQuery.model.

This isolates just the LLM-call boundary in run_rag() by faking out every
retrieval-pipeline dependency it calls before reaching /generate, then
asserts on the outgoing request via httpx.MockTransport (same pattern as
test_repo_scoping.py / test_models_passthrough.py).
"""
import httpx
import pytest

import src.core.service as service

pytestmark = pytest.mark.unit


def _patch_retrieval_pipeline(monkeypatch):
    """Fake every run_rag() dependency up to (not including) the /generate
    call, so only the model passthrough is under test."""

    async def fake_resolve_repo_id_http(repo_id):
        return repo_id or "repo-x"

    monkeypatch.setattr(service, "resolve_repo_id_http", fake_resolve_repo_id_http)
    monkeypatch.setattr(service, "get_embedder", lambda **kwargs: object())
    monkeypatch.setattr(service, "embed_query", lambda query, embedder: [0.0] * 8)

    async def fake_hybrid_retrieve(*args, **kwargs):
        return {}, {
            "seed_document_ids": [],
            "expanded_document_ids": [],
            "expansion_metadata": {},
        }

    monkeypatch.setattr(service, "hybrid_retrieve", fake_hybrid_retrieve)
    monkeypatch.setattr(service, "execute_retrieval_plan", lambda **kwargs: {})
    monkeypatch.setattr(service, "prepare_chunks_for_agent", lambda *a, **k: [])
    monkeypatch.setattr(service, "build_final_context_manifest", lambda *a, **k: [])
    monkeypatch.setattr(service, "build_sources", lambda *a, **k: [])


def _run_rag_capturing_generate_request(monkeypatch, **run_rag_kwargs):
    """Runs run_rag() with the retrieval pipeline faked out, capturing the
    single httpx request made to llm_service's /generate endpoint."""
    _patch_retrieval_pipeline(monkeypatch)

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/generate"
        captured["request"] = request
        return httpx.Response(
            200,
            json={
                "response": "ok",
                "model": run_rag_kwargs.get("model") or "ollama/phi4-mini:latest",
            },
        )

    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_client)

    import asyncio

    result = asyncio.run(service.run_rag(query="what does main do?", **run_rag_kwargs))
    return result, captured["request"]


@pytest.mark.parametrize(
    "raw_model",
    [
        "groq/openai/gpt-oss-120b",
        "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free",
    ],
)
def test_run_rag_forwards_raw_model_string_unchanged(monkeypatch, raw_model):
    """A direct Python caller passing a raw provider/model string (not a
    named alias) must have it reach /generate byte-for-byte -- no
    orchestrator-side aliasing, slot lookup, or rewriting."""
    result, request = _run_rag_capturing_generate_request(
        monkeypatch, repo_id="repo-x", model=raw_model
    )

    assert request.url.params["model"] == raw_model
    assert result.model_used == raw_model


def test_run_rag_omits_model_param_when_not_given(monkeypatch):
    """Implicit-default behavior must stay unchanged: no model kwarg means
    no `model` query param at all, so llm_service falls back to its own
    default slot -- a future change must not start forcing a slot here."""
    _, request = _run_rag_capturing_generate_request(monkeypatch, repo_id="repo-x")

    assert "model" not in request.url.params


def test_run_rag_forwards_provider_alongside_model(monkeypatch):
    """provider and model are independent passthrough params -- both must
    reach /generate together, unmodified."""
    _, request = _run_rag_capturing_generate_request(
        monkeypatch,
        repo_id="repo-x",
        provider="groq",
        model="groq/openai/gpt-oss-120b",
    )

    assert request.url.params["provider"] == "groq"
    assert request.url.params["model"] == "groq/openai/gpt-oss-120b"


def test_run_rag_sends_trace_correlation_headers(monkeypatch):
    """Issue #344: /generate carries the request's trace_id and repo_id as
    headers so llm_service's opt-in provider capture can be joined to the
    retrieval plan; the JSON body stays exactly {context, query}."""
    result, request = _run_rag_capturing_generate_request(
        monkeypatch, repo_id="repo-x"
    )

    assert request.headers["X-Trace-Id"] == result.trace_id
    assert request.headers["X-Repo-Id"] == "repo-x"
    assert request.headers["X-RAG-Capacity"] == "compatibility"
    assert request.headers["X-RAG-Output-Reserve"] == "2048"
    import json

    assert set(json.loads(request.content)) == {"context", "query"}


def test_run_rag_forwards_generation_settings_in_the_body(monkeypatch):
    """Issue #489: explicit settings reach /generate unchanged; without them
    the body stays exactly {context, query} (previous test)."""
    import json

    _, request = _run_rag_capturing_generate_request(
        monkeypatch,
        repo_id="repo-x",
        generation_settings={"temperature": 0.2, "reasoning": "off"},
    )
    body = json.loads(request.content)
    assert body["settings"] == {"temperature": 0.2, "reasoning": "off"}
    assert set(body) == {"context", "query", "settings"}


def test_run_rag_surfaces_the_effective_record(monkeypatch):
    result, _ = _run_rag_capturing_generate_request(
        monkeypatch, repo_id="repo-x", generation_settings={"seed": 3}
    )
    # the stubbed llm_service reply has no `effective`; absent stays None
    assert result.effective is None


def test_run_rag_sends_no_capture_header_by_default(monkeypatch):
    """Issue #492: per-request capture is one header, absent unless asked."""
    _, request = _run_rag_capturing_generate_request(monkeypatch, repo_id="repo-x")
    assert "X-LLM-Capture" not in request.headers


def test_run_rag_asks_llm_service_to_capture_when_requested(monkeypatch):
    _, request = _run_rag_capturing_generate_request(
        monkeypatch, repo_id="repo-x", capture=True
    )
    assert request.headers["X-LLM-Capture"] == "true"


def _budget(**over):
    return {
        "policy": "compatibility_v1",
        "requested_evidence_bytes": 4096,
        "effective_evidence_bytes": 4096,
        "delivered_evidence_bytes": 3900,
        **over,
    }


def test_unverified_admission_does_not_invent_a_window_or_a_limit():
    """Issue #502: Auto on an unprofiled primary measured no window and sent
    no output limit; the configured reserve is not an enforced one."""
    from src.core.service import _effective_with_capacity

    result = {
        "effective": {"model": "m", "enforced": {}},
        "capacity": {"method": "unknown_legacy_primary", "skipped_candidates": []},
    }
    effective = _effective_with_capacity(result, _budget(), 7, 2048)
    capacity = effective["capacity"]
    assert capacity["admission"] == "unverified"
    assert capacity["window"] == {"tokens": None, "basis": "unknown", "enforced": False}
    assert capacity["output"] == {
        "reserve_tokens_configured": 2048,
        "limit_enforced": None,
    }
    assert capacity["evidence"] == {
        "policy": "compatibility_v1",
        "requested_bytes": 4096,
        "budget_bytes": 4096,
        "delivered_bytes": 3900,
        "delivered_passages": 7,
    }
    assert "enforced" not in effective


def test_profiled_admission_reports_what_was_enforced():
    from src.core.service import _effective_with_capacity

    result = {
        "effective": {"model": "m", "enforced": {"num_ctx": 4096, "max_tokens": 2048}},
        "capacity": {
            "method": "ollama_utf8_upper_bound",
            "window_tokens": 4096,
            "output_reserve_tokens": 2048,
            "digest": "not-for-the-ui",
            "skipped_candidates": [{"model": "a", "reason": "too small"}],
        },
    }
    capacity = _effective_with_capacity(result, _budget(), 5, 2048)["capacity"]
    assert capacity["admission"] == "profile"
    assert capacity["window"] == {"tokens": 4096, "basis": "profile", "enforced": True}
    assert capacity["output"]["limit_enforced"] == 2048
    assert capacity["skipped_candidates"] == [{"model": "a", "reason": "too small"}]
    assert "digest" not in str(capacity)


def test_native_runner_admission_is_measured_from_the_runner():
    from src.core.service import _effective_with_capacity

    result = {
        "effective": {"enforced": {"num_ctx": 8192, "max_tokens": 64}},
        "capacity": {"method": "ollama_rendered_utf8", "window_tokens": 8192},
    }
    capacity = _effective_with_capacity(result, _budget(), 3, 2048)["capacity"]
    assert capacity["admission"] == "runner"
    assert capacity["window"]["basis"] == "runner"
    assert capacity["output"]["limit_enforced"] == 64


def test_a_user_output_limit_is_enforced_even_without_admission():
    from src.core.service import _effective_with_capacity

    result = {
        "effective": {"enforced": {"max_tokens": 100}},
        "capacity": {"method": "unknown_legacy_primary"},
    }
    capacity = _effective_with_capacity(result, _budget(), 7, 2048)["capacity"]
    assert capacity["output"] == {
        "reserve_tokens_configured": 2048,
        "limit_enforced": 100,
    }
    assert capacity["window"]["enforced"] is False


def test_no_capacity_request_gives_no_capacity_record():
    from src.core.service import _effective_with_capacity

    assert _effective_with_capacity(
        {"effective": {"model": "m"}}, _budget(), 7, 2048
    ) == {"model": "m"}
    assert _effective_with_capacity({}, _budget(), 7, 2048) is None
