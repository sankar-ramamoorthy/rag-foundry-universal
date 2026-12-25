"""Spec 030 (#551): the per-run evidence pass and the routes that require it.
Mocked ingestion service; no network, database or model."""

import asyncio
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.v1.main import app
from src.core import evidence_pass
from src.core.config import get_settings
from src.core.investigation import sign_run
from src.core.investigation_http import HttpInvestigationBackend
from src.core.investigation_options import RuntimeCapabilities

pytestmark = pytest.mark.unit

SECRET = "synthetic-run-secret"
REPO = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000009"
GEN = "00000000-0000-4000-8000-000000000002"
NEW_GEN = "00000000-0000-4000-8000-000000000003"
BASE = f"/v1/investigation-evidence/repos/{REPO}"
READS = [
    "/orient",
    "/source/files",
    "/source/read?path=a.py",
    "/locate?query=a.py&include_definitions=false",
]


class Ingestion:
    def __init__(self):
        self.generation = {"ingestion_id": GEN, "generation_status": "ready"}
        self.orient_generation = GEN
        self.reads: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        assert evidence_pass.HEADER.lower() not in request.headers
        if path.endswith("/generation"):
            return httpx.Response(200, json=self.generation)
        self.reads.append((path, dict(request.url.params)))
        if path.endswith("/orient"):
            return httpx.Response(200, json={"ingestion_id": self.orient_generation})
        body = {"generation_id": GEN, "commit_sha": None}
        if path.endswith("/files"):
            return httpx.Response(200, json={**body, "files": [], "next_cursor": None})
        digest = "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"
        return httpx.Response(
            200, json={**body, "text": "a", "returned_text_sha256": digest}
        )


@pytest.fixture
def ingestion(monkeypatch):
    fake = Ingestion()
    real = httpx.AsyncClient

    def client(*args, **kwargs):
        kwargs.setdefault("transport", httpx.MockTransport(fake))
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setenv("INVESTIGATE_RUN_SECRET", SECRET)
    get_settings.cache_clear()
    yield fake
    get_settings.cache_clear()


def get(path, token=None):
    headers = {evidence_pass.HEADER: token} if token is not None else {}
    return TestClient(app).get(BASE + path, headers=headers)


def good():
    return evidence_pass.create(SECRET, REPO, GEN)


@pytest.mark.parametrize("path", READS)
def test_each_read_is_served_with_the_right_pass_at_its_generation(ingestion, path):
    response = get(path, good())
    assert response.status_code == 200, response.text
    if path != "/orient":
        assert ingestion.reads[-1][1]["generation_id"] == GEN


def _tampered():
    payload, mac = good().split(".")
    return f"{payload}.{mac[:-2]}{'AA' if mac[-2:] != 'AA' else 'BB'}"


@pytest.mark.parametrize("path", READS)
@pytest.mark.parametrize(
    "token",
    [
        lambda: None,
        lambda: "",
        lambda: "junk",
        _tampered,
        lambda: evidence_pass.create("another-secret", REPO, GEN),
        lambda: evidence_pass.create(SECRET, OTHER, GEN),
        lambda: sign_run(SECRET, REPO, GEN, "upstream"),
    ],
    ids=["none", "empty", "junk", "tampered", "secret", "repository", "run-id"],
)
def test_each_read_is_refused_without_a_genuine_pass(ingestion, path, token):
    response = get(path, token())
    assert response.status_code == 403
    assert response.json() == {
        "error_code": "EVIDENCE_PASS_REFUSED",
        "message": "evidence pass refused",
    }
    assert ingestion.reads == []


def test_the_pass_expires(ingestion, monkeypatch):
    now = 1_000_000.0
    monkeypatch.setattr(evidence_pass.time, "time", lambda: now)
    token = good()
    now += evidence_pass.LIFETIME_SECONDS - 1
    assert get("/source/files", token).status_code == 200
    now += 1
    assert get("/source/files", token).status_code == 403


