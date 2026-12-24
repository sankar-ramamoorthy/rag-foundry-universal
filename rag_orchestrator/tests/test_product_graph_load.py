"""Spec 028 (#578) S0 (T005, T007): the loader accepts old and new export
shapes, keeps stored ranges only when well formed, reports duplicate stored
triples instead of merging them silently, and reads graph sizes strictly."""

from uuid import uuid4
from unittest.mock import MagicMock

import pytest

from src.retrieval import codebase_queries as queries
from src.retrieval.codebase_queries import GraphSnapshotError

pytestmark = pytest.mark.unit
REPO, GEN = "repo-s0", str(uuid4())


def export(nodes, relationships=None):
    return {
        "repo_id": REPO,
        "ingestion_id": GEN,
        "generation_status": "ready",
        "nodes": nodes,
        "relationships": relationships or {},
        "total_nodes": len(nodes),
    }


def n(cid, path, doc_type="python source", **extra):
    return {
        "canonical_id": cid,
        "document_id": f"d-{cid}",
        "relative_path": path,
        "title": cid,
        "doc_type": doc_type,
        **extra,
    }


def load(monkeypatch, body):
    monkeypatch.setattr(queries, "get_full_graph_from_api", lambda *a, **k: body)
    return queries.load_graph_for_repo(REPO, expected_generation_id=GEN)


def test_an_export_without_ranges_loads_with_none(monkeypatch):
    graph = load(monkeypatch, export([n("a.py#f", "a.py")]))
    node = graph.get_node("a.py#f")
    assert (node.start_line, node.end_line) == (None, None)
    assert node.doc_type == "python source"
    assert node.file_path == "a.py"


def test_an_export_with_ranges_sets_them(monkeypatch):
    graph = load(monkeypatch, export([n("a.py#f", "a.py", start_line=3, end_line=9)]))
    node = graph.get_node("a.py#f")
    assert (node.start_line, node.end_line) == (3, 9)


@pytest.mark.parametrize(
    "start,end",
    [
        (0, 5),  # lines are one-based
        (-1, 5),
        (9, 3),  # start after end
        (True, 5),  # a bool is not a line number
        ("3", "9"),
        (3.0, 9.0),
        (3, None),  # a range is both bounds or neither
        (None, 9),
    ],
)
def test_a_malformed_range_is_dropped_not_fatal(monkeypatch, start, end):
    graph = load(
        monkeypatch, export([n("a.py#f", "a.py", start_line=start, end_line=end)])
    )
    node = graph.get_node("a.py#f")
    assert (node.start_line, node.end_line) == (None, None)


def test_duplicate_stored_triples_are_reported_not_merged_silently(monkeypatch):
    rel = {
        "a.py#f": [
            {
                "to_canonical_id": "a.py#g",
                "relation_type": "CALL",
                "relationship_metadata": {"call_sites": [1]},
            },
            {
                "to_canonical_id": "a.py#g",
                "relation_type": "CALL",
                "relationship_metadata": {"call_sites": [9]},
            },
            {
                "to_canonical_id": "a.py#g",
                "relation_type": "INHERITS",  # same pair, another type: not a duplicate
                "relationship_metadata": {},
            },
        ]
    }
    graph = load(monkeypatch, export([n("a.py#f", "a.py"), n("a.py#g", "a.py")], rel))
    assert graph.duplicate_triples == {("a.py#f", "a.py#g", "CALL")}
    # the legacy single-record behaviour is unchanged: the last record wins
    assert graph.get_edge_metadata("a.py#f", "a.py#g", "CALL") == {"call_sites": [9]}


def test_a_clean_export_reports_no_duplicates(monkeypatch):
    rel = {
        "a.py#f": [
            {
                "to_canonical_id": "a.py#g",
                "relation_type": "CALL",
                "relationship_metadata": {},
            }
        ]
    }
    graph = load(monkeypatch, export([n("a.py#f", "a.py"), n("a.py#g", "a.py")], rel))
    assert graph.duplicate_triples == set()


# --- the size client ----------------------------------------------------------


def size_body(**over):
    body = {
        "repo_id": REPO,
        "ingestion_id": GEN,
        "generation_status": "ready",
        "node_count": 10,
        "relationship_count": 20,
        "node_identity_bytes": 1000,
        "relationship_metadata_bytes": 5000,
    }
    body.update(over)
    return body


def fake_get(monkeypatch, status=200, body=None, raises=None):
    response = MagicMock(status_code=status)
    response.json.return_value = body if body is not None else size_body()

    def get(url, params=None, timeout=None):
        if raises:
            raise raises
        get.calls.append((url, params))
        return response

    get.calls = []
    monkeypatch.setattr(queries.requests, "get", get)
    return get


def test_the_size_client_asks_for_the_named_generation(monkeypatch):
    get = fake_get(monkeypatch)
    body = queries.get_graph_size_from_api(REPO, GEN)
    assert body["node_count"] == 10
    ((url, params),) = get.calls
    assert url.endswith(f"/v1/graph/repos/{REPO}/size")
    assert params == {"expected_generation_id": GEN}


@pytest.mark.parametrize(
    "status,body,code",
    [
        (409, None, 409),
        (500, None, 503),
        (200, size_body(ingestion_id=str(uuid4())), 502),  # a different generation
        (200, size_body(repo_id="other"), 502),
        (200, size_body(generation_status="building"), 502),
        (200, size_body(node_count=-1), 502),
        (200, size_body(node_count=True), 502),
        (200, size_body(relationship_metadata_bytes="5"), 502),
        (200, {"unexpected": 1}, 502),
    ],
)
def test_the_size_client_rejects_anything_but_an_exact_answer(
    monkeypatch, status, body, code
):
    fake_get(monkeypatch, status=status, body=body)
    with pytest.raises(GraphSnapshotError) as raised:
        queries.get_graph_size_from_api(REPO, GEN)
    assert raised.value.status_code == code


def test_a_transport_failure_is_unavailable(monkeypatch):
    fake_get(monkeypatch, raises=queries.requests.ConnectionError("down"))
    with pytest.raises(GraphSnapshotError) as raised:
        queries.get_graph_size_from_api(REPO, GEN)
    assert raised.value.status_code == 503
