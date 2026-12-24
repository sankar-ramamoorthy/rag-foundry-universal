"""trace_symbol through the real server and the fake Foundry (spec 028 S3: T040,
T041; FR-030 to FR-034, FR-050, FR-070, FR-080 to FR-084, FR-090)."""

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

TOOL = "trace_symbol"
ASGI = "httpx/_transports/asgi.py#A.get"
MOD = "other/mod.py#get"


async def trace(server, **args):
    return await call(server, TOOL, {**PIN, **args})


# --- the structural-metadata approval (FR-080) ---


async def test_refused_before_any_request_without_the_approval(server, fake):
    body = failed(await trace(server, canonical_id=GET))
    assert body["code"] == "denied" and "Structural metadata" in body["message"]
    assert fake.requests == []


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
    ok(await trace(structural_server, canonical_id=GET))
    [req] = fake.requests
    assert (req.method, req.path) == ("GET", f"/v1/product/repos/{REPO_ID}/trace")
    assert req.query == {
        "generation_id": GEN_ID,
        "canonical_id": GET,
        "direction": "outgoing",
        "relation_types": "CALL",
        "max_depth": "2",
        "max_nodes": "12",
    }


async def test_limits_and_types_are_passed_as_asked_and_types_are_never_expanded(
    structural_server, fake
):
    ok(
        await trace(
            structural_server,
            canonical_id=CLIENT,
            relation_types=["INHERITS", "DEFINES", "INHERITS"],
            max_depth=6,
            max_nodes=30,
        )
    )
    q = fake.requests[0].query
    assert q["relation_types"] == "DEFINES,INHERITS"
    assert (q["max_depth"], q["max_nodes"]) == ("6", "30")


@pytest.mark.parametrize(
    "extra",
    [
        {"canonical_id": ""},
        {"canonical_id": "a\x00b"},
        {"canonical_id": GET, "direction": "sideways"},
        {"canonical_id": GET, "relation_types": []},
        {"canonical_id": GET, "relation_types": ["DOCUMENTS"]},
        {"canonical_id": GET, "max_depth": 0},
        {"canonical_id": GET, "max_depth": 7},
        {"canonical_id": GET, "max_nodes": 0},
        {"canonical_id": GET, "max_nodes": 31},
    ],
)
async def test_invalid_input_is_rejected_before_any_request(
    structural_server, fake, extra
):
    result = await trace(structural_server, **extra)
    assert result.is_error
    assert fake.requests == []


async def test_there_is_no_paging_parameter_and_none_is_forwarded(
    structural_server, fake
):
    ok(await trace(structural_server, canonical_id=GET, limit=5, cursor="abc"))
    assert not {"limit", "cursor"} & set(fake.requests[0].query)


# --- the answer ---


async def test_a_trace_is_a_first_discovery_tree_with_gaps_as_gaps(structural_server):
    body = ok(await trace(structural_server, canonical_id=GET))
    assert [h["node"]["canonical_id"] for h in body["hops"]] == [SEND]
    hop = body["hops"][0]
    assert (hop["depth"], hop["parent_id"]) == (1, GET)
    assert hop["edge"]["evidence"]["call_sites"] == [979]
    assert body["gaps"] == [
        {
            "parent_id": GET,
            "relation_type": "CALL",
            "reason": "unresolved_name",
            "symbolic_label": "client.request",
            "call_sites": [12, 12, 14],
            "call_site_count": 3,
            "call_sites_truncated": False,
        }
    ]
    assert "next_cursor" not in body  # no continuation
    assert body["pin"]["generation_id"] == GEN_ID
    assert body["limits"] == {"max_depth": 2, "max_nodes": 12, "max_gaps": 50}
    assert not (body["depth_limited"] or body["truncated"] or body["gaps_truncated"])


async def test_incoming_keeps_the_stored_orientation(structural_server):
    body = ok(await trace(structural_server, canonical_id=GET, direction="incoming"))
    assert {h["node"]["canonical_id"] for h in body["hops"]} == {MOD, ASGI}
    assert all(h["edge"]["to_id"] == GET for h in body["hops"])
    assert body["gaps"] == []


async def test_the_node_limit_and_the_depth_limit_are_reported_separately(
    structural_server,
):
    capped = ok(
        await trace(
            structural_server, canonical_id=GET, direction="incoming", max_nodes=1
        )
    )
    assert capped["truncated"] is True and len(capped["hops"]) == 1
    shallow = ok(
        await trace(
            structural_server,
            canonical_id=CLIENT,
            relation_types=["CALL", "DEFINES"],
            max_depth=1,
            max_nodes=30,
        )
    )
    assert shallow["depth_limited"] is True and shallow["truncated"] is False


