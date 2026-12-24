"""get_relationships through the real server and the fake Foundry (spec 028 S2:
T031, T032; FR-020 to FR-025, FR-050, FR-070, FR-080 to FR-084, FR-090)."""

import copy
import json

import httpx
import pytest

from fake_foundry import (
    CLIENT,
    GEN_ID,
    GET,
    NEW_GEN_ID,
    OTHER_REPO_ID,
    REPO_ID,
    SEND,
)
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

TOOL = "get_relationships"
ASGI = "httpx/_transports/asgi.py#A.get"
MOD = "other/mod.py#get"


def rel_requests(fake):
    return [r for r in fake.requests if r.path.endswith("/relationships")]


async def rel(server, **args):
    return await call(server, TOOL, {**PIN, **args})


# --- the structural-metadata approval (FR-080) ---


async def test_refused_before_any_request_without_the_approval(server, fake):
    body = failed(await rel(server, canonical_id=GET))
    assert body["code"] == "denied" and "Structural metadata" in body["message"]
    assert fake.requests == []


async def test_the_refusal_is_identical_whatever_was_asked(server, fake):
    seen = set()
    for args in (
        {**PIN, "canonical_id": GET},
        {"repo_id": OTHER_REPO_ID, "generation_id": NEW_GEN_ID, "canonical_id": "x"},
        {**PIN, "canonical_id": "no/such.py#x", "direction": "incoming"},
    ):
        body = failed(await call(server, TOOL, args))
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
    body = failed(await call(structural_server, TOOL, {**pin, "canonical_id": GET}))
    assert body["code"] == "denied" and fake.requests == []


# --- the request ---


async def test_the_default_request_is_one_get_with_the_documented_defaults(
    structural_server, fake
):
    ok(await rel(structural_server, canonical_id=GET))
    [req] = fake.requests
    assert (req.method, req.path) == (
        "GET",
        f"/v1/product/repos/{REPO_ID}/relationships",
    )
    assert req.query == {
        "generation_id": GEN_ID,
        "canonical_id": GET,
        "direction": "outgoing",
        "relation_types": "CALL",
        "limit": "10",
    }


async def test_types_are_sorted_deduplicated_and_never_expanded(
    structural_server, fake
):
    ok(
        await rel(
            structural_server,
            canonical_id=CLIENT,
            relation_types=["INHERITS", "DEFINES", "INHERITS"],
            direction="outgoing",
            limit=3,
        )
    )
    assert fake.requests[0].query["relation_types"] == "DEFINES,INHERITS"
    assert fake.requests[0].query["limit"] == "3"


@pytest.mark.parametrize(
    "extra",
    [
        {"canonical_id": ""},
        {"canonical_id": "a\x00b"},
        {"canonical_id": "a\nb"},
        {"canonical_id": "x" * 1601},
        {"canonical_id": GET, "direction": "sideways"},
        {"canonical_id": GET, "direction": "OUTGOING"},
        {"canonical_id": GET, "relation_types": []},
        {"canonical_id": GET, "relation_types": ["DOCUMENTS"]},
        {"canonical_id": GET, "relation_types": ["CALL", "DOCUMENTS"]},
        {"canonical_id": GET, "relation_types": ["call"]},
        {"canonical_id": GET, "relation_types": ["CALL"] * 11},
        {"canonical_id": GET, "limit": 0},
        {"canonical_id": GET, "limit": 51},
        {"canonical_id": GET, "cursor": "not-a-token"},
    ],
)
async def test_invalid_input_is_rejected_before_any_request(
    structural_server, fake, extra
):
    body = failed(await rel(structural_server, **extra))
    assert body["code"] == "invalid_request" and fake.requests == []


# --- the answer ---


