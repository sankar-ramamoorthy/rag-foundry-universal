"""Spec 028 (#578) S1 (T020, T023): `GET /v1/product/repos/{repo}/symbols`
through the real app, with a scripted ingestion service and a real
`ProductGraphAccess`. No network, database or model."""

import base64
import json
import threading
import time
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from shared.declaration_navigation import DeclarationPage  # noqa: F401

from src.api.v1 import product_graph_routes as routes
from src.api.v1 import product_openapi
from src.api.v1.main import app
from src.core import envelope
from src.retrieval.codebase_queries import CodebaseGraph, GraphSnapshotError, Node
from src.retrieval.product_graph_access import AdmissionLimits, ProductGraphAccess

pytestmark = pytest.mark.unit
REPO = "00000000-0000-4000-8000-000000000001"
GEN = "00000000-0000-4000-8000-000000000002"
GEN2 = "00000000-0000-4000-8000-000000000003"
SHA = "c" * 40
URL = f"/v1/product/repos/{REPO}/symbols"


def code(cid, path, start=None, end=None, doc_type="python source"):
    return Node(cid, path, doc_type=doc_type, start_line=start, end_line=end)


def make_graph(generation=GEN):
    g = CodebaseGraph()
    g.repo_id, g.ingestion_id = REPO, generation
    for n in (
        code("a.py", "a.py"),
        code("a.py#get", "a.py", 3, 5),
        code("a.py#Client.get", "a.py", 10, 20),
        code("b.py#Client.get", "b.py", 4, 9),
        code("b.py#Session.get", "b.py", 12, 15),
        code("o.py#Over.m", "o.py", 9, 10),  # collapsed overloads
        code("docs/a#b.py#Foo.bar", "docs/a#b.py", 2, 3),
        code("a.py#import:get", "a.py"),
        code("README.md#get", "README.md", doc_type="markdown_section"),
        Node("EXTERNAL_SYMBOL:get", "", doc_type="external"),
    ):
        g.add_node(n)
    return g


# What the (scripted) ingestion service says each file's inventory is.
INVENTORY = {
    "a.py": [("get", 3, 5, "function"), ("Client.get", 10, 20, "method")],
    "b.py": [("Client.get", 4, 9, "method"), ("Session.get", 12, 15, "method")],
    "o.py": [("Over.m", 6, 7, "method"), ("Over.m", 9, 10, "method")],
    "docs/a#b.py": [("Foo.bar", 2, 3, "method")],
}


class World:
    def __init__(self):
        self.current = GEN
        self.status = "ready"
        self.graph = make_graph()
        self.size = {
            "node_count": 10,
            "relationship_count": 0,
            "node_identity_bytes": 100,
            "relationship_metadata_bytes": 0,
        }
        self.loads = 0
        self.declaration_calls = []
        self.on_declarations = None
        self.on_load = None

    def generation(self, repo):
        return (self.current, self.status) if self.current else (None, "unknown")

    def size_lookup(self, repo, gen):
        if gen != self.current:
            raise GraphSnapshotError(409, "changed")
        return dict(self.size)

    def load(self, repo, gen):
        self.loads += 1
        if self.on_load:
            self.on_load()
        return make_graph(gen)

    async def ingestion_get(self, repo, suffix, params):
        assert suffix == "declarations"
        self.declaration_calls.append(dict(params))
        if self.on_declarations:
            self.on_declarations()
        if params["generation_id"] != self.current:
            return httpx.Response(
                409,
                json={"error_code": "GENERATION_MISMATCH", "message": "changed"},
            )
        path = params["path"]
        if path not in INVENTORY:
            return httpx.Response(
                200, json=self.page(path, [], coverage="unavailable", cursor=None)
            )
        items = INVENTORY[path]
        return httpx.Response(200, json=self.page(path, items, cursor=None))

    def page(self, path, items, coverage="partial", cursor=None):
        return {
            "repo_id": REPO,
            "generation_id": self.current,
            "commit_sha": SHA,
            "path": path,
            "coverage": coverage,
            "scope": "file",
            "reason": "fixture",
            "occurrences": [
                {
                    "ordinal": i + 1,
                    "qualified_name": name,
                    "kind": kind,
                    "owner_ordinal": None,
                    "start_line": start,
                    "end_line": end,
                }
                for i, (name, start, end, kind) in enumerate(items)
            ],
            "next_cursor": cursor,
        }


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
    monkeypatch.setattr(routes.source_routes, "_ingestion_get", w.ingestion_get)

    async def commit(repo, gen):
        return SHA, []

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    w.access = access
    return w


def get(**params):
    base = {"generation_id": GEN, "query": "get"}
    base.update(params)
    return TestClient(app).get(URL, params=base)


def ids(body):
    return [c["canonical_id"] for c in body["candidates"]]


# --- A1 to A4, A7: matching, ambiguity, paging


