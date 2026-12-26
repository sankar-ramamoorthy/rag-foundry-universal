"""#548 (spec 026 FR-015): the screening record of a generation is readable."""

import uuid

import pytest
from fastapi.testclient import TestClient
from src.api.v1 import product_routes
from src.api.v1.main import app

pytestmark = pytest.mark.unit

REPO = str(uuid.uuid4())
GENERATION = str(uuid.uuid4())
RECORD = {
    "policy_version": "1",
    "implementation_version": "1",
    "status": "completed_with_exclusions",
    "eligible": 4,
    "screened": 4,
    "withheld": {"credential_detected": 1},
    "not_eligible": {"not_text": 2},
    "reused": 0,
}


def _get(monkeypatch, body, repo=REPO, generation=GENERATION):
    async def ingestion(path):
        assert path == f"/v1/repos/{repo}/screening"
        return body

    monkeypatch.setattr(product_routes, "_ingestion_json", ingestion)
    return TestClient(app).get(
        f"/v1/product/repos/{repo}/screening",
        params={"generation_id": generation},
    )


def _ready(record):
    return {
        "generation_status": "ready",
        "ingestion_id": GENERATION,
        "record": record,
    }


def test_a_screened_generation_returns_its_record(monkeypatch):
    response = _get(monkeypatch, _ready(RECORD))
    assert response.status_code == 200
    assert response.json() == {
        "repo_id": REPO,
        "generation_id": GENERATION,
        "screened": True,
        "record": RECORD,
    }


def test_no_record_means_not_screened(monkeypatch):
    body = _get(monkeypatch, _ready(None)).json()
    assert body["screened"] is False and body["record"] is None


@pytest.mark.parametrize("status", ["building", "failed", "unknown"])
def test_without_a_ready_generation_nothing_is_reported(monkeypatch, status):
    response = _get(
        monkeypatch,
        {"generation_status": status, "ingestion_id": None, "record": None},
    )
    assert response.status_code == 503
    assert response.json()["error"]["details"] == {"generation_status": status}


def test_another_generation_is_stale(monkeypatch):
    other = str(uuid.uuid4())
    response = _get(monkeypatch, _ready(RECORD), generation=other)
    assert response.status_code == 409
    assert response.json()["error"]["details"] == {
        "current_generation_id": GENERATION
    }


def test_a_malformed_repository_id_is_refused(monkeypatch):
    assert _get(monkeypatch, _ready(None), repo="nope").status_code == 400
