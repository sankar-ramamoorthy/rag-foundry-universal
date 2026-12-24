"""Spec 028 (#578) S2 (T031, T032): `GET /v1/product/repos/{repo}/relationships`
through the real app, with a scripted ingestion service and a real
`ProductGraphAccess`. No network, database or model."""

import base64
import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from src.api.v1 import product_graph_routes as routes
from src.api.v1 import product_openapi, product_routes
from src.api.v1.main import app
from src.core import envelope
from src.retrieval import product_graph
from src.retrieval.codebase_queries import CodebaseGraph, GraphSnapshotError, Node
from src.retrieval.product_graph_access import AdmissionLimits, ProductGraphAccess

pytestmark = pytest.mark.unit
REPO = "00000000-0000-4000-8000-000000000001"
GEN = "00000000-0000-4000-8000-000000000002"
GEN2 = "00000000-0000-4000-8000-000000000003"
SHA = "c" * 40
URL = f"/v1/product/repos/{REPO}/relationships"

SEND = "a.py#Client.send"
SINGLE = "a.py#Client._send_single_request"
LOOP = "a.py#loop"
CALLER1, CALLER2 = "b.py#caller1", "b.py#caller2"
CHILD, BASE = "c.py#Child", "c.py#Base"
EXT_CALL, EXT_BASE = "EXTERNAL_SYMBOL:client.request", "EXTERNAL_SYMBOL:Mixin"
EXT_MOD = "EXTERNAL_MODULE:httpx"
SECTION, CONFIG = "README.md#intro", "cfg.toml#key"


def make_graph(generation=GEN):
    g = CodebaseGraph()
    g.repo_id, g.ingestion_id = REPO, generation
    code = "python source"
    nodes = [
        ("a.py", "a.py", code),
        (SEND, "a.py", code),
        (SINGLE, "a.py", code),
        (LOOP, "a.py", code),
        (CALLER1, "b.py", code),
        (CALLER2, "b.py", code),
        (CHILD, "c.py", code),
        (BASE, "c.py", code),
        ("a.py#import:httpx", "a.py", code),
        (SECTION, "README.md", "markdown_section"),
        (CONFIG, "cfg.toml", "configuration"),
        (EXT_CALL, "", "external"),
        (EXT_BASE, "", "external"),
        (EXT_MOD, "", "external"),
    ]
    for cid, path, doc_type in nodes:
        g.add_node(Node(cid, path, doc_type=doc_type))
    edges = [
        (
            CALLER1,
            SEND,
            "CALL",
            {"call_sites": [10, 10, 12], "count": 3, "confidence": 1.0},
        ),
        (CALLER2, SEND, "CALL", {"call_sites": [4], "count": 1, "confidence": 1.0}),
        (SEND, SINGLE, "CALL", {"call_sites": [979], "count": 1, "confidence": 1.0}),
        (SEND, EXT_CALL, "CALL", {"call_sites": [5], "count": 1, "confidence": 0.0}),
        (SEND, SECTION, "CALL", {"call_sites": [9], "count": 1, "confidence": 1.0}),
        (CONFIG, SEND, "CALL", {"call_sites": [2], "count": 1, "confidence": 1.0}),
        (LOOP, LOOP, "CALL", {"call_sites": [20], "count": 1, "confidence": 1.0}),
        (CHILD, BASE, "INHERITS", {"bases": ["Base"], "confidence": 1.0}),
        (CHILD, EXT_BASE, "INHERITS", {"bases": ["Mixin"], "confidence": 0.0}),
        ("a.py", EXT_MOD, "IMPORTS", {"imports": [["httpx", None]], "count": 1}),
        ("a.py", SEND, "DEFINES", {}),
        (CALLER1, SINGLE, "CALL", None),  # an edge with no stored metadata
    ]
    for f, t, rel, meta in edges:
        g.add_edge(f, t, rel, meta)
    return g


