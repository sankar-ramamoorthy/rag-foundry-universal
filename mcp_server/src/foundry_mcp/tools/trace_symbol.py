"""trace_symbol: a bounded first-discovery tree of recorded edges around one exact
entity (via /trace, spec 028 FR-030 to FR-034, FR-050, FR-081, FR-084, FR-090)."""

from __future__ import annotations

from typing import Any

from ..models import Trace, dump, parse
from ..validation import (
    TRACE_DEPTH_DEFAULT,
    TRACE_DEPTH_MAX,
    TRACE_GAPS_MAX,
    TRACE_NODES_DEFAULT,
    TRACE_NODES_MAX,
    check_envelope,
    check_identity,
    invalid_upstream,
    require_bounded,
    require_direction,
    require_query,
    require_relation_types,
)
from .common import Deps, Outcome, authorize, pin
from .find_symbols import require_structural_approval
from .get_relationships import (
    _check_anchor,
    _endpoint_ok,
    _evidence_ok,
    _group_ok,
    _text,
)

TOOL = "trace_symbol"

DESCRIPTION = (
    "Trace what can be reached from one exact entity along RECORDED edges: "
    "`canonical_id` is the exact identity from `find_symbols`. `direction` is "
    "`outgoing` (what it reaches, the default) or `incoming` (what reaches it); "
    "`relation_types` is a list drawn from CALL, DEFINES, IMPORTS, INHERITS, "
    "OVERRIDES (default CALL only). The answer is a FIRST-DISCOVERY TREE, not "
    "every edge: it walks breadth first, relation types alphabetically and "
    "neighbours by identity, and each node is attributed to the first edge that "
    "reached it (`parent_id`, `depth`, the stored `edge` with its evidence), so "
    "a node reachable by several routes appears once. `max_depth` defaults to 2 "
    "(maximum 6) and `max_nodes` to 12 (maximum 30). The limits are reported "
    "separately: `depth_limited` is true only when an unexplored matching edge "
    "was cut off by `max_depth`; `truncated` only when `max_nodes` kept a node "
    "out; `gaps_truncated` when more unresolved names were found than the gap "
    "limit lists. A name the index could not bind is a `gap` (with its call "
    "sites for a CALL): it is not a node, it is not followed, and it is NOT "
    "proof of an external dependency. A node that is not shown is not thereby "
    "unreachable, and nothing here says what runs or in what order. There is no "
    "continuation: to go further, start a new trace from a node at the edge of "
    "this one, and use `get_relationships` for every direct edge of one entity. "
    "Read the caller's source at the listed lines with `read_source` for the "
    "actual statement."
)

GAP_FIELDS = {"call_sites", "call_site_count", "call_sites_truncated"}


def _node_ok(node: dict[str, Any]) -> bool:
    cid, path, symbol = node["canonical_id"], node["path"], node.get("symbol_path")
    expected = path if symbol is None else f"{path}#{symbol}"
    return cid == expected and _endpoint_ok(cid, path)


def _hop_ok(
    hop: dict[str, Any], types: list[str], direction: str, depths: dict
) -> bool:
    node, edge, parent = hop["node"], hop["edge"], hop["parent_id"]
    if parent not in depths or hop["depth"] != depths[parent] + 1:
        return False
    if edge["relation_type"] not in types:
        return False
    cid = node["canonical_id"]
    if cid in depths or not _node_ok(node):  # each node once; never the start
        return False
    if direction == "outgoing":
        oriented = edge["from_id"] == parent and edge["to_id"] == cid
    else:
        oriented = edge["to_id"] == parent and edge["from_id"] == cid
    return oriented and _evidence_ok(edge)


def _gap_ok(gap: dict[str, Any], types: list[str], depths: dict, limit: int) -> bool:
    parent = gap["parent_id"]
    if parent not in depths or depths[parent] >= limit:
        return False  # a gap is found only while expanding a node within the depth
    if gap["relation_type"] not in types or not _text(gap.get("symbolic_label")):
        return False
    shown = {k for k in gap if k in GAP_FIELDS}
    if shown and (gap["relation_type"] != "CALL" or len(shown) != 3):
        return False
    return _group_ok(
        gap, "call_sites", "call_site_count", "call_sites_truncated"
    ) and all(type(site) is int and site >= 1 for site in gap.get("call_sites", []))