async def test_outgoing_edges_keep_stored_orientation_and_resolution(
    structural_server,
):
    body = ok(await rel(structural_server, canonical_id=GET))
    assert body["anchor"] == {
        "canonical_id": GET,
        "path": "httpx/_client.py",
        "symbol_path": "Client.get",
    }
    assert body["total_edges"] == 2 and body["limited_visibility"] is False
    first, second = body["edges"]
    assert (first["from_id"], first["to_id"]) == (GET, "EXTERNAL_SYMBOL:client.request")
    assert first["target_resolution"] == "unresolved_name"
    assert (first["symbolic_label"], first["to_path"]) == ("client.request", None)
    assert first["evidence"]["call_sites"] == [12, 12, 14]
    assert first["evidence"]["confidence"] == 0.0  # stored, so relayed
    assert second["to_id"] == SEND and second["target_resolution"] == "indexed_target"
    assert body["pin"]["generation_id"] == GEN_ID and body["ok"] is True


async def test_incoming_keeps_the_callers_orientation_and_the_site_cap(
    structural_server,
):
    body = ok(await rel(structural_server, canonical_id=GET, direction="incoming"))
    assert [(e["from_id"], e["to_id"]) for e in body["edges"]] == [
        (ASGI, GET),
        (MOD, GET),
    ]
    capped = body["edges"][0]["evidence"]
    assert len(capped["call_sites"]) == 64
    assert (capped["call_site_count"], capped["call_sites_truncated"]) == (70, True)


async def test_each_type_carries_only_its_own_evidence(structural_server):
    inherits = ok(
        await rel(structural_server, canonical_id=CLIENT, relation_types=["INHERITS"])
    )["edges"][0]
    assert inherits["evidence"]["bases"] == ["Base"] and inherits["to_path"] is None
    defines = ok(
        await rel(structural_server, canonical_id=CLIENT, relation_types=["DEFINES"])
    )["edges"][0]
    assert defines["evidence"] == {} and defines["to_id"] == GET
    imports = ok(
        await rel(
            structural_server,
            canonical_id="httpx/_client.py",
            relation_types=["IMPORTS"],
        )
    )["edges"][0]
    assert imports["target_resolution"] == "unresolved_import_root"
    assert imports["symbolic_label"] == "ssl"


async def test_an_empty_selection_is_a_successful_empty_answer(structural_server):
    body = ok(await rel(structural_server, canonical_id=SEND))
    assert (body["total_edges"], body["edges"]) == (0, [])


async def test_an_unknown_anchor_is_the_products_not_found(structural_server):
    body = failed(await rel(structural_server, canonical_id="zz.py#nothing"))
    assert body["code"] == "upstream" and body["upstream_code"] == "not_found"
    assert "zz.py" not in json.dumps(body)


# --- paging and continuations (FR-070) ---


async def test_paging_walks_every_edge_through_the_adapters_cursor(
    structural_server, fake
):
    seen, cursor = [], None
    for _ in range(5):
        args = {"canonical_id": GET, "direction": "incoming", "limit": 1}
        if cursor:
            args["cursor"] = cursor
        body = ok(await rel(structural_server, **args))
        assert body["total_edges"] == 2
        seen += [e["from_id"] for e in body["edges"]]
        cursor = body["next_cursor"]
        if not cursor:
            break
    assert seen == [ASGI, MOD]
    upstream = [r.query.get("cursor") for r in rel_requests(fake)][1]
    assert upstream and upstream != cursor  # the client holds the adapter's token


async def test_a_cursor_is_bound_to_anchor_direction_types_and_tool(
    structural_server, fake
):
    base = {"canonical_id": GET, "direction": "incoming", "limit": 1}
    token = ok(await rel(structural_server, **base))["next_cursor"]
    before = len(fake.requests)
    for change in (
        {"canonical_id": CLIENT},
        {"direction": "outgoing"},
        {"relation_types": ["CALL", "DEFINES"]},
    ):
        body = failed(
            await rel(structural_server, **{**base, **change, "cursor": token})
        )
        assert body["code"] == "invalid_request"
    other_tool = failed(
        await call(
            structural_server,
            "find_symbols",
            {**PIN, "query": "get", "cursor": token},
        )
    )
    assert other_tool["code"] == "invalid_request"
    assert len(fake.requests) == before
    assert ok(await rel(structural_server, **base, cursor=token))["edges"]