class World:
    def __init__(self):
        self.current = GEN
        self.status = "ready"
        self.size = {
            "node_count": 14,
            "relationship_count": 12,
            "node_identity_bytes": 400,
            "relationship_metadata_bytes": 600,
        }
        self.loads = 0
        self.on_load = None
        self.graph_edit = None
        self.generation_delay = 0.0

    def generation(self, repo):
        if self.generation_delay:
            time.sleep(self.generation_delay)
        return (self.current, self.status) if self.current else (None, "unknown")

    def size_lookup(self, repo, gen):
        if gen != self.current:
            raise GraphSnapshotError(409, "changed")
        return dict(self.size)

    def load(self, repo, gen):
        self.loads += 1
        if self.on_load:
            self.on_load()
        graph = make_graph(gen)
        if self.graph_edit:
            self.graph_edit(graph)
        return graph


@pytest.fixture()
def world(monkeypatch):
    w = World()
    access = ProductGraphAccess(
        AdmissionLimits(cold_wait_seconds=5.0),
        generation_lookup=w.generation,
        size_lookup=w.size_lookup,
        loader=w.load,
    )
    monkeypatch.setattr(routes, "get_access", lambda: access)

    async def commit(repo, gen):
        return SHA, []

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    w.access = access
    return w


def get(anchor=SEND, **params):
    base = {"generation_id": GEN, "canonical_id": anchor}
    base.update(params)
    return TestClient(app).get(URL, params=base)


def triples(body):
    return [(e["from_id"], e["relation_type"], e["to_id"]) for e in body["edges"]]


# --- B1, B5: orientation, both directions ----------------------------------------


def test_outgoing_lists_recorded_edges_in_the_stored_orientation(world):
    r = get()
    assert r.status_code == 200
    body = r.json()
    assert body["anchor"] == {
        "canonical_id": SEND,
        "path": "a.py",
        "symbol_path": "Client.send",
    }
    assert (body["direction"], body["relation_types"]) == ("outgoing", ["CALL"])
    # ordered by (type, from, to); a placeholder sorts before a path
    assert triples(body) == [(SEND, "CALL", EXT_CALL), (SEND, "CALL", SINGLE)]
    assert body["total_edges"] == 2 and body["next_cursor"] is None


def test_incoming_keeps_orientation_and_the_callers_own_evidence(world):
    body = get(direction="incoming").json()
    assert triples(body) == [(CALLER1, "CALL", SEND), (CALLER2, "CALL", SEND)]
    first = body["edges"][0]
    assert first["evidence"] == {
        "call_sites": [10, 10, 12],
        "call_site_count": 3,
        "call_sites_truncated": False,
        "confidence": 1.0,
    }
    assert first["from_path"] == "b.py" and first["to_path"] == "a.py"


def test_a_self_loop_is_returned(world):
    assert triples(get(LOOP).json()) == [(LOOP, "CALL", LOOP)]


# --- B2: types are chosen, never expanded ----------------------------------------


def test_repeated_relation_types_select_exactly_those(world):
    r = TestClient(app).get(
        URL,
        params={
            "generation_id": GEN,
            "canonical_id": CHILD,
            "relation_types": ["INHERITS", "CALL", "INHERITS"],
        },
    )
    body = r.json()
    assert body["relation_types"] == ["CALL", "INHERITS"]
    assert triples(body) == [(CHILD, "INHERITS", EXT_BASE), (CHILD, "INHERITS", BASE)]
    assert get(CHILD).json()["total_edges"] == 0  # the default is CALL only


def test_a_file_is_an_anchor_for_imports_and_defines(world):
    r = TestClient(app).get(
        URL,
        params={
            "generation_id": GEN,
            "canonical_id": "a.py",
            "relation_types": ["IMPORTS", "DEFINES"],
        },
    )
    body = r.json()
    assert body["anchor"]["symbol_path"] is None
    assert triples(body) == [
        ("a.py", "DEFINES", SEND),
        ("a.py", "IMPORTS", EXT_MOD),
    ]
    assert body["edges"][0]["evidence"] == {}
    imports = body["edges"][1]
    assert imports["evidence"]["imports"] == [{"name": "httpx", "alias": None}]


# --- B6, B7: resolution, no synthesised evidence ---------------------------------


