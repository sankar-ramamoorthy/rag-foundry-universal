"""#176: a filtered search that comes up short is rerun exactly.

These tests drive the store with a scripted database, so they state what the
store does with each answer. The real index behaviour is covered against
PostgreSQL in test_wp_r4_passages.py.
"""
import asyncio
import logging
from unittest.mock import MagicMock, patch

import psycopg
import pytest

from src.api.v1.vectors import (
    VectorSearchRequest,
    search_statistics,
    similarity_search,
)
from src.core.vectorstore import search_stats
from src.core.vectorstore.pgvector_store import PgVectorStore

pytestmark = pytest.mark.unit

CONNECT = "src.core.vectorstore.pgvector_store.psycopg.connect"
FILTER = {"repo_id": "repo-secretish-value", "ingestion_id": "gen-1"}


def _row(chunk_id, score):
    return ([0.1], "gen-1", chunk_id, 0, "test", "text", {}, "mock", "doc", score)


def _connection(rows=None, error=None):
    """One scripted connection: its SELECT returns `rows` or raises `error`."""
    cursor = MagicMock()

    def execute(statement, params=None):
        if error is not None and "ORDER BY" in _text(statement):
            raise error

    cursor.execute.side_effect = execute
    cursor.fetchall.return_value = rows or []
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    context = MagicMock()
    context.__enter__.return_value = conn
    return context, cursor


def _text(statement):
    return statement if isinstance(statement, str) else statement.as_string(None)


def _selects(cursor):
    return [
        (_text(c.args[0]), c.args[1])
        for c in cursor.execute.call_args_list
        if "ORDER BY" in _text(c.args[0])
    ]


def _where(select):
    return " ".join(select.split("WHERE")[1].split("ORDER BY")[0].split())


@pytest.fixture(autouse=True)
def fresh_statistics():
    search_stats.STATS.reset()
    yield
    search_stats.STATS.reset()


def _search(*connections, k=2, metadata_filter=FILTER):
    with patch(CONNECT, side_effect=[c[0] for c in connections]) as connect:
        results = PgVectorStore("mock", 1024).similarity_search(
            [0.1], k, metadata_filter
        )
    return results, connect


def test_full_result_runs_one_query():
    index = _connection([_row("a", 0.9), _row("b", 0.8)])
    results, connect = _search(index)
    assert connect.call_count == 1
    assert results.search_status == "full"
    assert [r.metadata.chunk_id for r in results] == ["a", "b"]


def test_recovered_rows_come_from_the_exact_query():
    index = _connection([])
    exact = _connection([_row("b", 0.8), _row("a", 0.9)])
    results, _ = _search(index, exact)
    assert results.search_status == "underfill_recovered"
    assert [r.metadata.chunk_id for r in results] == ["a", "b"]


def test_legitimate_underfill_is_confirmed():
    index = _connection([_row("a", 0.9)])
    exact = _connection([_row("a", 0.9)])
    results, _ = _search(index, exact)
    assert results.search_status == "underfill_confirmed"
    assert [r.metadata.chunk_id for r in results] == ["a"]


def test_exact_query_keeps_every_filter_and_cannot_use_the_index():
    metadata_filter = {
        "repo_id": "r",
        "ingestion_id": "g",
        "source_type": {"ne": "code"},
        "doc_type": {"in": ["file", "pdf"]},
        "document_tag": "x",
    }
    index, exact = _connection([]), _connection([])
    _search(index, exact, metadata_filter=metadata_filter)
    ((index_sql, index_params),) = _selects(index[1])
    ((exact_sql, exact_params),) = _selects(exact[1])
    assert _where(exact_sql) == _where(index_sql)
    assert exact_params == index_params
    assert ") + 0" in exact_sql and ") + 0" not in index_sql


def test_exact_query_has_a_local_five_second_limit():
    index, exact = _connection([]), _connection([])
    _search(index, exact)
    statements = [_text(c.args[0]) for c in exact[1].execute.call_args_list]
    assert statements[0] == "SET LOCAL statement_timeout = 5000"


@pytest.mark.parametrize(
    "error, status",
    [
        (psycopg.errors.QueryCanceled("canceled"), "fallback_timeout"),
        (psycopg.OperationalError("password=hunter2"), "fallback_error"),
    ],
)
def test_failed_fallback_keeps_index_rows_and_says_so(error, status, caplog):
    index = _connection([_row("a", 0.9)])
    exact = _connection(error=error)
    with caplog.at_level(logging.INFO):
        results, _ = _search(index, exact)
    assert results.search_status == status
    assert [r.metadata.chunk_id for r in results] == ["a"]
    assert type(error).__name__ in caplog.text
    assert "hunter2" not in caplog.text


def test_an_unfiltered_search_is_not_rerun():
    index = _connection([])
    results, connect = _search(index, metadata_filter=None)
    assert connect.call_count == 1
    assert results.search_status == "unfiltered"


def test_log_names_filter_keys_never_values(caplog):
    with caplog.at_level(logging.INFO, logger=search_stats.__name__):
        _search(_connection([]), _connection([_row("a", 0.9)]))
    (line,) = [m for m in caplog.messages if m.startswith("search_fallback")]
    assert "outcome=underfill_recovered" in line
    assert "ingestion_id,repo_id" in line
    assert "index_rows=0" in line and "returned_rows=1" in line
    assert "index_ms=" in line and "fallback_ms=" in line
    assert "repo-secretish-value" not in line


def test_statistics_count_frequency_rows_latency_and_timeouts():
    full = [_row("a", 0.9), _row("b", 0.8)]
    _search(_connection(full))
    _search(_connection([]), _connection(full))
    _search(_connection([]), _connection([]))
    _search(
        _connection([]),
        _connection(error=psycopg.errors.QueryCanceled("canceled")),
    )
    _search(_connection([]), metadata_filter=None)

    seen = search_stats.STATS.snapshot()
    assert seen["filtered_searches"] == 4
    assert seen["fallbacks"] == 3
    assert seen["outcomes"] == {
        "full": 1,
        "underfill_confirmed": 1,
        "underfill_recovered": 1,
        "fallback_timeout": 1,
        "fallback_error": 0,
    }
    assert seen["rows_recovered"] == 2
    assert seen["index_ms"]["count"] == 4
    assert seen["fallback_ms"]["count"] == 3
    assert seen["fallback_ms"]["max"] >= 0
    assert seen["since"]


def test_route_reports_the_search_status():
    store = MagicMock()
    with patch(CONNECT, side_effect=[_connection([])[0], _connection([])[0]]):
        real = PgVectorStore("mock", 1024)
        store.similarity_search.side_effect = real.similarity_search
        request = VectorSearchRequest(query_vector=[0.1], k=2, metadata_filter=FILTER)
        response = asyncio.run(similarity_search(request, store=store))
    assert response == {"results": [], "search_status": "underfill_confirmed"}


def test_statistics_route_returns_counts_only():
    _search(_connection([]), _connection([]))
    body = asyncio.run(search_statistics())
    assert body["fallbacks"] == 1
    assert "repo-secretish-value" not in str(body)