async def test_a_symbols_cursor_cannot_be_used_here(structural_server):
    first = ok(
        await call(
            structural_server, "find_symbols", {**PIN, "query": "get", "limit": 1}
        )
    )
    body = failed(
        await rel(structural_server, canonical_id=GET, cursor=first["next_cursor"])
    )
    assert body["code"] == "invalid_request"


# --- failures ---


async def test_a_turnover_stops_and_names_no_generation(structural_server, fake):
    fake.current_generation = NEW_GEN_ID
    body = failed(await rel(structural_server, canonical_id=GET))
    assert body["code"] == "approval_superseded"
    assert NEW_GEN_ID not in json.dumps(body)


async def test_unavailable_keeps_only_a_bounded_retry_hint(structural_server, fake):
    fake.overrides["relationships"] = lambda r: fake.error(
        503,
        "unavailable",
        "the graph for /secret/path.py is loading",
        {"retry_after_seconds": 12, "path": "secret/path.py"},
    )
    body = failed(await rel(structural_server, canonical_id=GET))
    assert body["details"] == {"retry_after_seconds": 12}
    assert "secret" not in json.dumps(body)


async def test_resource_limit_keeps_numbers_and_the_limit_name_only(
    structural_server, fake
):
    fake.overrides["relationships"] = lambda r: fake.error(
        413,
        "resource_limit",
        "hub a.py#x is too big",
        {"limit": "edges", "measured": 30000, "allowed": 20000, "path": "a.py"},
    )
    body = failed(await rel(structural_server, canonical_id=GET))
    assert body["details"] == {"limit": "edges", "measured": 30000, "allowed": 20000}


async def test_a_stale_answer_from_upstream_stops(structural_server, fake):
    fake.overrides["relationships"] = lambda r: fake.stale(GEN_ID)
    body = failed(await rel(structural_server, canonical_id=GET))
    assert body["code"] == "approval_superseded"


# --- upstream data that must not be trusted (FR-084) ---


def good(fake, **q):
    params = {"generation_id": GEN_ID, "canonical_id": GET, **q}
    return json.loads(fake.relationships_response(params, GEN_ID).content)


async def serve_mutated(structural_server, fake, mutate, args=None):
    args = args or {}

    def respond(request):
        body = good(fake, **{k: str(v) for k, v in args.items()})
        mutate(body)
        return httpx.Response(200, json=body)

    fake.overrides["relationships"] = respond
    return failed(await rel(structural_server, **{"canonical_id": GET, **args}))


def first_edge(b):
    return b["edges"][0]