def test_ambiguous_with_limit_one_counts_everything_and_continues(world):
    r = get(limit=1)
    assert r.status_code == 200
    body = r.json()
    assert body["resolution"] == "ambiguous" and body["candidate_count"] == 4
    assert ids(body) == ["a.py#Client.get"]
    assert body["next_cursor"]
    assert (body["repo_id"], body["generation_id"], body["commit_sha"]) == (
        REPO,
        GEN,
        SHA,
    )
    assert body["envelope"]["coverage"] == "partial"
    assert "more pages available; pass next_cursor" in body["envelope"]["limitations"]


def test_every_page_is_stable_complete_and_may_change_size(world):
    seen, cursor = [], None
    for size in (1, 2, 1, 4):
        r = get(limit=size, **({"cursor": cursor} if cursor else {}))
        assert r.status_code == 200
        body = r.json()
        assert body["candidate_count"] == 4  # exact on every page
        seen += ids(body)
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert seen == [
        "a.py#Client.get",
        "a.py#get",
        "b.py#Client.get",
        "b.py#Session.get",
    ]
    assert cursor is None


def test_a_unique_qualified_name_and_a_canonical_identity(world):
    for query in ("Foo.bar", "docs/a#b.py#Foo.bar"):
        body = get(query=query).json()
        assert body["resolution"] == "unique" and body["candidate_count"] == 1
        c = body["candidates"][0]
        assert (c["path"], c["symbol_path"]) == ("docs/a#b.py", "Foo.bar")


def test_a_path_filter_considers_only_that_file(world):
    body = get(path="b.py").json()
    assert (
        ids(body) == ["b.py#Client.get", "b.py#Session.get"] and body["path"] == "b.py"
    )


def test_no_match_is_none_with_a_completed_answer(world):
    r = get(query="nothing_here")
    body = r.json()
    assert r.status_code == 200
    assert (body["resolution"], body["candidate_count"], body["candidates"]) == (
        "none",
        0,
        [],
    )
    assert body["next_cursor"] is None and body["envelope"]["coverage"] == "complete"


@pytest.mark.parametrize(
    "query", ["import:get", "EXTERNAL_SYMBOL:get", "README.md#get", "a.py#import:get"]
)
def test_non_code_spellings_and_placeholders_are_indistinguishable_from_absent(
    world, query
):
    """A3 and E3a for this route: they answer exactly as a name that is not in
    the graph at all (only the echoed query differs)."""
    got = get(query=query).json()
    absent = get(query="zzz-not-present").json()
    for key in ("query", "envelope"):
        got.pop(key), absent.pop(key)
    assert got == absent


def test_a_file_identity_is_not_a_symbol(world):
    r = get(query="a.py")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"


# --- A5, A6: locations through the route


def test_locations_use_the_declaration_inventory(world):
    body = get(query="Foo.bar").json()
    loc = body["candidates"][0]["location"]
    assert loc["status"] == "verified_range" and loc["basis"] == "stored_span"
    assert (loc["start_line"], loc["end_line"]) == (2, 3)
    assert loc["declaration_check"] == "one_occurrence"
    assert loc["inventory_coverage"] == "partial"
    assert body["candidates"][0]["kind"] == "method"
    assert body["candidates"][0]["kind_basis"] == "declaration_inventory"


def test_same_named_overloads_are_multiple_occurrences_with_no_range(world):
    body = get(query="Over.m").json()
    c = body["candidates"][0]
    assert c["location"]["status"] == "multiple_occurrences"
    assert c["location"]["occurrence_count"] == 2
    assert c["location"]["start_line"] is None and c["kind"] is None


def test_a_file_scan_is_shared_and_bounded(world):
    get(query="get")
    paths = [c["path"] for c in world.declaration_calls]
    assert sorted(set(paths)) == ["a.py", "b.py"] and len(paths) == 2
    assert all(c["limit"] == 64 for c in world.declaration_calls)


def test_when_the_file_budget_is_reached_candidates_stay_and_say_so(world, monkeypatch):
    monkeypatch.setattr(routes.product_graph_location, "MAX_FILES", 1)
    body = get().json()
    checks = [c["location"]["declaration_check"] for c in body["candidates"]]
    assert "not_checked" in checks and len(body["candidates"]) == 4
    assert body["envelope"]["coverage"] == "partial"
    assert any("not checked" in x for x in body["envelope"]["limitations"])


# --- contract: errors


@pytest.mark.parametrize(
    "params",
    [
        {"query": ""},
        {"query": "a\x00b"},
        {"query": "x" * 5000},
        {"limit": 0},
        {"limit": 51},
        {"path": ""},
        {"path": "bad\npath"},
        {"cursor": "garbage"},
        {"generation_id": "not-a-uuid"},
    ],
)
def test_invalid_requests_are_rejected_before_any_graph_work(world, params):
    r = get(**params)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"
    assert world.loads == 0 and world.declaration_calls == []


def test_a_bad_repo_id_is_invalid(world):
    r = TestClient(app).get(
        "/v1/product/repos/nope/symbols", params={"generation_id": GEN, "query": "a"}
    )
    assert r.status_code == 400


def test_the_wrong_generation_is_stale_and_names_the_current_one(world):
    world.current = GEN2
    r = get()
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "stale" and err["details"] == {"current_generation_id": GEN2}
    assert world.loads == 0