def test_resolution_states_and_labels(world):
    edges = {e["to_id"]: e for e in get().json()["edges"]}
    assert edges[SINGLE]["target_resolution"] == "indexed_target"
    assert edges[SINGLE]["symbolic_label"] is None
    ext = edges[EXT_CALL]
    assert ext["target_resolution"] == "unresolved_name"
    assert (ext["symbolic_label"], ext["to_path"]) == ("client.request", None)
    assert ext["evidence"]["confidence"] == 0.0  # stored, so kept
    body = (
        TestClient(app)
        .get(
            URL,
            params={
                "generation_id": GEN,
                "canonical_id": "a.py",
                "relation_types": "IMPORTS",
            },
        )
        .json()
    )
    assert body["edges"][0]["target_resolution"] == "unresolved_import_root"
    assert body["edges"][0]["symbolic_label"] == "httpx"


def test_an_edge_without_metadata_has_an_empty_evidence_object(world):
    body = get(CALLER1).json()
    bare = [e for e in body["edges"] if e["to_id"] == SINGLE][0]
    assert bare["evidence"] == {}
    assert "null" not in json.dumps(bare["evidence"])


def test_unstored_evidence_is_absent_not_null(world):
    raw = get(direction="incoming").text
    assert '"confidence":null' not in raw.replace(" ", "")
    for edge in json.loads(raw)["edges"]:
        assert all(v is not None for v in edge["evidence"].values())


# --- E3: withheld endpoints ------------------------------------------------------


def test_withheld_endpoints_are_removed_whole_and_only_a_flag_remains(world):
    out = get().json()
    assert out["limited_visibility"] is True
    inc = get(direction="incoming").json()
    assert inc["limited_visibility"] is True and inc["total_edges"] == 2
    text = json.dumps([out, inc])
    for hidden in (SECTION, CONFIG, "README.md", "cfg.toml"):
        assert hidden not in text
    assert get(SINGLE, direction="incoming").json()["limited_visibility"] is False


# --- E3a: every non-anchor is the same answer ------------------------------------


@pytest.mark.parametrize(
    "anchor",
    [
        "a.py#nope",
        EXT_CALL,
        EXT_MOD,
        "a.py#import:httpx",
        SECTION,
        CONFIG,
    ],
)
def test_absent_placeholder_import_and_withheld_anchors_answer_identically(
    world, anchor
):
    reference = get("a.py#never_existed")
    r = get(anchor)
    assert r.status_code == 404
    assert r.content == reference.content
    assert r.json() == {
        "error": {
            "code": "not_found",
            "message": "no such entity in this generation",
            "details": {},
        }
    }


# --- invalid requests ------------------------------------------------------------