MUTATIONS = {
    "another repository": lambda b: b.update(repo_id=OTHER_REPO_ID),
    "another generation": lambda b: b.update(generation_id=NEW_GEN_ID),
    "envelope of another generation": lambda b: b["envelope"].update(
        generation_id=NEW_GEN_ID
    ),
    "another anchor": lambda b: b["anchor"].update(canonical_id=SEND),
    "anchor path that disagrees": lambda b: b["anchor"].update(path="other.py"),
    "another direction echoed": lambda b: b.update(direction="incoming"),
    "types not echoed": lambda b: b.update(relation_types=["CALL", "DEFINES"]),
    "an edge of a type nobody asked for": lambda b: first_edge(b).update(
        relation_type="DEFINES", evidence={}
    ),
    "an edge not around the anchor": lambda b: first_edge(b).update(from_id=SEND),
    "orientation reversed": lambda b: first_edge(b).update(from_id="x", to_id=GET),
    "a placeholder as the source": lambda b: first_edge(b).update(
        from_id="EXTERNAL_SYMBOL:x", from_path=None
    ),
    "resolution that contradicts the placeholder": lambda b: first_edge(b).update(
        target_resolution="indexed_target"
    ),
    "a label that is not the stored name": lambda b: first_edge(b).update(
        symbolic_label="other"
    ),
    "a placeholder with a path": lambda b: first_edge(b).update(to_path="a.py"),
    "an indexed target without a path": lambda b: b["edges"][1].update(to_path=None),
    "a path that does not hold the identity": lambda b: b["edges"][1].update(
        to_path="elsewhere.py"
    ),
    "a path with a dot segment": lambda b: b["edges"][1].update(
        to_path="../x.py", to_id="../x.py#y"
    ),
    "a record count under one": lambda b: first_edge(b).update(stored_record_count=0),
    "more edges than the total": lambda b: b.update(total_edges=1),
    "no continuation on a short first page": lambda b: b.update(total_edges=11),
    "a continuation on a complete page": lambda b: b.update(next_cursor="abc"),
    "edges out of order": lambda b: b["edges"].reverse(),
    "a repeated edge": lambda b: b["edges"].append(copy.deepcopy(b["edges"][0])),
    "call sites without their count": lambda b: first_edge(b)["evidence"].pop(
        "call_site_count"
    ),
    "a count that disagrees with the list": lambda b: first_edge(b)["evidence"].update(
        call_site_count=9
    ),
    "a truncation flag without a truncation": lambda b: first_edge(b)[
        "evidence"
    ].update(call_sites_truncated=True),
    "a line below one": lambda b: first_edge(b)["evidence"].update(call_sites=[0]),
    "confidence out of range": lambda b: first_edge(b)["evidence"].update(
        confidence=1.5
    ),
    "another type's evidence": lambda b: first_edge(b)["evidence"].update(
        method_name="run"
    ),
    "evidence on DEFINES": lambda b: b.update(
        edges=[{**first_edge(b), "relation_type": "DEFINES"}]
    ),
    "a missing visibility flag": lambda b: b.pop("limited_visibility"),
    "a missing evidence object": lambda b: first_edge(b).pop("evidence"),
}


@pytest.mark.parametrize("name", MUTATIONS)
async def test_an_answer_that_cannot_be_true_is_refused(structural_server, fake, name):
    body = await serve_mutated(structural_server, fake, MUTATIONS[name])
    assert body["code"] == "invalid_upstream", name


async def test_a_page_that_stops_short_is_refused(structural_server, fake):
    def cut(b):
        b["edges"] = b["edges"][:1]

    body = await serve_mutated(structural_server, fake, cut)
    assert body["code"] == "invalid_upstream"


async def test_unknown_upstream_fields_are_dropped_never_relayed(
    structural_server, fake
):
    def plant(b):
        b["pin"] = {"repo_id": "x"}
        b["ok"] = False
        b["secret"] = "PLANTED"
        first_edge(b)["secret"] = "PLANTED"
        first_edge(b)["evidence"]["provenance"] = {"k": "PLANTED"}

    def respond(request):
        body = good(fake)
        plant(body)
        return httpx.Response(200, json=body)

    fake.overrides["relationships"] = respond
    body = ok(await rel(structural_server, canonical_id=GET))
    assert "PLANTED" not in json.dumps(body)
    assert body["pin"]["repo_id"] == REPO_ID and body["ok"] is True


# --- review findings on 8f6a08e -------------------------------------------------

from fake_foundry import _edge_record  # noqa: E402


def full_body(
    fake, anchor, edges, *, direction="outgoing", types=("CALL",), total=None
):
    """A complete, valid answer for `anchor` with exactly `edges` (records)."""
    path = anchor.split("#", 1)[0]
    symbol = anchor.split("#", 1)[1] if "#" in anchor else None
    return {
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": None,
        "anchor": {"canonical_id": anchor, "path": path, "symbol_path": symbol},
        "direction": direction,
        "relation_types": sorted(types),
        "total_edges": len(edges) if total is None else total,
        "edges": edges,
        "limited_visibility": False,
        "next_cursor": None,
        "envelope": fake.envelope(GEN_ID),
    }