def test_a_repository_without_a_ready_graph_is_unavailable(world):
    world.status = "building"
    r = get()
    assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"


def test_an_oversized_graph_is_refused_before_it_is_loaded(world):
    world.size["node_count"] = 10**9
    r = get()
    err = r.json()["error"]
    assert r.status_code == 413 and err["code"] == "resource_limit"
    assert set(err["details"]) == {"limit", "measured", "allowed"}
    assert err["details"]["limit"] == "nodes" and world.loads == 0


def test_a_cold_load_beyond_the_wait_is_unavailable_with_a_retry_hint(
    world, monkeypatch
):
    release = threading.Event()
    world.on_load = lambda: release.wait(5)
    access = ProductGraphAccess(
        AdmissionLimits(cold_wait_seconds=0.2),
        generation_lookup=world.generation,
        size_lookup=world.size_lookup,
        loader=world.load,
    )
    monkeypatch.setattr(routes, "get_access", lambda: access)
    started = time.monotonic()
    r = get()
    assert time.monotonic() - started < 3
    err = r.json()["error"]
    assert r.status_code == 503 and err["code"] == "unavailable"
    assert err["details"]["retry_after_seconds"] >= 1
    release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and access.cached_generation(REPO) is None:
        time.sleep(0.02)
    assert get().status_code == 200  # the load finished into the cache


# --- generation checked at every step


def test_a_turnover_during_the_load_returns_no_result(world):
    world.on_load = lambda: setattr(world, "current", GEN2)
    r = get()
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert "candidates" not in r.json()


def test_a_turnover_during_the_declaration_checks_returns_no_result(world):
    first = {"done": False}

    def turn():
        if not first["done"]:
            first["done"] = True
            world.current = GEN2

    world.on_declarations = turn
    r = get()
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"
    assert "candidates" not in r.json()


def test_the_final_recheck_catches_a_turnover_after_the_work(world, monkeypatch):
    """Even a page that is empty must not be returned for a generation that is
    no longer the ready one."""

    async def commit(repo, gen):
        world.current = GEN2  # the turnover lands after all the work
        return SHA, []

    monkeypatch.setattr(envelope, "fetch_commit_sha", commit)
    r = get(query="nothing_here")
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale"


def test_the_response_never_carries_another_generations_graph(world):
    world.on_load = lambda: setattr(world, "current", GEN2)
    r = get()
    assert GEN2 in json.dumps(r.json()) and "a.py" not in json.dumps(r.json())


# --- cursors bind their scope


def _cursor(**over):
    r = get(limit=1)
    assert r.status_code == 200
    return r.json()["next_cursor"], over


def test_a_cursor_is_refused_for_another_query_path_or_generation(world):
    token = get(limit=1).json()["next_cursor"]
    assert get(query="Client.get", cursor=token).status_code == 400
    assert get(path="a.py", cursor=token).status_code == 400
    other = f"/v1/product/repos/{uuid4()}/symbols"
    r = TestClient(app).get(
        other, params={"generation_id": GEN, "query": "get", "cursor": token}
    )
    assert r.status_code == 400
    assert get(cursor=token).status_code == 200  # the right scope still works


def test_a_cursor_from_another_operation_is_refused(world):
    forged = (
        base64.urlsafe_b64encode(
            json.dumps(["relationships-v1", REPO, GEN, "x", "a.py#get"]).encode()
        )
        .decode()
        .rstrip("=")
    )
    assert get(cursor=forged).status_code == 400
    assert get(cursor="A" * 5000).status_code == 400


def test_a_continuation_that_cannot_be_issued_is_a_limit_not_a_silent_end(world):
    """Two matches whose identities are so long that the opaque continuation
    would exceed 4,096 characters: the answer is a limit, never a page that
    simply stops."""
    long_a, long_b = "p/" + "d" * 3300 + "a.py", "p/" + "d" * 3300 + "b.py"

    def load(repo, gen):
        g = CodebaseGraph()
        g.repo_id, g.ingestion_id = REPO, gen
        for path in (long_a, long_b):
            g.add_node(code(f"{path}#dup", path))
        return g

    world.access._load = load
    r = get(query="dup", limit=1)
    err = r.json()["error"]
    assert r.status_code == 413 and err["code"] == "resource_limit"
    assert (
        err["details"]["limit"] == "cursor_chars" and err["details"]["measured"] > 4096
    )
    assert long_a not in json.dumps(r.json())  # no identifier in the failure
    # the whole set in one page needs no continuation
    assert get(query="dup", limit=2).status_code == 200


# --- the published schema


def test_a_real_response_validates_against_the_published_schema(world):
    body = get(limit=2).json()
    artifact = json.loads(product_openapi.ARTIFACT.read_text(encoding="utf-8"))
    op = artifact["paths"]["/v1/product/repos/{repo_id}/symbols"]["get"]
    schema = op["responses"]["200"]["content"]["application/json"]["schema"]
    resolver_schema = {**schema, "components": artifact["components"]}
    Draft202012Validator(resolver_schema).validate(body)
    assert artifact["info"]["version"] == "0.12.0"