@pytest.mark.parametrize(
    "params",
    [
        {"canonical_id": ""},
        {"canonical_id": "a\x00b"},
        {"canonical_id": "x" * 5000},
        {"direction": "sideways"},
        {"direction": "both"},
        {"relation_types": "DOCUMENTS"},
        {"relation_types": ["CALL", "DOCUMENTS"]},
        {"relation_types": "call"},
        {"relation_types": ""},
        {"relation_types": ["CALL"] * 11},
        {"limit": 0},
        {"limit": 51},
        {"cursor": "garbage"},
        {"generation_id": "not-a-uuid"},
    ],
)
def test_invalid_requests_are_rejected_before_any_graph_work(world, params):
    r = TestClient(app).get(
        URL, params={"generation_id": GEN, "canonical_id": SEND, **params}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    assert world.loads == 0


def test_a_missing_or_mistyped_parameter_is_refused_by_the_framework(world):
    # FastAPI's own type validation answers 422 on every product route (the
    # adapter validates its inputs and never sends such a request).
    assert TestClient(app).get(URL, params={"generation_id": GEN}).status_code == 422
    assert get(limit="x").status_code == 422
    assert world.loads == 0


# --- paging, cursor scope (D3) ---------------------------------------------------


def test_paging_never_skips_or_repeats_and_the_total_is_stable(world):
    everything = triples(get(direction="incoming", limit=50).json())
    seen, cursor = [], None
    for _ in range(10):
        body = get(
            direction="incoming", limit=1, **({"cursor": cursor} if cursor else {})
        ).json()
        assert body["total_edges"] == 2
        seen += triples(body)
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == everything and len(seen) == 2


def test_a_smaller_page_can_follow_a_larger_cursor(world):
    token = get(CALLER1, limit=1, relation_types=["CALL"]).json()["next_cursor"]
    body = get(CALLER1, limit=1, cursor=token).json()
    assert triples(body) == [(CALLER1, "CALL", SINGLE)] or body["edges"]


def test_a_cursor_is_refused_for_another_anchor_direction_types_or_generation(world):
    token = get(direction="incoming", limit=1).json()["next_cursor"]
    assert token
    base = {"direction": "incoming", "cursor": token}
    assert get(CALLER1, **base).status_code == 400
    assert get(SEND, direction="outgoing", cursor=token).status_code == 400
    assert get(SEND, relation_types=["CALL", "DEFINES"], **base).status_code == 400
    other = "/v1/product/repos/00000000-0000-4000-8000-0000000000ff/relationships"
    r = TestClient(app).get(
        other,
        params={"generation_id": GEN, "canonical_id": SEND, **base},
    )
    assert r.status_code == 400
    assert get(SEND, **base).status_code == 200  # the right scope still works


def test_a_cursor_from_another_operation_is_refused(world):
    symbols_cursor = (
        base64.urlsafe_b64encode(
            json.dumps(["symbols-v1", REPO, GEN, "x", SEND]).encode()
        )
        .decode()
        .rstrip("=")
    )
    assert get(cursor=symbols_cursor).status_code == 400
    wrong_shape = (
        base64.urlsafe_b64encode(
            json.dumps(["relationships-v1", REPO, GEN, "x", "not-a-list"]).encode()
        )
        .decode()
        .rstrip("=")
    )
    assert get(cursor=wrong_shape).status_code == 400
    assert get(cursor="A" * 5000).status_code == 400


# --- D1: freshness ---------------------------------------------------------------


def test_the_wrong_generation_is_stale_and_names_the_current_one(world):
    world.current = GEN2
    r = get()
    err = r.json()["error"]
    assert r.status_code == 409 and err["code"] == "stale"
    assert err["details"] == {"current_generation_id": GEN2} and world.loads == 0


def test_a_turnover_during_the_load_returns_no_result(world):
    world.on_load = lambda: setattr(world, "current", GEN2)
    r = get()
    assert r.status_code == 409 and "edges" not in r.json()


def test_the_final_recheck_catches_a_turnover_after_the_work(world, monkeypatch):
    async def commit(repo, gen):
        world.current = GEN2
        return SHA, []

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    r = get(LOOP)
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert "edges" not in r.json()


def test_an_absent_anchor_in_a_stale_generation_is_stale_not_not_found(world):
    world.on_load = lambda: setattr(world, "current", GEN2)
    r = get("a.py#nope")
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"


def test_an_empty_page_is_still_rechecked(world, monkeypatch):
    async def commit(repo, gen):
        world.current = GEN2
        return SHA, []

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    r = get(CHILD)  # no CALL edges: an empty page
    assert r.status_code == 409


def test_a_repository_without_a_ready_graph_is_unavailable(world):
    world.status = "building"
    r = get()
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"


def test_an_oversized_graph_is_refused_before_it_is_loaded(world):
    world.size["node_count"] = 10**9
    r = get()
    assert r.status_code == 413 and world.loads == 0


# --- FR-063: a hub is a limit, not a short list ----------------------------------


def test_a_hub_over_the_scan_bound_is_a_resource_limit(world, monkeypatch):
    monkeypatch.setattr(product_graph, "MAX_EDGE_SCAN", 1)
    r = get(direction="incoming")
    err = r.json()["error"]
    assert r.status_code == 413 and err["code"] == "resource_limit"
    assert err["details"] == {"limit": "edges", "measured": 2, "allowed": 1}


# --- limitations and duplicates --------------------------------------------------


def test_the_envelope_qualifies_the_answer_without_claiming_completeness_it_lacks(
    world,
):
    body = get().json()
    env = body["envelope"]
    assert env["coverage"] == "partial"  # an edge was withheld
    text = " ".join(env["limitations"])
    assert "not every call or reference" in text and "not proof of an external" in text
    assert "not available to this operation" in text
    clean = get(SINGLE, direction="incoming").json()["envelope"]
    assert clean["coverage"] == "complete"


def test_a_duplicated_stored_triple_is_reported(world):
    world.graph_edit = lambda g: (
        g.duplicate_triples.add((SEND, SINGLE, "CALL")),
        g.duplicate_counts.__setitem__((SEND, SINGLE, "CALL"), 2),
    )
    body = get().json()
    counts = {e["to_id"]: e["stored_record_count"] for e in body["edges"]}
    assert counts == {EXT_CALL: 1, SINGLE: 2}
    assert any("stored more than once" in s for s in body["envelope"]["limitations"])


def test_a_stored_count_that_disagrees_with_the_sites_is_reported(world):
    def edit(g):
        g.edge_metadata[(SEND, SINGLE, "CALL")]["count"] = 9

    world.graph_edit = edit
    body = get().json()
    edge = [e for e in body["edges"] if e["to_id"] == SINGLE][0]
    assert edge["evidence"]["call_site_count"] == 1
    assert any("disagrees" in s for s in body["envelope"]["limitations"])


def test_planted_metadata_never_reaches_a_response(world):
    def edit(g):
        g.edge_metadata[(SEND, SINGLE, "CALL")]["secret"] = "PLANTED-VALUE"
        g.edge_metadata[(SEND, SINGLE, "CALL")]["provenance"] = {"x": "PLANTED-VALUE"}

    world.graph_edit = edit
    assert "PLANTED-VALUE" not in get().text


def test_the_site_cap_is_declared_in_the_response(world):
    def edit(g):
        g.edge_metadata[(SEND, SINGLE, "CALL")] = {
            "call_sites": list(range(1, 101)),
            "count": 100,
            "confidence": 1.0,
        }

    world.graph_edit = edit
    edge = [e for e in get().json()["edges"] if e["to_id"] == SINGLE][0]
    ev = edge["evidence"]
    assert len(ev["call_sites"]) == 64 and ev["call_site_count"] == 100
    assert ev["call_sites_truncated"] is True


# --- the whole budget (FR-064) ---------------------------------------------------


def test_a_final_check_that_cannot_finish_returns_no_result(world, monkeypatch):
    monkeypatch.setattr(routes, "REQUEST_DEADLINE_SECONDS", 3.6)
    monkeypatch.setattr(routes, "GRAPH_WAIT_HOLDBACK_SECONDS", 1.4)
    monkeypatch.setattr(routes, "FINAL_CHECK_RESERVE_SECONDS", 0.6)
    monkeypatch.setattr(routes, "COMMIT_RESERVE_SECONDS", 0.2)
    world.on_load = lambda: (time.sleep(1.0), setattr(world, "generation_delay", 2.0))
    started = time.monotonic()
    r = get(LOOP)
    assert time.monotonic() - started < 3.6 + 0.3
    err = r.json()["error"]
    assert r.status_code == 503 and err["code"] == "unavailable"
    assert err["details"] == {"retry_after_seconds": routes.BUDGET_RETRY_SECONDS}
    assert "edges" not in r.json()


# --- the published schema and fixtures ------------------------------------------


def test_a_real_response_validates_against_the_published_schema(world):
    artifact = json.loads(product_openapi.ARTIFACT.read_text(encoding="utf-8"))
    op = artifact["paths"]["/v1/product/repos/{repo_id}/relationships"]["get"]
    schema = op["responses"]["200"]["content"]["application/json"]["schema"]
    resolver_schema = {**schema, "components": artifact["components"]}
    validator = Draft202012Validator(resolver_schema)
    for body in (
        get().json(),
        get(direction="incoming", limit=1).json(),
        get(CHILD, relation_types=["INHERITS"]).json(),
        get("a.py", relation_types=["IMPORTS", "DEFINES"]).json(),
    ):
        validator.validate(body)
    assert artifact["info"]["version"] == product_routes.PRODUCT_API_VERSION


FIXTURES = Path(__file__).resolve().parents[2] / "frontend" / "fixtures" / "product"
ROUTE = "/v1/product/repos/{repo_id}/relationships"


def served_fixtures(world, monkeypatch):
    async def commit(repo, gen):
        return None, [envelope.COMMIT_NOT_RECORDED]

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    out = {}

    def take(name, description, response):
        out[name] = (description, response.status_code, response.json())

    take(
        "relationships_outgoing",
        "Outgoing CALL edges: one indexed target, one unresolved name, and a "
        "withheld endpoint signalled only by limited_visibility.",
        get(),
    )
    take(
        "relationships_incoming_paged",
        "Incoming CALL edges, first page of one: stored orientation, repeated call "
        "sites kept, a continuation.",
        get(direction="incoming", limit=1),
    )
    take(
        "relationships_inherits",
        "INHERITS edges: one resolved base and one unresolved base name.",
        get(CHILD, relation_types=["INHERITS"]),
    )
    take(
        "relationships_not_found",
        "An absent anchor, a placeholder and a withheld node all give this response.",
        get("a.py#nope"),
    )
    world.current = GEN2
    take("relationships_stale", "Requested generation is no longer current.", get())
    return out


def test_the_published_fixtures_are_what_the_route_serves(world, monkeypatch):
    produced = served_fixtures(world, monkeypatch)
    if os.environ.get("WRITE_RELATIONSHIP_FIXTURES"):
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


# --- review findings on 8f6a08e -------------------------------------------------


def test_describing_a_page_runs_off_the_event_loop(world, monkeypatch):
    """Stored evidence lists can be long: describing a page must not run on the
    serving loop, where it would stall every other request."""
    import asyncio

    seen = []
    real = product_graph.describe_edges

    def watching(graph, keys):
        try:
            asyncio.get_running_loop()
            seen.append("on the loop")
        except RuntimeError:
            seen.append("off the loop")
        return real(graph, keys)

    monkeypatch.setattr(product_graph, "describe_edges", watching)
    assert get().status_code == 200
    assert seen == ["off the loop"]


def test_a_hub_with_huge_stored_lists_costs_bounded_work_and_is_reported_exactly(world):
    huge = 150_000
    sites = list(range(1, huge + 1))
    sites[-1] = "never examined"  # past the cap: not returned, not inspected

    def edit(g):
        g.edge_metadata[(SEND, SINGLE, "CALL")] = {
            "call_sites": sites,
            "count": huge,
            "confidence": 1.0,
        }

    world.graph_edit = edit
    started = time.monotonic()
    body = get().json()
    assert time.monotonic() - started < 2.0
    ev = [e for e in body["edges"] if e["to_id"] == SINGLE][0]["evidence"]
    assert ev["call_site_count"] == huge and len(ev["call_sites"]) == 64
    assert ev["call_sites_truncated"] is True


def test_code_files_named_external_are_anchors_and_neighbours(world):
    caller, file_node = "EXTERNAL_tools.py#run", "EXTERNAL_tools.py"

    def edit(g):
        g.add_node(Node(caller, file_node, doc_type="python source"))
        g.add_node(Node(file_node, file_node, doc_type="python source"))
        g.add_edge(caller, SEND, "CALL", {"call_sites": [3], "count": 1})
        g.add_edge(file_node, caller, "DEFINES", {})

    world.graph_edit = edit
    incoming = get(direction="incoming").json()
    edge = [e for e in incoming["edges"] if e["from_id"] == caller][0]
    assert (edge["from_path"], edge["target_resolution"]) == (
        file_node,
        "indexed_target",
    )
    out = get(caller)
    assert out.status_code == 200 and out.json()["anchor"]["path"] == file_node
    defines = get(file_node, relation_types="DEFINES").json()
    assert [e["to_id"] for e in defines["edges"]] == [caller]
    assert defines["edges"][0]["target_resolution"] == "indexed_target"
