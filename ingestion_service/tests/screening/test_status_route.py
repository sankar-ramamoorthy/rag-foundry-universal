"""#548 (spec 026 FR-014, FR-015): the ingestion status carries the record."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.api.v1 import ingest
from src.core.screening import record

pytestmark = pytest.mark.unit


def _status(monkeypatch, **row):
    stored = SimpleNamespace(
        ingestion_id=uuid4(), status="completed", source_type="file",
        screening_record=None, ingestion_metadata={},
    )
    stored.__dict__.update(row)

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def query(self, model):
            return self

        def filter_by(self, **_):
            return self

        def first(self):
            return stored

    monkeypatch.setattr(ingest, "SessionLocal", Session)
    return ingest.ingest_status(str(stored.ingestion_id))


def test_an_unscreened_ingestion_has_no_record(monkeypatch):
    response = _status(monkeypatch)
    assert response.screening is None and response.reason is None


def test_a_refused_document_gives_its_reason(monkeypatch):
    response = _status(
        monkeypatch,
        status="failed",
        screening_record=record.document("credential_detected"),
    )
    assert response.reason == "credential_detected"
    assert response.screening.withheld == {"credential_detected": 1}


def test_a_screening_fault_gives_its_reason(monkeypatch):
    response = _status(
        monkeypatch, status="failed", screening_record=record.failed()
    )
    assert response.reason == "screening_failed"


def test_a_repository_with_exclusions_has_no_reason(monkeypatch):
    response = _status(
        monkeypatch,
        source_type="repo",
        screening_record=record.document("credential_detected"),
    )
    assert response.reason is None


def test_client_metadata_cannot_claim_a_refusal_or_a_screening(monkeypatch):
    response = _status(
        monkeypatch,
        status="failed",
        ingestion_metadata={
            "error": "credential_detected",
            "screening_record": record.document(),
        },
    )
    assert response.screening is None and response.reason is None