async def serve(structural_server, fake, make_body, **args):
    """Call the tool against an upstream that answers `make_body(limit)`."""

    def respond(request):
        limit = int(request.url.params.get("limit", "10"))
        return httpx.Response(200, json=make_body(limit))

    fake.overrides["relationships"] = respond
    return await rel(structural_server, **args)


def one_edge(frm, to, rel_type="CALL", evidence=None, **over):
    record = _edge_record(frm, to, rel_type, evidence or {})
    record.update(over)
    return record


# 1. a placeholder is what Foundry says it is, not what its name looks like


async def test_files_whose_names_start_with_external_are_ordinary_nodes(
    structural_server, fake
):
    callee = "EXTERNAL_tools.py#run"
    incoming = full_body(
        fake,
        GET,
        [
            one_edge(
                callee,
                GET,
                evidence={
                    "call_sites": [4],
                    "call_site_count": 1,
                    "call_sites_truncated": False,
                },
            )
        ],
        direction="incoming",
    )
    body = ok(
        await serve(
            structural_server,
            fake,
            lambda n: incoming,
            canonical_id=GET,
            direction="incoming",
        )
    )
    assert body["edges"][0]["from_id"] == callee
    outgoing = full_body(fake, callee, [one_edge(callee, GET)])
    body = ok(
        await serve(structural_server, fake, lambda n: outgoing, canonical_id=callee)
    )
    assert body["anchor"]["path"] == "EXTERNAL_tools.py"
    file_anchor = full_body(
        fake,
        "EXTERNAL_tools.py",
        [one_edge("EXTERNAL_tools.py", callee, "DEFINES")],
        types=("DEFINES",),
    )
    ok(
        await serve(
            structural_server,
            fake,
            lambda n: file_anchor,
            canonical_id="EXTERNAL_tools.py",
            relation_types=["DEFINES"],
        )
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.update(
            to_id="EXTERNAL_tools.py#x", to_path=None
        ),  # no path, no prefix
        lambda e: e.update(
            to_path="EXTERNAL_SYMBOL:client.request"
        ),  # a path on a placeholder
        lambda e: e.update(target_resolution="indexed_target"),
    ],
)
async def test_a_placeholder_must_carry_the_stored_prefix_and_no_path(
    structural_server, fake, mutate
):
    edge = one_edge(GET, "EXTERNAL_SYMBOL:client.request")
    mutate(edge)
    body = full_body(fake, GET, [edge])
    result = await serve(structural_server, fake, lambda n: body, canonical_id=GET)
    assert failed(result)["code"] == "invalid_upstream"


# 2. upstream evidence is validated strictly


def calls(sites, count=None, truncated=False, **more):
    return {
        "call_sites": sites,
        "call_site_count": len(sites) if count is None else count,
        "call_sites_truncated": truncated,
        **more,
    }


OVER_CAP = {
    "65 sites flagged truncated": ("CALL", calls(list(range(1, 66)), 70, True)),
    "65 sites, none flagged": ("CALL", calls(list(range(1, 66)))),
    "65 imports flagged truncated": (
        "IMPORTS",
        {
            "imports": [{"name": f"n{i}", "alias": None} for i in range(65)],
            "import_count": 70,
            "imports_truncated": True,
        },
    ),
    "65 imports, none flagged": (
        "IMPORTS",
        {
            "imports": [{"name": f"n{i}", "alias": None} for i in range(65)],
            "import_count": 65,
            "imports_truncated": False,
        },
    ),
    "65 bases flagged truncated": (
        "INHERITS",
        {
            "bases": [f"B{i}" for i in range(65)],
            "base_count": 70,
            "bases_truncated": True,
        },
    ),
    "a truncated list under the cap": (
        "CALL",
        calls([1, 2, 3], 9, True),
    ),
}