async def test_an_unresolved_import_is_a_gap_without_call_sites(structural_server):
    body = ok(
        await trace(
            structural_server,
            canonical_id="httpx/_client.py",
            relation_types=["IMPORTS"],
        )
    )
    [gap] = body["gaps"]
    assert gap["reason"] == "unresolved_import_root" and gap["symbolic_label"] == "ssl"
    assert not {"call_sites", "call_site_count"} & set(gap)
    assert body["hops"] == []


async def test_an_unknown_anchor_is_the_products_not_found(structural_server):
    body = failed(await trace(structural_server, canonical_id="no/such.py#x"))
    assert body["code"] == "upstream" and body["upstream_code"] == "not_found"
    assert "no/such.py" not in json.dumps(body)


# --- failures ---


async def test_a_turnover_stops_and_names_no_generation(structural_server, fake):
    fake.current_generation = NEW_GEN_ID
    body = failed(await trace(structural_server, canonical_id=GET))
    assert body["code"] == "approval_superseded"
    assert NEW_GEN_ID not in json.dumps(body)


async def test_unavailable_keeps_only_a_bounded_retry_hint(structural_server, fake):
    fake.overrides["trace"] = lambda r: fake.error(
        503,
        "unavailable",
        "the graph for /secret/path.py is loading",
        {"retry_after_seconds": 9, "path": "secret/path.py"},
    )
    body = failed(await trace(structural_server, canonical_id=GET))
    assert body["details"] == {"retry_after_seconds": 9}


async def test_resource_limit_keeps_numbers_and_the_limit_name_only(
    structural_server, fake
):
    fake.overrides["trace"] = lambda r: fake.error(
        413,
        "resource_limit",
        "hub a.py#x is too big",
        {"limit": "edges", "measured": 200000, "allowed": 100000, "path": "a.py"},
    )
    body = failed(await trace(structural_server, canonical_id=GET))
    assert body["details"] == {"limit": "edges", "measured": 200000, "allowed": 100000}


# --- upstream data that must not be trusted (FR-084) ---


def good(fake, **q):
    params = {"generation_id": GEN_ID, "canonical_id": GET, **q}
    return json.loads(fake.trace_response(params, GEN_ID).content)


def chain(fake):
    """A start with two hops and a second-level hop, for ordering mutations."""
    body = good(fake, direction="incoming", max_depth="3", max_nodes="12")
    return body


async def serve_mutated(structural_server, fake, mutate, args=None):
    args = args or {}

    def respond(request):
        body = good(fake, **{k: str(v) for k, v in args.items()})
        mutate(body)
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond
    return failed(await trace(structural_server, **{"canonical_id": GET, **args}))


def hop0(b):
    return b["hops"][0]


def gap0(b):
    return b["gaps"][0]


def second_level(b):
    """Make the second hop a child of the first, one level down."""
    b["hops"][1].update(depth=2, parent_id=hop0(b)["node"]["canonical_id"])
    b["hops"][1]["edge"].update(to_id=hop0(b)["node"]["canonical_id"])


