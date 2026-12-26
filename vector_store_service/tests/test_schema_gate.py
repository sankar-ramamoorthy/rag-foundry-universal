"""#191: the vector store starts only on the schema it was built for."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from shared import schema_version
from src.api.v1 import main

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    url = "postgresql://user:password@localhost:1/none"  # never connected to
    monkeypatch.setattr(main, "get_settings", lambda: SimpleNamespace(DATABASE_URL=url))


def database_at(monkeypatch, revision):
    monkeypatch.setattr(schema_version, "database_head", lambda engine: revision)


@pytest.mark.parametrize("revision", [None, "20261202_occurrence_blocks", "99_newer"])
def test_refuses_to_start(monkeypatch, revision):
    database_at(monkeypatch, revision)
    with pytest.raises(schema_version.SchemaMismatch):
        with TestClient(main.app):
            pass


def test_starts_on_the_matching_schema(monkeypatch):
    database_at(monkeypatch, schema_version.expected_head())
    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200
