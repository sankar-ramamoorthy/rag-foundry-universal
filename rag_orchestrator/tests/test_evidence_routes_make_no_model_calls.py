# rag_orchestrator/tests/test_evidence_routes_make_no_model_calls.py
"""
Spec 023 AC-34 / FR-046: the four evidence routes the investigation gate
allows -- orient, source/files, source/read and locate -- must not cause a
generation, embedding, summarization or chat request, directly or through
anything they call.

Every outbound HTTP request the app makes is recorded by a mock transport, and
real sockets are made to fail, so a call to the model service, the vector
store, Ollama or any embedder either appears in the record or raises. The
record may name only the ingestion service. No network, database or model.
"""

import hashlib
import socket
from urllib.parse import urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app
from src.core import evidence_pass
from src.core.config import get_settings

pytestmark = pytest.mark.unit

REPO = "00000000-0000-4000-8000-000000000001"
GEN = "00000000-0000-4000-8000-000000000002"
SHA = "b" * 40
SOURCE = "def a():\n    pass\n"

MODEL_WORDS = ("generate", "embed", "summar", "chat", "completion", "/models")


def _ingestion(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if path.endswith("/generation"):
        return httpx.Response(
            200, json={"ingestion_id": GEN, "generation_status": "ready"}
        )
    if path.endswith("/orient"):
        return httpx.Response(
            200,
            json={
                "repo_id": REPO,
                "ingestion_id": GEN,
                "generation_status": "ready",
                "commit_sha": SHA,
                "languages": {"python": 1},
                "file_counts": {"indexed": 1, "non_indexed": 0, "total": 1},
                "manifests": [],
                "services": [],
                "test_dirs": [],
                "docs_dirs": [],
                "heuristic_fields": [],
                "gaps": [],
                "computed_at": None,
            },
        )
    if path.endswith("/source/files"):
        return httpx.Response(
            200,
            json={
                "repo_id": REPO,
                "generation_id": GEN,
                "commit_sha": SHA,
                "files": [
                    {
                        "path": "pkg/mod.py",
                        "canonical_id": "pkg/mod.py",
                        "document_id": "doc-0",
                        "doc_type": "python source",
                        "source_status": "available",
                    }
                ],
                "next_cursor": None,
            },
        )
    if path.endswith("/source/read"):
        return httpx.Response(
            200,
            json={
                "repo_id": REPO,
                "generation_id": GEN,
                "commit_sha": SHA,
                "path": params.get("path", "pkg/mod.py"),
                "canonical_id": "pkg/mod.py",
                "document_id": "doc-0",
                "doc_type": "python source",
                "representation": "stored_source",
                "start_line": 1,
                "end_line": 2,
                "complete_file": True,
                "next_start_line": None,
                "text": SOURCE,
                "returned_text_sha256": hashlib.sha256(SOURCE.encode()).hexdigest(),
                "text_sha256": None,
                "total_lines": 2,
            },
        )
    return httpx.Response(404, json={})


@pytest.fixture
def outbound(monkeypatch):
    """Record every outbound request; forbid any real connection."""
    calls: list[httpx.Request] = []

    def backend(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return _ingestion(request)

    real = httpx.AsyncClient

    def patched(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(backend)
        return real(*args, **kwargs)

    real_connect = socket.socket.connect

    def guarded_connect(self, address, *args, **kwargs):
        # The event loop's own self-pipe is a loopback socket; anything else is
        # a call that escaped the mock.
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"an unmocked network connection to {host}")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    return calls


def _hosts(calls):
    return {urlparse(str(c.url)).hostname for c in calls}


def _ingestion_host() -> str | None:
    return urlparse(get_settings().INGESTION_SERVICE_URL).hostname


def _is_model_call(request: httpx.Request) -> bool:
    settings = get_settings()
    host = urlparse(str(request.url)).hostname
    forbidden_hosts = {
        urlparse(settings.LLM_SERVICE_URL).hostname,
        urlparse(settings.VECTOR_STORE_URL).hostname,
        urlparse(settings.OLLAMA_BASE_URL).hostname,
    }
    path = request.url.path.lower()
    return host in forbidden_hosts or any(w in path for w in MODEL_WORDS)


EVIDENCE_ROUTES = [
    ("orient", f"/v1/repos/{REPO}/orient", {}),
    ("source_files", f"/v1/repos/{REPO}/source/files", {"pattern": "**/*.py"}),
    (
        "source_read",
        f"/v1/repos/{REPO}/source/read",
        {"path": "pkg/mod.py", "generation_id": GEN},
    ),
    ("locate", f"/v1/repos/{REPO}/locate", {"query": "pkg/mod.py"}),
]


def test_the_detector_would_catch_a_model_call():
    """Negative control: the classifier below does flag the calls it exists to
    forbid, so an empty finding means something."""
    settings = get_settings()
    for url in (
        f"{settings.LLM_SERVICE_URL}/generate",
        f"{settings.LLM_SERVICE_URL}/v1/summarize/x",
        f"{settings.LLM_SERVICE_URL}/v1/chat/completions",
        f"{settings.VECTOR_STORE_URL}/v1/vectors/search",
        f"{settings.OLLAMA_BASE_URL}/api/embeddings",
    ):
        assert _is_model_call(httpx.Request("POST", url)), url
    ok = httpx.Request("GET", f"{settings.INGESTION_SERVICE_URL}/v1/repos/x/orient")
    assert not _is_model_call(ok)


@pytest.mark.parametrize("name,path,params", EVIDENCE_ROUTES)
def test_evidence_route_makes_no_model_call(outbound, name, path, params):
    response = TestClient(app).get(path, params=params)

    assert response.status_code == 200, (name, response.text[:200])
    assert outbound, f"{name} made no request at all; the test would prove nothing"
    assert _hosts(outbound) == {_ingestion_host()}, (name, _hosts(outbound))
    assert not [str(c.url) for c in outbound if _is_model_call(c)], name
    assert {c.method for c in outbound} == {"GET"}, name


@pytest.mark.parametrize("name,path,params", EVIDENCE_ROUTES)
def test_pass_route_makes_no_model_call(outbound, monkeypatch, name, path, params):
    """Spec 030: the routes the gate forwards to with no repository list."""
    monkeypatch.setenv("INVESTIGATE_RUN_SECRET", "synthetic")
    get_settings.cache_clear()
    headers = {evidence_pass.HEADER: evidence_pass.create("synthetic", REPO, GEN)}
    path = path.replace("/v1/repos/", "/v1/investigation-evidence/repos/")
    try:
        response = TestClient(app).get(path, params=params, headers=headers)
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200, (name, response.text[:200])
    assert _hosts(outbound) == {_ingestion_host()}, (name, _hosts(outbound))
    assert not [str(c.url) for c in outbound if _is_model_call(c)], name
    assert {c.method for c in outbound} == {"GET"}, name