MUTATIONS = {
    "another repository": lambda b: b.update(repo_id=OTHER_REPO_ID),
    "another generation": lambda b: b.update(generation_id=NEW_GEN_ID),
    "envelope of another generation": lambda b: b["envelope"].update(
        generation_id=NEW_GEN_ID
    ),
    "another start": lambda b: b["start"].update(canonical_id=SEND),
    "a start path that disagrees": lambda b: b["start"].update(path="other.py"),
    "another direction echoed": lambda b: b.update(direction="incoming"),
    "types not echoed": lambda b: b.update(relation_types=["CALL", "DEFINES"]),
    "other depth limit echoed": lambda b: b["limits"].update(max_depth=3),
    "other node limit echoed": lambda b: b["limits"].update(max_nodes=25),
    "other gap limit echoed": lambda b: b["limits"].update(max_gaps=99),
    "a hop deeper than the depth limit": lambda b: hop0(b).update(depth=3),
    "a hop at depth zero": lambda b: hop0(b).update(depth=0),
    "a hop whose parent was never reached": lambda b: hop0(b).update(parent_id="x"),
    "a hop whose edge is not from its parent": lambda b: hop0(b)["edge"].update(
        from_id=SEND
    ),
    "a hop whose edge does not reach its node": lambda b: hop0(b)["edge"].update(
        to_id=ASGI
    ),
    "the start returned as a hop": lambda b: hop0(b)["node"].update(
        canonical_id=GET, path="httpx/_client.py", symbol_path="Client.get"
    ),
    "a hop identity that is not its path and symbol": lambda b: hop0(b)["node"].update(
        symbol_path="other"
    ),
    "a hop path with a dot segment": lambda b: hop0(b)["node"].update(
        canonical_id="../x.py#y", path="../x.py", symbol_path="y"
    ),
    "a hop edge of a type nobody asked for": lambda b: hop0(b)["edge"].update(
        relation_type="DEFINES", evidence={}
    ),
    "a hop edge with impossible evidence": lambda b: hop0(b)["edge"]["evidence"].update(
        call_sites=[0]
    ),
    "a null in hop evidence": lambda b: hop0(b)["edge"]["evidence"].update(
        confidence=None
    ),
    "more hops than the node limit": lambda b: b["limits"].update(max_nodes=0),
    "truncated without the cap reached": lambda b: b.update(truncated=True),
    "gaps truncated without the cap reached": lambda b: b.update(gaps_truncated=True),
    "a gap whose parent was never reached": lambda b: gap0(b).update(parent_id="x"),
    "a gap of a type nobody asked for": lambda b: gap0(b).update(
        relation_type="IMPORTS"
    ),
    "a gap without its name": lambda b: gap0(b).pop("symbolic_label"),
    "a gap with an empty name": lambda b: gap0(b).update(symbolic_label=""),
    "a gap with a reason that is not one": lambda b: gap0(b).update(reason="external"),
    "gap sites without their count": lambda b: gap0(b).pop("call_site_count"),
    "gap sites over the cap": lambda b: gap0(b).update(
        call_sites=list(range(1, 66)), call_site_count=65
    ),
    "a gap line below one": lambda b: gap0(b).update(call_sites=[0, 1, 2]),
    "a missing flag": lambda b: b.pop("depth_limited"),
}


@pytest.mark.parametrize("name", MUTATIONS)
async def test_an_answer_that_cannot_be_true_is_refused(structural_server, fake, name):
    body = await serve_mutated(structural_server, fake, MUTATIONS[name])
    assert body["code"] == "invalid_upstream", name


async def test_a_gap_found_below_the_depth_limit_is_refused(structural_server, fake):
    # With max_depth 1 only the start is expanded: a gap whose parent is the hop
    # (depth 1) could not have been found.
    body = await serve_mutated(
        structural_server,
        fake,
        lambda b: gap0(b).update(parent_id=hop0(b)["node"]["canonical_id"]),
        {"max_depth": 1},
    )
    assert body["code"] == "invalid_upstream"


async def test_gaps_on_an_incoming_trace_are_refused(structural_server, fake):
    def add(b):
        b["gaps"] = [copy.deepcopy(gap0(good(fake)))]

    body = await serve_mutated(structural_server, fake, add, {"direction": "incoming"})
    assert body["code"] == "invalid_upstream"


async def test_breadth_first_order_is_enforced(structural_server, fake):
    def swap(b):
        b["hops"].reverse()
        b["hops"][0]["depth"] = 1

    # a child listed before its parent is reached cannot be a first-discovery tree
    def child_first(b):
        second_level(b)
        b["hops"].reverse()

    body = await serve_mutated(
        structural_server,
        fake,
        child_first,
        {"direction": "incoming", "max_depth": 3},
    )
    assert body["code"] == "invalid_upstream"


async def test_a_second_level_is_accepted_when_it_is_consistent(
    structural_server, fake
):
    def nest(b):
        second_level(b)

    def respond(request):
        body = good(fake, direction="incoming", max_depth="3")
        nest(body)
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond
    result = ok(
        await trace(
            structural_server, canonical_id=GET, direction="incoming", max_depth=3
        )
    )
    assert [h["depth"] for h in result["hops"]] == [1, 2]


async def test_a_node_reached_twice_is_refused(structural_server, fake):
    def twice(b):
        b["hops"].append(copy.deepcopy(hop0(b)))

    body = await serve_mutated(
        structural_server, fake, twice, {"direction": "incoming"}
    )
    assert body["code"] == "invalid_upstream"


async def test_unknown_upstream_fields_are_dropped_never_relayed(
    structural_server, fake
):
    def plant(request):
        body = good(fake)
        body["secret"] = "x"
        body["hops"][0]["extra"] = "y"
        body["gaps"][0]["planted"] = "z"
        body["pin"] = {"repo_id": "x"}
        body["ok"] = False
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = plant
    out = ok(await trace(structural_server, canonical_id=GET))
    text = json.dumps(out)
    for marker in ("secret", '"extra"', "planted"):
        assert marker not in text
    assert out["pin"]["repo_id"] == REPO_ID