def check_trace(
    body: dict[str, Any],
    anchor: str,
    direction: str,
    types: list[str],
    max_depth: int,
    max_nodes: int,
) -> None:
    """Everything the adapter can verify about a /trace answer without trusting it
    (spec 028 FR-030 to FR-033, FR-084)."""
    if body["direction"] != direction or body["relation_types"] != types:
        raise invalid_upstream()
    if body["limits"] != {
        "max_depth": max_depth,
        "max_nodes": max_nodes,
        "max_gaps": TRACE_GAPS_MAX,
    }:
        raise invalid_upstream()
    _check_anchor({"anchor": body["start"]}, anchor)
    hops, gaps = body["hops"], body["gaps"]
    if len(hops) > max_nodes or len(gaps) > TRACE_GAPS_MAX:
        raise invalid_upstream()
    if (body["truncated"] and len(hops) != max_nodes) or (
        body["gaps_truncated"] and len(gaps) != TRACE_GAPS_MAX
    ):
        raise invalid_upstream()
    if direction == "incoming" and gaps:
        raise invalid_upstream()  # a placeholder has no outgoing edge to be reached by
    depths = {anchor: 0}
    order = {anchor: 0}
    last_depth = last_parent = 0
    for hop in hops:
        if not _hop_ok(hop, types, direction, depths) or hop["depth"] > max_depth:
            raise invalid_upstream()
        # Breadth first: depth never decreases and parents are visited in the
        # order they were reached.
        parent_rank = order[hop["parent_id"]]
        if hop["depth"] < last_depth or (
            hop["depth"] == last_depth and parent_rank < last_parent
        ):
            raise invalid_upstream()
        last_depth, last_parent = hop["depth"], parent_rank
        cid = hop["node"]["canonical_id"]
        depths[cid], order[cid] = hop["depth"], len(order)
    if not all(_gap_ok(gap, types, depths, max_depth) for gap in gaps):
        raise invalid_upstream()


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    canonical_id: object,
    direction: object = None,
    relation_types: object = None,
    max_depth: object = None,
    max_nodes: object = None,
) -> Outcome:
    require_structural_approval(deps)
    repo, gen = authorize(deps, repo_id, generation_id)
    anchor = require_query(canonical_id, "canonical_id")
    way = require_direction(direction)
    types = require_relation_types(relation_types)
    depth = require_bounded(
        max_depth, "max_depth", TRACE_DEPTH_DEFAULT, TRACE_DEPTH_MAX
    )
    nodes = require_bounded(
        max_nodes, "max_nodes", TRACE_NODES_DEFAULT, TRACE_NODES_MAX
    )
    upstream = await deps.client.get(
        repo,
        "trace",
        {
            "generation_id": gen,
            "canonical_id": anchor,
            "direction": way,
            "relation_types": types,
            "max_depth": depth,
            "max_nodes": nodes,
        },
    )
    body = dump(parse(Trace, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    check_trace(body, anchor, way, types, depth, nodes)
    out = {**body, "pin": pin(deps)}
    hops, gaps = body["hops"], body["gaps"]

    def fewer(count: int) -> tuple[dict[str, Any], Any]:
        """The answer for `max_nodes=count`: the first `count` hops (the walk is
        breadth first, so these are exactly the nodes a smaller allowance keeps)
        with every gap kept, which can only overstate its size. The three flags
        are written at their longest so the measure is never optimistic."""
        shown = hops[:count]
        flags = {"depth_limited": False, "truncated": False, "gaps_truncated": False}
        return {**out, **flags, "hops": shown}, {"hops": shown, "gaps": gaps}

    return Outcome(
        out,
        {"hops": hops, "gaps": gaps},
        "Use a smaller max_nodes or max_depth.",
        fewer,
        len(hops),
        "max_nodes",
        "Even the smallest trace is over the size budget; select fewer relation "
        "types, or start from an entity with fewer unresolved names.",
    )
