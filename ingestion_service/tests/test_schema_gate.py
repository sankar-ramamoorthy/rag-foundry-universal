"""#191: the ingestion service starts only on the schema it was built for."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from shared import schema_version
from src.api.v1 import main

pytestmark = pytest.mark.unit


@pytest.fixture
def startup(monkeypatch):
    """Everything startup does after the gate, replaced and observable."""
    reconcile = MagicMock()
    monkeypatch.setattr(main, "get_engine", MagicMock())
    monkeypatch.setattr(main, "reconcile_ingestions", reconcile)
    monkeypatch.setattr(main.workspace, "activate", MagicMock())
    monkeypatch.setattr(main, "recovery_loop", lambda stop: None)
    return reconcile


def database_at(monkeypatch, revision):
    monkeypatch.setattr(schema_version, "database_head", lambda engine: revision)


@pytest.mark.parametrize("revision", [None, "20261202_occurrence_blocks", "99_newer"])
def test_refuses_to_start_and_writes_nothing(monkeypatch, startup, revision):
    database_at(monkeypatch, revision)
    with pytest.raises(schema_version.SchemaMismatch):
        with TestClient(main.app):
            pass
    startup.assert_not_called()


def test_starts_on_the_matching_schema(monkeypatch, startup):
    database_at(monkeypatch, schema_version.expected_head())
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
    startup.assert_called_once()