# --- the budget (FR-090) ---


def big_body(fake, hops, width, parent=GET):
    """A start with `hops` first-level hops whose identities are `width` long."""
    body = good(fake)
    body["limits"]["max_nodes"] = 30
    body["gaps"] = []
    body["hops"] = []
    for i in range(hops):
        node = f"httpx/{i:02d}{'x' * width}.py#f"
        path = node.split("#", 1)[0]
        body["hops"].append(
            {
                "depth": 1,
                "parent_id": parent,
                "node": {"canonical_id": node, "path": path, "symbol_path": "f"},
                "edge": {
                    "from_id": parent,
                    "relation_type": "CALL",
                    "to_id": node,
                    "evidence": {},
                },
            }
        )
    return body


def serve_big(fake, hops, width):
    def respond(request):
        count = min(hops, int(request.url.params.get("max_nodes", "12")))
        body = big_body(fake, count, width)
        body["limits"]["max_nodes"] = int(request.url.params.get("max_nodes", "12"))
        body["truncated"] = count < hops and count == body["limits"]["max_nodes"]
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond


async def test_an_oversized_trace_names_a_max_nodes_that_delivers(
    structural_server, fake
):
    serve_big(fake, 25, 900)
    refused = failed(await trace(structural_server, canonical_id=GET, max_nodes=25))
    assert refused["code"] == "budget_exceeded"
    advice = refused["recovery"]
    assert advice.startswith("Use max_nodes ") and advice.endswith(" or smaller.")
    fit = int(advice.split()[2])
    assert 1 <= fit < 25
    delivered = ok(await trace(structural_server, canonical_id=GET, max_nodes=fit))
    assert len(delivered["hops"]) == fit


async def test_advice_is_never_optimistic_about_the_next_size_up(
    structural_server, fake
):
    serve_big(fake, 25, 900)
    refused = failed(await trace(structural_server, canonical_id=GET, max_nodes=25))
    fit = int(refused["recovery"].split()[2])
    over = failed(await trace(structural_server, canonical_id=GET, max_nodes=fit + 1))
    assert over["code"] == "budget_exceeded"


async def test_a_trace_too_large_even_for_one_node_says_so_without_limit_advice(
    structural_server, fake
):
    """Fifty long unresolved names are larger than the evidence budget whatever
    `max_nodes` is: no `max_nodes` helps, and the advice does not pretend one does."""

    def respond(request):
        body = good(fake)
        body["gaps"] = [
            {
                "parent_id": GET,
                "relation_type": "CALL",
                "reason": "unresolved_name",
                "symbolic_label": f"{i:02d}" + "n" * 1000,
            }
            for i in range(50)
        ]
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond
    refused = failed(await trace(structural_server, canonical_id=GET))
    assert refused["code"] == "budget_exceeded"
    assert "Use max_nodes" not in refused["recovery"]
    assert "fewer relation types" in refused["recovery"]


async def test_a_shallower_node_after_a_deeper_one_is_not_breadth_first(
    structural_server, fake
):
    """[depth 1, depth 2, depth 1] has every parent reached and every edge
    oriented: only the breadth-first order itself rules it out."""

    def respond(request):
        body = good(fake, direction="incoming")
        first, second = body["hops"]
        child = {
            "depth": 2,
            "parent_id": first["node"]["canonical_id"],
            "node": {"canonical_id": "x/y.py#z", "path": "x/y.py", "symbol_path": "z"},
            "edge": {
                "from_id": "x/y.py#z",
                "relation_type": "CALL",
                "to_id": first["node"]["canonical_id"],
                "evidence": {},
            },
        }
        body["hops"] = [first, child, second]
        body["limits"]["max_depth"] = 3
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond
    refused = failed(
        await trace(
            structural_server, canonical_id=GET, direction="incoming", max_depth=3
        )
    )
    assert refused["code"] == "invalid_upstream"


async def test_a_gap_that_is_not_a_call_carries_no_call_sites(structural_server, fake):
    def respond(request):
        body = good(fake, relation_types="IMPORTS", canonical_id="httpx/_client.py")
        body["gaps"][0].update(
            call_sites=[3], call_site_count=1, call_sites_truncated=False
        )
        return httpx.Response(200, json=body)

    fake.overrides["trace"] = respond
    refused = failed(
        await trace(
            structural_server,
            canonical_id="httpx/_client.py",
            relation_types=["IMPORTS"],
        )
    )
    assert refused["code"] == "invalid_upstream"
