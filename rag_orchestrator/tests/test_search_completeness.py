"""
#176 / #621: a filtered vector search that could not be checked exactly must
not look, to anything downstream, like a search that finished and matched
nothing.

The vector service reports ``search_status``. These tests follow it through
both query paths, the evidence envelope and the internal evidence search.
"""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

import src.core.simple_service as simple_service
from rag_orchestrator.src.retrieval import codebase_utils
from src.core import envelope, execution_policy, service
from src.api.v1.main import app
from src.retrieval.codebase_queries import CodebaseGraph

pytestmark = pytest.mark.unit

GEN = "00000000-0000-0000-0000-000000000001"
FINISHED = ["full", "underfill_confirmed", "underfill_recovered"]
UNFINISHED = ["fallback_timeout", "fallback_error"]


def _fake_services(monkeypatch, statuses):
    """Every vector search returns no rows and the next status in ``statuses``."""
    remaining = list(statuses)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/vectors/search":
            status = remaining.pop(0) if len(remaining) > 1 else remaining[0]
            body: dict = {"results": []}
            if status is not None:
                body["search_status"] = status
            return httpx.Response(200, json=body)
        if path.endswith("/generation"):
            return httpx.Response(
                200, json={"ingestion_id": GEN, "generation_status": "ready"}
            )
        if path == "/generate":
            return httpx.Response(200, json={"response": "ok", "model": "fake"})
        if path.startswith("/v1/graph/repos/"):
            return httpx.Response(200, json={"nodes": []})
        return httpx.Response(404)

    real_async_client = httpx.AsyncClient

    def patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched_client)
    monkeypatch.setattr(simple_service, "get_embedder", lambda **kwargs: object())
    monkeypatch.setattr(simple_service, "embed_query", lambda q, e: [0.0] * 8)
    monkeypatch.setattr(
        codebase_utils, "get_cached_graph", lambda repo_id: CodebaseGraph()
    )


def _simple(monkeypatch, status):
    _fake_services(monkeypatch, [status])
    response = TestClient(app).post("/v1/rag/simple", json={"query": "q"})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("status", UNFINISHED)
def test_simple_rag_says_an_empty_result_was_not_checked(monkeypatch, status):
    body = _simple(monkeypatch, status)
    assert body["sources"] == []
    assert body["search_status"] == status
    assert body["search_incomplete"] is True


@pytest.mark.parametrize("status", FINISHED)
def test_simple_rag_reports_a_finished_empty_search(monkeypatch, status):
    body = _simple(monkeypatch, status)
    assert body["sources"] == []
    assert body["search_status"] == status
    assert body["search_incomplete"] is False


def test_simple_rag_does_not_invent_a_status(monkeypatch):
    """A vector service that reports no status is not reported as checked."""
    body = _simple(monkeypatch, None)
    assert body["search_status"] is None
    assert body["search_incomplete"] is False


def _plan(monkeypatch, statuses):
    _fake_services(monkeypatch, statuses)
    _, plan = asyncio.run(
        service.hybrid_retrieve(
            query="q", repo_id="repo-x", query_embedding=[0.0] * 8, top_k=5
        )
    )
    return plan


@pytest.mark.parametrize("status", UNFINISHED)
def test_code_retrieval_keeps_a_timeout_from_the_first_search(monkeypatch, status):
    """The source_type-relaxed retry finishing does not erase the first failure."""
    plan = _plan(monkeypatch, [status, "underfill_confirmed"])
    assert plan["search_status"] == status
    assert plan["search_incomplete"] is True


def test_code_retrieval_reports_a_timeout_from_the_retry(monkeypatch):
    plan = _plan(monkeypatch, ["underfill_confirmed", "fallback_timeout"])
    assert plan["search_status"] == "fallback_timeout"
    assert plan["search_incomplete"] is True


def test_code_retrieval_reports_a_finished_empty_search(monkeypatch):
    plan = _plan(monkeypatch, ["underfill_confirmed", "underfill_confirmed"])
    assert plan["search_status"] == "underfill_confirmed"
    assert plan["search_incomplete"] is False


def test_envelope_separates_unfinished_from_finished():
    finished = envelope.rag_coverage(
        {"generation_id": GEN, "search_incomplete": False}
    )
    assert finished == ("partial", [envelope.RAG_LIMITATION])
    coverage, notes = envelope.rag_coverage(
        {
            "generation_id": GEN,
            "search_incomplete": True,
            "search_status": "fallback_timeout",
        }
    )
    assert coverage == "unknown"
    assert any(
        "did not finish (fallback_timeout)" in n and "empty result" in n
        for n in notes
    )


@pytest.mark.parametrize("incomplete", [True, False])
def test_internal_evidence_search_carries_the_marker(monkeypatch, incomplete):
    status = "fallback_timeout" if incomplete else "underfill_confirmed"

    async def verified(*args):
        return None

    async def evidence(query, repo, trace_id):
        class Assembled:
            chunks: list = []

        plan = {
            "generation_id": GEN,
            "trace_id": trace_id,
            "final_context_manifest": [],
            "search_status": status,
            "search_incomplete": incomplete,
        }
        return (Assembled(), plan, False, None, [])

    monkeypatch.setattr(service, "_verify_generation", verified)
    monkeypatch.setattr(service, "prepare_rag_evidence", evidence)
    request = execution_policy.Request(
        question="q",
        repo_id=GEN,
        generation_id=GEN,
        family="execution_trace",
        maximum_strategy="retrieval",
    )
    result = asyncio.run(
        execution_policy.dispatch(
            request, execution_policy.Search(tool="search_evidence", query="q")
        )
    )
    assert result["passages"] == []
    assert result.get("search_incomplete") == (status if incomplete else None)