@pytest.mark.parametrize(
    "query",
    [f"generation_id={NEW_GEN}", f"generation_id={NEW_GEN}&generation_id={GEN}"],
)
def test_another_requested_generation_is_refused(ingestion, query):
    assert get(f"/source/files?{query}", good()).status_code == 403
    assert ingestion.reads == []


@pytest.mark.parametrize("path", READS)
@pytest.mark.parametrize(
    "generation,status,code",
    [
        (
            {"ingestion_id": NEW_GEN, "generation_status": "ready"},
            409,
            "GENERATION_MISMATCH",
        ),
        ({"generation_status": "unknown"}, 404, "GENERATION_UNAVAILABLE"),
        ({"generation_status": "building"}, 404, "GENERATION_UNAVAILABLE"),
        ({"generation_status": "failed"}, 404, "GENERATION_UNAVAILABLE"),
    ],
    ids=["re-ingested", "deleted", "building", "failed"],
)
def test_a_held_pass_stops_working_when_the_generation_is_gone(
    ingestion, path, generation, status, code
):
    token = good()
    ingestion.generation = generation
    response = get(path, token)
    assert (response.status_code, response.json()["error_code"]) == (status, code)
    assert ingestion.reads == []


def test_orient_of_another_generation_is_withheld(ingestion):
    ingestion.orient_generation = NEW_GEN
    response = get("/orient", good())
    assert response.json()["error_code"] == "GENERATION_MISMATCH"


def _submit(monkeypatch, handler):
    monkeypatch.setenv("INVESTIGATE_RUN_SECRET", SECRET)
    get_settings.cache_clear()
    backend = HttpInvestigationBackend(
        "http://runtime", "t", "conn/model", transport=httpx.MockTransport(handler)
    )
    try:
        return asyncio.run(backend.submit(REPO, GEN, "where?"))
    finally:
        get_settings.cache_clear()


def test_submission_sends_the_pass_in_a_header_only(monkeypatch, caplog):
    seen = {}

    def handler(request):
        seen["pass"] = request.headers[evidence_pass.HEADER]
        seen["body"] = request.content.decode()
        return httpx.Response(202, json={"run_id": OTHER})

    with caplog.at_level(logging.DEBUG):
        run_id = _submit(monkeypatch, handler)
    assert evidence_pass.verify(SECRET, seen["pass"]) == (REPO, GEN)
    assert seen["pass"] not in seen["body"] + run_id + caplog.text
    assert "evidence_pass" not in json.loads(seen["body"])


def test_a_refused_read_does_not_log_the_pass(ingestion, caplog):
    token = evidence_pass.create(SECRET, OTHER, GEN)
    with caplog.at_level(logging.DEBUG):
        response = get("/source/files", token)
    assert token not in caplog.text + response.text


def _capabilities(version, **members):
    return {"contract_version": version, "llm_endpoints": {}, **members}


@pytest.mark.parametrize(
    "body",
    [
        _capabilities("0.12.0-draft", permitted_repo_ids=[REPO]),
        _capabilities("0.13.0-draft", permitted_repo_ids=[REPO]),
        _capabilities("0.13.0-draft", features={"evidence_pass": True}),
    ],
)
def test_accepted_capabilities(body):
    RuntimeCapabilities.model_validate(body)


@pytest.mark.parametrize(
    "body",
    [
        _capabilities("0.12.0-draft"),
        _capabilities("0.12.0-draft", features={"evidence_pass": True}),
        _capabilities("0.13.0-draft"),
        _capabilities("0.13.0-draft", features={"evidence_pass": "yes"}),
        _capabilities("0.13.0-draft", permitted_repo_ids=None),
        _capabilities("0.13.0-draft", permitted_repo_ids=[]),
        _capabilities("0.14.0-draft", permitted_repo_ids=[REPO]),
    ],
)
def test_refused_capabilities(body):
    with pytest.raises(ValueError):
        RuntimeCapabilities.model_validate(body)