NULLS = {
    "null confidence": ("CALL", calls([1], confidence=None)),
    "null call_sites": ("CALL", {"call_sites": None}),
    "null count": ("CALL", {**calls([1]), "call_site_count": None}),
    "null truncated": ("CALL", {**calls([1]), "call_sites_truncated": None}),
    "null imports": ("IMPORTS", {"imports": None}),
    "null bases": ("INHERITS", {"bases": None, "confidence": 1.0}),
    "null method_name": ("OVERRIDES", {"method_name": None}),
}

GROUPS = {
    "a flag without its list": ("CALL", {"call_sites_truncated": False}),
    "a count without its list": ("CALL", {"call_site_count": 1}),
    "imports without a count": (
        "IMPORTS",
        {"imports": [{"name": "a", "alias": None}], "imports_truncated": False},
    ),
    "a base count alone": ("INHERITS", {"base_count": 1}),
    "an empty import name": (
        "IMPORTS",
        {
            "imports": [{"name": "", "alias": None}],
            "import_count": 1,
            "imports_truncated": False,
        },
    ),
    "an empty import alias": (
        "IMPORTS",
        {
            "imports": [{"name": "a", "alias": ""}],
            "import_count": 1,
            "imports_truncated": False,
        },
    ),
    "an empty base": (
        "INHERITS",
        {"bases": [""], "base_count": 1, "bases_truncated": False},
    ),
    "an empty method name": ("OVERRIDES", {"method_name": ""}),
    "imports evidence on a call": (
        "CALL",
        {"imports": [], "import_count": 0, "imports_truncated": False},
    ),
    "evidence on DEFINES": ("DEFINES", {"confidence": 1.0}),
}


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(item, id=item[0])
        for item in [*OVER_CAP.items(), *NULLS.items(), *GROUPS.items()]
    ],
)
async def test_evidence_that_cannot_be_true_is_refused(structural_server, fake, case):
    name, (rel_type, evidence) = case
    target = "EXTERNAL_MODULE:os" if rel_type == "IMPORTS" else SEND
    edge = one_edge(GET, target, rel_type, evidence)
    body = full_body(fake, GET, [edge], types=(rel_type,))
    result = await serve(
        structural_server,
        fake,
        lambda n: body,
        canonical_id=GET,
        relation_types=[rel_type],
    )
    assert failed(result)["code"] == "invalid_upstream", name


async def test_the_same_evidence_without_the_defect_is_accepted(
    structural_server, fake
):
    for rel_type, evidence, target in (
        ("CALL", calls(list(range(1, 65)), 70, True), SEND),
        (
            "IMPORTS",
            {
                "imports": [{"name": "a", "alias": "b"}],
                "import_count": 1,
                "imports_truncated": False,
            },
            "EXTERNAL_MODULE:os",
        ),
        (
            "INHERITS",
            {
                "bases": ["B"],
                "base_count": 1,
                "bases_truncated": False,
                "confidence": 0.0,
            },
            "EXTERNAL_SYMBOL:B",
        ),
        ("OVERRIDES", {"method_name": "run"}, SEND),
    ):
        body = full_body(
            fake, GET, [one_edge(GET, target, rel_type, evidence)], types=(rel_type,)
        )
        ok(
            await serve(
                structural_server,
                fake,
                lambda n: body,
                canonical_id=GET,
                relation_types=[rel_type],
            )
        )


# 2b. endpoint paths cannot contradict the anchor


async def test_the_anchor_side_path_must_be_the_anchors_own_path(
    structural_server, fake
):
    # `docs/a#b.py#Foo.bar` lives in `docs/a#b.py`; a path of `docs/a` is a prefix
    # of the identity and still wrong.
    anchor = "docs/a#b.py#Foo.bar"
    good_edge = one_edge(anchor, SEND, from_path="docs/a#b.py")
    bad_edge = one_edge(anchor, SEND, from_path="docs/a")
    for edge, expected in ((good_edge, True), (bad_edge, False)):
        body = full_body(fake, anchor, [edge])
        body["anchor"].update(path="docs/a#b.py", symbol_path="Foo.bar")
        result = await serve(
            structural_server, fake, lambda n: body, canonical_id=anchor
        )
        assert (result.is_error is False) is expected


