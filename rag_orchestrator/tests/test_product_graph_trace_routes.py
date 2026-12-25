# ruff: noqa: F811
"""Spec 028 (#578) S3 (T041): `GET /v1/product/repos/{repo}/trace` through the real
app, with a scripted ingestion service and a real `ProductGraphAccess`."""

import asyncio
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from src.api.v1 import product_openapi
from src.api.v1.main import app
from src.core import envelope
from src.retrieval import product_graph
from src.retrieval.codebase_queries import Node
from test_product_graph_relationship_routes import (  # noqa: E402
    CALLER1,
    CALLER2,
    EXT_CALL,
    GEN,
    GEN2,
    LOOP,
    REPO,
    SECTION,
    SEND,
    SINGLE,
    world,  # noqa: F401
)

pytestmark = pytest.mark.unit
URL = f"/v1/product/repos/{REPO}/trace"
ROUTE = "/v1/product/repos/{repo_id}/trace"


def get(anchor=SEND, **params):
    base = {"generation_id": GEN, "canonical_id": anchor}
    base.update(params)
    return TestClient(app).get(URL, params=base)


def ids(body):
    return [h["node"]["canonical_id"] for h in body["hops"]]


# --- C1, C5: shape and defaults ---------------------------------------------------


def test_the_default_trace_follows_calls_outward_two_deep(world):
    r = get()
    assert r.status_code == 200
    body = r.json()
    assert body["start"] == {
        "canonical_id": SEND,
        "path": "a.py",
        "symbol_path": "Client.send",
    }
    assert (body["direction"], body["relation_types"]) == ("outgoing", ["CALL"])
    assert body["limits"] == {"max_depth": 2, "max_nodes": 12, "max_gaps": 50}
    assert ids(body) == [SINGLE]
    hop = body["hops"][0]
    assert (hop["depth"], hop["parent_id"]) == (1, SEND)
    assert hop["edge"] == {
        "from_id": SEND,
        "relation_type": "CALL",
        "to_id": SINGLE,
        "evidence": {
            "call_sites": [979],
            "call_site_count": 1,
            "call_sites_truncated": False,
            "confidence": 1.0,
        },
    }
    assert (body["depth_limited"], body["truncated"]) == (False, False)
    assert body["gaps_truncated"] is False
    assert body["limited_visibility"] is True  # the Markdown section is withheld
    assert body["envelope"]["coverage"] == "partial"


def test_an_unresolved_name_is_a_gap_with_its_call_sites_and_no_node(world):
    body = get().json()
    assert body["gaps"] == [
        {
            "parent_id": SEND,
            "relation_type": "CALL",
            "reason": "unresolved_name",
            "symbolic_label": "client.request",
            "call_sites": [5],
            "call_site_count": 1,
            "call_sites_truncated": False,
        }
    ]
    assert EXT_CALL not in ids(body)


def test_incoming_walks_callers_in_stored_orientation(world):
    body = get(direction="incoming").json()
    assert ids(body) == [CALLER1, CALLER2]
    assert [h["edge"]["to_id"] for h in body["hops"]] == [SEND, SEND]
    assert body["hops"][0]["edge"]["evidence"]["call_sites"] == [10, 10, 12]


def test_relation_types_select_what_is_followed(world):
    body = get("c.py#Child", relation_types=["INHERITS"]).json()
    assert ids(body) == ["c.py#Base"]
    assert body["gaps"][0]["reason"] == "unresolved_name"
    assert body["gaps"][0]["symbolic_label"] == "Mixin"
    assert "call_sites" not in body["gaps"][0]


def test_a_self_loop_terminates(world):
    body = get(LOOP, max_depth=6).json()
    assert body["hops"] == [] and body["depth_limited"] is False


# --- C2: limits and the two indicators --------------------------------------------


def test_the_depth_limit_is_reported_only_when_it_cut_something_off(world):
    shallow = get(CALLER1, max_depth=1).json()
    assert ids(shallow) == [SINGLE, SEND]  # identity order: "_" sorts before "s"
    assert shallow["depth_limited"] is True  # SEND has outgoing edges beyond depth 1
    deep = get(CALLER1, max_depth=3).json()
    assert deep["depth_limited"] is False


def test_the_node_limit_is_reported_only_when_it_kept_a_node_out(world):
    capped = get(CALLER1, max_nodes=1).json()
    assert capped["truncated"] is True and len(capped["hops"]) == 1
    exact = get(CALLER1, max_nodes=2).json()
    assert exact["truncated"] is False and len(exact["hops"]) == 2


def test_the_gap_limit_is_reported(world, monkeypatch):
    monkeypatch.setattr(product_graph, "TRACE_MAX_GAPS", 0)
    # the default is bound at definition time: drive the walk with the cap directly
    from src.retrieval.product_graph import trace as walk

    monkeypatch.setattr(
        product_graph, "trace", lambda *a, **k: walk(*a[:6], max_gaps=0)
    )
    body = get().json()
    assert body["gaps"] == [] and body["gaps_truncated"] is True
    assert body["limits"]["max_gaps"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"max_depth": 0},
        {"max_depth": 7},
        {"max_nodes": 0},
        {"max_nodes": 31},
        {"direction": "sideways"},
        {"relation_types": ["DOCUMENTS"]},
        {"relation_types": ["NOPE"]},
    ],
)
def test_out_of_range_requests_are_invalid_requests(world, params):
    r = get(**params)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("params", [{"max_depth": "x"}, {"max_nodes": "x"}])
def test_mistyped_numbers_are_refused_by_the_framework(world, params):
    assert get(**params).status_code == 422


def test_the_ceilings_are_accepted(world):
    assert get(max_depth=6, max_nodes=30).status_code == 200


