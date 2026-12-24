"""find_symbols through the real server and the fake Foundry (spec 028 S1: T020,
T024; FR-010 to FR-015, FR-080 to FR-082)."""

import json
from pathlib import Path

import httpx
import pytest

from fake_foundry import GEN_ID, NEW_GEN_ID, OTHER_REPO_ID, REPO_ID
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def symbols_requests(fake):
    return [r for r in fake.requests if r.path.endswith("/symbols")]


# --- the structural-metadata approval (FR-080) ---


async def test_refused_before_any_request_without_the_approval(server, fake):
    body = failed(await call(server, "find_symbols", {**PIN, "query": "get"}))
    assert body["code"] == "denied" and "Structural metadata" in body["message"]
    assert "structural_metadata_approved" in body["recovery"]
    assert fake.requests == []


async def test_the_refusal_does_not_depend_on_what_was_asked(server, fake):
    seen = set()
    for args in (
        {**PIN, "query": "get"},
        {"repo_id": OTHER_REPO_ID, "generation_id": NEW_GEN_ID, "query": "x"},
        {**PIN, "query": "get", "path": "no/such/file.py"},
    ):
        body = failed(await call(server, "find_symbols", args))
        seen.add((body["code"], body["message"], body["recovery"]))
    assert len(seen) == 1 and fake.requests == []


@pytest.mark.parametrize(
    "pin",
    [
        {"repo_id": OTHER_REPO_ID, "generation_id": GEN_ID},
        {"repo_id": REPO_ID, "generation_id": NEW_GEN_ID},
    ],
)
async def test_an_unapproved_pin_is_denied_before_any_request(
    structural_server, fake, pin
):
    body = failed(
        await call(structural_server, "find_symbols", {**pin, "query": "get"})
    )
    assert body["code"] == "denied" and fake.requests == []


# --- the request ---


async def test_the_default_request_is_one_get_with_the_documented_defaults(
    structural_server, fake
):
    ok(await call(structural_server, "find_symbols", {**PIN, "query": "Client"}))
    [req] = fake.requests
    assert (req.method, req.path) == ("GET", f"/v1/product/repos/{REPO_ID}/symbols")
    assert req.query == {"generation_id": GEN_ID, "query": "Client", "limit": "10"}


async def test_path_and_limit_are_passed_and_nothing_else(structural_server, fake):
    ok(
        await call(
            structural_server,
            "find_symbols",
            {**PIN, "query": "get", "path": "httpx/_client.py", "limit": 3},
        )
    )
    assert fake.requests[0].query == {
        "generation_id": GEN_ID,
        "query": "get",
        "path": "httpx/_client.py",
        "limit": "3",
    }


@pytest.mark.parametrize(
    "extra",
    [
        {"query": ""},
        {"query": "a\x00b"},
        {"query": "a\nb"},
        {"query": "x" * 1601},
        {"query": "get", "limit": 0},
        {"query": "get", "limit": 51},
        {"query": "get", "path": "/etc/passwd"},
        {"query": "get", "path": "../x.py"},
        {"query": "get", "path": "a\\b.py"},
        {"query": "get", "path": ""},
        {"query": "get", "cursor": "not-a-token"},
    ],
)
async def test_invalid_input_is_rejected_before_any_request(
    structural_server, fake, extra
):
    body = failed(await call(structural_server, "find_symbols", {**PIN, **extra}))
    assert body["code"] == "invalid_request" and fake.requests == []


# --- the answer ---


async def test_the_whole_set_is_reported_whatever_the_page_size(structural_server):
    body = ok(
        await call(
            structural_server, "find_symbols", {**PIN, "query": "get", "limit": 1}
        )
    )
    assert body["resolution"] == "ambiguous" and body["candidate_count"] == 3
    assert len(body["candidates"]) == 1 and body["next_cursor"]
    assert body["pin"]["generation_id"] == GEN_ID and body["ok"] is True
    assert body["envelope"]["schema_version"] == "1"


async def test_every_location_state_is_relayed_as_stated(structural_server):
    body = ok(await call(structural_server, "find_symbols", {**PIN, "query": "get"}))
    by_id = {c["canonical_id"]: c for c in body["candidates"]}
    status = {k: v["location"]["status"] for k, v in by_id.items()}
    assert status == {
        "httpx/_client.py#Client.get": "range_unconfirmed",
        "httpx/_transports/asgi.py#A.get": "multiple_occurrences",
        "other/mod.py#get": "unavailable",
    }
    assert by_id["httpx/_transports/asgi.py#A.get"]["location"]["start_line"] is None
    assert by_id["httpx/_client.py#Client.get"]["kind"] is None
    verified = ok(
        await call(structural_server, "find_symbols", {**PIN, "query": "Client"})
    )
    only = verified["candidates"][0]
    assert only["location"]["status"] == "verified_range" and only["kind"] == "class"
    assert verified["resolution"] == "unique"