@pytest.mark.parametrize("field", ["from_path", "to_path"])
async def test_a_path_that_contradicts_its_own_identity_is_refused(
    structural_server, fake, field
):
    edge = one_edge(GET, SEND)
    edge[field] = "elsewhere/other.py"
    body = full_body(fake, GET, [edge])
    assert (
        failed(await serve(structural_server, fake, lambda n: body, canonical_id=GET))[
            "code"
        ]
        == "invalid_upstream"
    )


async def test_incoming_the_anchors_own_side_is_the_target(structural_server, fake):
    edge = one_edge(MOD, GET, to_path="other/mod.py")  # the anchor is in _client.py
    body = full_body(fake, GET, [edge], direction="incoming")
    result = await serve(
        structural_server, fake, lambda n: body, canonical_id=GET, direction="incoming"
    )
    assert failed(result)["code"] == "invalid_upstream"


# 3. recovery advice accounts for both budgets, and for one edge


def big_edges(count, size, *, quotes=False):
    """`count` outgoing CALL edges to placeholders with `size`-character names."""
    char = '"' if quotes else "x"
    edges = []
    for i in range(count):
        label = f"{i:02d}" + char * size
        edges.append(one_edge(GET, f"EXTERNAL_SYMBOL:{label}", evidence={}))
    return sorted(edges, key=lambda e: e["to_id"])


def pager(fake, edges):
    def make(limit):
        page = edges[:limit]
        body = full_body(fake, GET, page, total=len(edges))
        body["next_cursor"] = "abc" if limit < len(edges) else None
        return body

    return make


async def assert_advice_fits(structural_server, fake, edges, budget_name):
    make = pager(fake, edges)
    refused = failed(
        await serve(structural_server, fake, make, canonical_id=GET, limit=len(edges))
    )
    assert refused["code"] == "budget_exceeded"
    assert refused["details"]["budget"] == budget_name
    advice = refused["recovery"]
    assert advice.startswith("Use limit ") and advice.endswith(" or smaller.")
    fit = int(advice.split()[2])
    assert 1 <= fit < len(edges)
    page = ok(await serve(structural_server, fake, make, canonical_id=GET, limit=fit))
    assert len(page["edges"]) == fit  # the advised limit really is delivered
    return fit


async def test_evidence_budget_advice_names_a_limit_that_delivers(
    structural_server, fake
):
    fit = await assert_advice_fits(
        structural_server, fake, big_edges(6, 4000), "evidence"
    )
    assert fit == 2


async def test_complete_response_budget_advice_names_a_limit_that_delivers(
    structural_server, fake
):
    # Quotes are escaped again in the text copy of the answer: the evidence fits
    # 24 KiB while the complete response does not fit 64 KiB.
    await assert_advice_fits(
        structural_server, fake, big_edges(4, 1400, quotes=True), "total"
    )


async def test_one_oversized_edge_gets_no_advice_to_shrink(structural_server, fake):
    edges = big_edges(1, 30_000)
    refused = failed(
        await serve(
            structural_server, fake, pager(fake, edges), canonical_id=GET, limit=10
        )
    )
    assert refused["code"] == "budget_exceeded"
    assert "no smaller limit helps" in refused["recovery"]
    assert "Use limit" not in refused["recovery"]


async def test_a_page_whose_first_edge_alone_is_too_large_gets_no_limit_advice(
    structural_server, fake
):
    edges = big_edges(3, 30_000)
    refused = failed(
        await serve(
            structural_server, fake, pager(fake, edges), canonical_id=GET, limit=3
        )
    )
    assert "no smaller limit helps" in refused["recovery"]