def test_there_is_no_cursor_parameter(world):
    body = get(cursor="abc").json()  # unknown parameters are ignored, not a page
    assert "next_cursor" not in body


# --- C3, E3: identity and refusals -------------------------------------------------


@pytest.mark.parametrize(
    "anchor",
    [
        "a.py#nope",
        EXT_CALL,
        "a.py#import:httpx",
        SECTION,
        "cfg.toml#key",
        "",
    ],
)
def test_an_anchor_that_is_not_a_traceable_symbol_gets_one_response(world, anchor):
    reference = get("a.py#nope")
    r = get(anchor) if anchor else get(" ")
    assert (r.status_code, r.content) == (reference.status_code, reference.content) or (
        r.status_code == 400
    )
    assert reference.status_code == 404
    assert reference.json()["error"]["code"] == "not_found"


def test_stale_beats_not_found(world):
    world.current = GEN2
    r = get("a.py#nope")
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"


def test_a_generation_that_moves_on_during_the_walk_is_stale(world):
    real = product_graph.trace

    def moving(*args, **kwargs):
        world.current = GEN2
        return real(*args, **kwargs)

    product_graph.trace = moving
    try:
        r = get()
    finally:
        product_graph.trace = real
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"


def test_too_many_edges_is_a_resource_limit_not_a_shortened_tree(world, monkeypatch):
    monkeypatch.setattr(product_graph, "MAX_TRACE_SCAN", 1)
    r = get(CALLER1, max_depth=3)
    assert r.status_code == 413
    error = r.json()["error"]
    assert error["code"] == "resource_limit"
    assert error["details"]["limit"] == "edges" and error["details"]["allowed"] == 1


# --- the walk runs off the loop ---------------------------------------------------


def test_the_walk_runs_off_the_event_loop(world, monkeypatch):
    seen = []
    real = product_graph.trace

    def watching(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append("on the loop")
        except RuntimeError:
            seen.append("off the loop")
        return real(*args, **kwargs)

    monkeypatch.setattr(product_graph, "trace", watching)
    assert get().status_code == 200
    assert seen == ["off the loop"]


def test_a_hub_with_huge_evidence_is_traced_in_bounded_time(world):
    huge = 150_000

    def edit(g):
        g.edge_metadata[(SEND, SINGLE, "CALL")] = {
            "call_sites": list(range(1, huge + 1)),
            "count": huge,
            "confidence": 1.0,
        }

    world.graph_edit = edit
    started = time.monotonic()
    body = get().json()
    assert time.monotonic() - started < 2.0
    evidence = body["hops"][0]["edge"]["evidence"]
    assert evidence["call_site_count"] == huge and len(evidence["call_sites"]) == 64


def test_files_named_external_are_ordinary_nodes_in_a_trace(world):
    caller = "EXTERNAL_tools.py#run"

    def edit(g):
        g.add_node(Node(caller, "EXTERNAL_tools.py", doc_type="python source"))
        g.add_edge(caller, SEND, "CALL", {"call_sites": [3], "count": 1})

    world.graph_edit = edit
    body = get(direction="incoming").json()
    assert caller in ids(body) and body["gaps"] == []
    assert get(caller).json()["start"]["path"] == "EXTERNAL_tools.py"


# --- the published schema and fixtures --------------------------------------------


def test_a_real_response_validates_against_the_published_schema(world):
    artifact = json.loads(product_openapi.ARTIFACT.read_text(encoding="utf-8"))
    op = artifact["paths"][ROUTE]["get"]
    schema = op["responses"]["200"]["content"]["application/json"]["schema"]
    validator = Draft202012Validator({**schema, "components": artifact["components"]})
    for body in (
        get().json(),
        get(direction="incoming").json(),
        get("c.py#Child", relation_types=["INHERITS"]).json(),
        get(CALLER1, max_depth=1, max_nodes=1).json(),
    ):
        validator.validate(body)
    assert artifact["info"]["version"] == "0.14.0"


FIXTURES = Path(__file__).resolve().parents[2] / "frontend" / "fixtures" / "product"


def served_fixtures(world, monkeypatch):
    async def commit(repo, gen):
        return None, [envelope.COMMIT_NOT_RECORDED]

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    out = {}

    def take(name, description, response):
        out[name] = (description, response.status_code, response.json())

    take(
        "trace_outgoing",
        "Outgoing CALL trace: one reached node, one unresolved name as a gap, and "
        "a withheld neighbour signalled only by limited_visibility.",
        get(),
    )
    take(
        "trace_incoming_limited",
        "Incoming trace stopped by both limits: depth_limited and truncated.",
        get(direction="incoming", max_depth=1, max_nodes=1),
    )
    take(
        "trace_not_found",
        "An absent anchor, a placeholder and a withheld node all give this response.",
        get("a.py#nope"),
    )
    world.current = GEN2
    take("trace_stale", "Requested generation is no longer current.", get())
    return out


def test_the_published_fixtures_are_what_the_route_serves(world, monkeypatch):
    produced = served_fixtures(world, monkeypatch)
    if os.environ.get("WRITE_TRACE_FIXTURES"):
        for name, (description, status, body) in produced.items():
            text = json.dumps(
                {
                    "description": description,
                    "request": {"method": "GET", "path": ROUTE},
                    "status": status,
                    "body": body,
                },
                indent=2,
            )
            (FIXTURES / f"{name}.json").write_text(text + "\n", encoding="utf-8")
    for name, (description, status, body) in produced.items():
        stored = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        assert stored["status"] == status and stored["body"] == body, name
        assert stored["request"] == {"method": "GET", "path": ROUTE}