async def test_no_match_is_a_successful_none(structural_server):
    body = ok(await call(structural_server, "find_symbols", {**PIN, "query": "zzz"}))
    assert (body["resolution"], body["candidate_count"], body["candidates"]) == (
        "none",
        0,
        [],
    )


async def test_paging_continues_through_the_adapters_cursor(structural_server, fake):
    seen, cursor = [], None
    for _ in range(5):
        args = {**PIN, "query": "get", "limit": 1}
        if cursor:
            args["cursor"] = cursor
        body = ok(await call(structural_server, "find_symbols", args))
        seen += [c["canonical_id"] for c in body["candidates"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert seen == [
        "httpx/_client.py#Client.get",
        "httpx/_transports/asgi.py#A.get",
        "other/mod.py#get",
    ]
    # the token the client holds is the adapter's, never the upstream cursor
    upstream = [r.query.get("cursor") for r in symbols_requests(fake)][1]
    assert upstream and upstream != cursor


async def test_a_cursor_is_bound_to_its_query_path_and_tool(structural_server, fake):
    first = ok(
        await call(
            structural_server, "find_symbols", {**PIN, "query": "get", "limit": 1}
        )
    )
    token = first["next_cursor"]
    before = len(fake.requests)
    for args in (
        {"query": "Client", "limit": 1, "cursor": token},
        {"query": "get", "path": "other/mod.py", "limit": 1, "cursor": token},
    ):
        body = failed(await call(structural_server, "find_symbols", {**PIN, **args}))
        assert body["code"] == "invalid_request"
    other_tool = failed(
        await call(
            structural_server,
            "find_files",
            {**PIN, "glob": "**/*", "cursor": token},
        )
    )
    assert other_tool["code"] == "invalid_request"
    assert len(fake.requests) == before
    again = ok(
        await call(
            structural_server,
            "find_symbols",
            {**PIN, "query": "get", "limit": 1, "cursor": token},
        )
    )
    assert again["candidates"]


# --- failures ---


async def test_a_turnover_stops_and_names_no_generation(structural_server, fake):
    fake.current_generation = NEW_GEN_ID
    body = failed(
        await call(structural_server, "find_symbols", {**PIN, "query": "get"})
    )
    assert body["code"] == "approval_superseded"
    assert NEW_GEN_ID not in json.dumps(body)


async def test_unavailable_keeps_only_a_bounded_retry_hint(structural_server, fake):
    def respond(request):
        return fake.error(
            503,
            "unavailable",
            "the graph for /secret/path.py is loading",
            {
                "retry_after_seconds": 12,
                "path": "secret/path.py",
                "current_generation_id": NEW_GEN_ID,
            },
        )

    fake.overrides["symbols"] = respond
    body = failed(
        await call(structural_server, "find_symbols", {**PIN, "query": "get"})
    )
    assert body["code"] == "upstream" and body["upstream_code"] == "unavailable"
    assert body["details"] == {"retry_after_seconds": 12}
    assert "secret" not in json.dumps(body) and NEW_GEN_ID not in json.dumps(body)


@pytest.mark.parametrize("hint", [0, 301, -1, 1.5, True, "12", None])
async def test_a_retry_hint_outside_its_bounds_is_dropped(
    structural_server, fake, hint
):
    fake.overrides["symbols"] = lambda r: fake.error(
        503, "unavailable", details={"retry_after_seconds": hint}
    )
    body = failed(
        await call(structural_server, "find_symbols", {**PIN, "query": "get"})
    )
    assert "retry_after_seconds" not in body["details"]


async def test_resource_limit_keeps_numbers_and_the_limit_name_only(
    structural_server, fake
):
    fake.overrides["symbols"] = lambda r: fake.error(
        413,
        "resource_limit",
        "graph a.py is too big",
        {"limit": "nodes", "measured": 120000, "allowed": 100000, "path": "a.py"},
    )
    body = failed(
        await call(structural_server, "find_symbols", {**PIN, "query": "get"})
    )
    assert body["upstream_code"] == "resource_limit"
    assert body["details"] == {"limit": "nodes", "measured": 120000, "allowed": 100000}


# --- upstream data that must not be trusted (FR-082) ---


def good(fake, query="get", **q):
    params = {"generation_id": GEN_ID, "query": query, **q}
    resp = fake.symbols_response(params, GEN_ID)
    return json.loads(resp.content)


async def serve_mutated(structural_server, fake, mutate, query="get", **args):
    def respond(request):
        body = good(fake, query, **{k: str(v) for k, v in args.items() if k != "path"})
        mutate(body)
        return httpx.Response(200, json=body)

    fake.overrides["symbols"] = respond
    return failed(
        await call(structural_server, "find_symbols", {**PIN, "query": query, **args})
    )


MUTATIONS = {
    "another repository": lambda b: b.update(repo_id=OTHER_REPO_ID),
    "another generation": lambda b: b.update(generation_id=NEW_GEN_ID),
    "envelope of another generation": lambda b: b["envelope"].update(
        generation_id=NEW_GEN_ID
    ),
    "a different query echoed": lambda b: b.update(query="other"),
    "a path filter nobody asked for": lambda b: b.update(path="a.py"),
    "resolution disagrees with the count": lambda b: b.update(resolution="unique"),
    "none with candidates": lambda b: b.update(resolution="none"),
    "more candidates than the count": lambda b: b.update(candidate_count=1),
    "more candidates than the limit": lambda b: b["candidates"].extend(
        b["candidates"][:1] * 12
    ),
    "a continuation with nothing left": lambda b: b.update(
        candidate_count=len(b["candidates"]), next_cursor="abc"
    ),
    "an identity that is not path#symbol": lambda b: b["candidates"][0].update(
        canonical_id="x.py#Client.get"
    ),
    "a name that is not the query": lambda b: b["candidates"][0].update(
        canonical_id="httpx/_client.py#Other", symbol_path="Other"
    ),
    "unordered candidates": lambda b: b["candidates"].reverse(),
    "a duplicated candidate": lambda b: b["candidates"].insert(
        1, dict(b["candidates"][0])
    ),
    "a path with a dot segment": lambda b: b["candidates"][0].update(
        path="../x.py", canonical_id="../x.py#Client.get"
    ),
    "verified without lines": lambda b: b["candidates"][0]["location"].update(
        status="verified_range",
        declaration_check="one_occurrence",
        occurrence_count=1,
        basis="stored_span",
        inventory_coverage="partial",
        start_line=None,
        end_line=None,
    ),
    "a range on a multiple-occurrence symbol": lambda b: b["candidates"][1][
        "location"
    ].update(start_line=1, end_line=2),
    "a kind without an established occurrence": lambda b: b["candidates"][0].update(
        kind="function", kind_basis="declaration_inventory"
    ),
    "an inverted range": lambda b: b["candidates"][0]["location"].update(
        start_line=9, end_line=3
    ),
    "a missing envelope": lambda b: b.pop("envelope"),
    "a missing candidate field": lambda b: b["candidates"][0].pop("location"),
    "a location state outside the vocabulary": lambda b: b["candidates"][0][
        "location"
    ].update(status="exact"),
    # S1 review, finding 4: demonstrable contradictions
    "a verified range from a verified-empty inventory": lambda b: b["candidates"][0][
        "location"
    ].update(
        status="verified_range",
        declaration_check="one_occurrence",
        occurrence_count=1,
        occurrence_count_kind="exact",
        basis="stored_span",
        start_line=3,
        end_line=9,
        inventory_coverage="verified_empty",
    ),
    "one occurrence counted twice": lambda b: b["candidates"][0]["location"].update(
        status="verified_range",
        declaration_check="one_occurrence",
        basis="stored_span",
        occurrence_count=2,
        occurrence_count_kind="exact",
        inventory_coverage="partial",
    ),
    "a scan that stopped early reporting an exact count": lambda b: b["candidates"][0][
        "location"
    ].update(declaration_check="scan_incomplete", occurrence_count=1),
    "a count without saying what it counts": lambda b: b["candidates"][1][
        "location"
    ].update(occurrence_count_kind=None),
    "a kind on a candidate whose occurrence was not established": lambda b: b[
        "candidates"
    ][0].update(kind="method", kind_basis="declaration_inventory"),
    "an unavailable inventory that counted occurrences": lambda b: b["candidates"][2][
        "location"
    ].update(occurrence_count=1, occurrence_count_kind="exact"),
    "an unchecked candidate that has a coverage": lambda b: b["candidates"][2][
        "location"
    ].update(declaration_check="not_checked"),
    "a range with no basis": lambda b: b["candidates"][0]["location"].update(
        basis=None
    ),
    "a multiple-occurrence state with one occurrence": lambda b: b["candidates"][1][
        "location"
    ].update(occurrence_count=1),
    # counts and continuations on the first page
    "everything counted but a continuation offered": lambda b: b.update(
        next_cursor="abc"
    ),
    "a first page that is short with no continuation": lambda b: b.update(
        candidate_count=b["candidate_count"] + 1
    ),
    "a continuation on a page that is not full": lambda b: b.update(
        candidate_count=b["candidate_count"] + 5, next_cursor="abc"
    ),
}


@pytest.mark.parametrize("name", MUTATIONS)
async def test_a_drifted_answer_is_refused_not_relayed(structural_server, fake, name):
    body = await serve_mutated(structural_server, fake, MUTATIONS[name])
    assert body["code"] == "invalid_upstream", name
    assert "candidates" not in body


async def test_a_path_filtered_answer_must_stay_in_that_file(structural_server, fake):
    def respond(request):
        body = good(fake, "get")
        body["path"] = "other/mod.py"  # echoes the filter, but lists another file
        return httpx.Response(200, json=body)

    fake.overrides["symbols"] = respond
    body = failed(
        await call(
            structural_server,
            "find_symbols",
            {**PIN, "query": "get", "path": "other/mod.py"},
        )
    )
    assert body["code"] == "invalid_upstream"


# --- the size budget ---


async def test_an_oversized_answer_is_refused_not_clipped(structural_server, fake):
    def respond(request):
        body = good(fake, "get")
        template = body["candidates"][0]
        items = []
        for i in range(50):
            path = f"{'d' * 400}/{i:03d}.py"
            item = json.loads(json.dumps(template))
            item.update(path=path, canonical_id=f"{path}#get", symbol_path="get")
            items.append(item)
        body.update(candidates=items, candidate_count=50, resolution="ambiguous")
        return httpx.Response(200, json=body)

    fake.overrides["symbols"] = respond
    body = failed(
        await call(
            structural_server, "find_symbols", {**PIN, "query": "get", "limit": 50}
        )
    )
    assert body["code"] == "budget_exceeded" and "candidates" not in body


async def test_only_the_symbols_route_is_requested_and_only_by_get(
    structural_server, fake
):
    ok(await call(structural_server, "find_symbols", {**PIN, "query": "get"}))
    assert {(r.method, r.path.rsplit("/", 1)[-1]) for r in fake.requests} == {
        ("GET", "symbols")
    }


# --- S1 review, finding 3: bodies the real product route produced ---

FIXTURES = Path(__file__).resolve().parents[3] / "frontend" / "fixtures" / "product"
PRODUCT_RESPONSES = sorted(
    p
    for p in FIXTURES.glob("symbols_*.json")
    if json.loads(p.read_text(encoding="utf-8"))["status"] == 200
)


def adopt(value):
    """Re-key a fixture body from the fixtures' own ids to the approved ones."""
    text = json.dumps(value)
    for theirs, ours in (
        ("00000000-0000-4000-8000-000000000001", REPO_ID),
        ("00000000-0000-4000-8000-000000000002", GEN_ID),
    ):
        text = text.replace(theirs, ours)
    return json.loads(text)


def test_the_real_route_produced_fixtures_for_every_location_state():
    names = {p.stem for p in PRODUCT_RESPONSES}
    assert {
        "symbols_ambiguous",
        "symbols_multiple_occurrences",
        "symbols_none",
        "symbols_kind_without_span",
        "symbols_lower_bound",
    } <= names


@pytest.mark.parametrize("path", PRODUCT_RESPONSES, ids=lambda p: p.stem)
async def test_a_response_the_product_route_actually_served_is_accepted(
    structural_server, fake, path
):
    """The adapter must accept what the product produces, including a known kind
    with no source span. These bodies are generated by the route itself and
    pinned by a test in the orchestrator."""
    body = adopt(json.loads(path.read_text(encoding="utf-8"))["body"])
    fake.overrides["symbols"] = lambda request: httpx.Response(200, json=body)
    args = {**PIN, "query": body["query"]}
    if body["path"] is not None:
        args["path"] = body["path"]
    if body["next_cursor"] is not None:
        args["limit"] = len(body["candidates"])
    result = ok(await call(structural_server, "find_symbols", args))
    assert result["candidate_count"] == body["candidate_count"]
    assert [c["canonical_id"] for c in result["candidates"]] == [
        c["canonical_id"] for c in body["candidates"]
    ]


async def test_a_kind_with_no_span_reaches_the_client_intact(structural_server):
    result = ok(
        await call(structural_server, "find_symbols", {**PIN, "query": "Cls.noloc"})
    )
    only = result["candidates"][0]
    assert only["kind"] == "method" and only["kind_basis"] == "declaration_inventory"
    assert only["location"]["status"] == "unavailable"
    assert only["location"]["start_line"] is None


async def test_a_lower_bound_count_reaches_the_client_as_a_lower_bound(
    structural_server, fake
):
    path = FIXTURES / "symbols_lower_bound.json"
    body = adopt(json.loads(path.read_text(encoding="utf-8"))["body"])
    fake.overrides["symbols"] = lambda request: httpx.Response(200, json=body)
    result = ok(
        await call(structural_server, "find_symbols", {**PIN, "query": "Over.m"})
    )
    loc = result["candidates"][0]["location"]
    assert (loc["occurrence_count"], loc["occurrence_count_kind"]) == (2, "at_least")
    assert "lower bound" in json.dumps(result["envelope"]["limitations"])
