"""get_relationships: the recorded direct typed edges around one exact entity (via
/relationships, spec 028 FR-020 to FR-025, FR-050, FR-081, FR-084)."""

from __future__ import annotations

from typing import Any

from ..budget import EVIDENCE_BUDGET, serialized_size
from ..models import Relationships, dump, parse
from ..validation import (
    RELATIONSHIPS_DEFAULT,
    RELATIONSHIPS_MAX,
    check_envelope,
    check_identity,
    invalid_upstream,
    require_direction,
    require_limit,
    require_query,
    require_relation_types,
    returned_path_ok,
    unwrap_cursor,
    wrap_cursor,
)
from .common import Deps, Outcome, authorize, pin
from .find_symbols import require_structural_approval

TOOL = "get_relationships"
EVIDENCE_LIST_CAP = 64

DESCRIPTION = (
    "List the direct relationships the index RECORDED around one exact entity: "
    "`canonical_id` is the exact identity from `find_symbols` (a symbol) or from "
    "`find_files` (a file). `direction` is `outgoing` (what this entity points "
    "at, the default) or `incoming` (what points at it); each edge keeps its "
    "stored orientation (`from_id`, `to_id`) either way. `relation_types` is a "
    "list drawn from CALL, DEFINES, IMPORTS, INHERITS, OVERRIDES; the default is "
    "CALL only and nothing is added to what you ask for. `total_edges` is the "
    "exact size of the whole filtered set; edges are ordered by type, then "
    "`from_id`, then `to_id`; `limit` defaults to 10 (maximum 50) and "
    "`next_cursor` goes back as `cursor`. This lists recorded edges, NOT every "
    "call or reference that exists: a missing edge is not proof there is no "
    "call. `target_resolution` says what the index knew about the target: "
    "`indexed_target` (a node of this generation), `unresolved_name` (a name "
    "the index could not bind: a builtin, a third-party name, an ambiguous "
    "in-repo name or an unresolved receiver; it does not say which, and it is "
    "NOT proof of an external dependency) or `unresolved_import_root`; "
    "`symbolic_label` is that stored name. Evidence appears only where the index "
    "recorded it: `call_sites` are lines in the CALLER's file, at most 64, with "
    "the exact `call_site_count` and `call_sites_truncated`; `confidence` "
    "belongs to the aggregate edge (not a per-site probability or a runtime "
    "frequency). DEFINES is returned as stored and is not proof of a lexical "
    "owner. `limited_visibility` is true when some edges are left out because an "
    "endpoint is not available. Nothing says what runs or in what order; read "
    "the caller's source at the listed lines with `read_source` for the actual "
    "statement."
)


def _evidence_ok(edge: dict[str, Any]) -> bool:
    """Evidence has only the fields of its relation type, each complete, and the
    numbers agree with the lists they describe."""
    rel, ev = edge["relation_type"], edge["evidence"]
    allowed = {
        "CALL": {"call_sites", "call_site_count", "call_sites_truncated", "confidence"},
        "IMPORTS": {"imports", "import_count", "imports_truncated"},
        "INHERITS": {"bases", "base_count", "bases_truncated", "confidence"},
        "OVERRIDES": {"method_name"},
        "DEFINES": set(),
    }[rel]
    if not set(ev) <= allowed:
        return False
    confidence = ev.get("confidence")
    if confidence is not None and not 0 <= confidence <= 1:
        return False
    for items, count, truncated in (
        ("call_sites", "call_site_count", "call_sites_truncated"),
        ("imports", "import_count", "imports_truncated"),
        ("bases", "base_count", "bases_truncated"),
    ):
        group = [k for k in (items, count, truncated) if k in ev]
        if not group:
            continue
        if len(group) != 3:
            return False  # a list without its exact count and flag, or the reverse
        shown, total, cut = len(ev[items]), ev[count], ev[truncated]
        if cut:
            if not (shown == EVIDENCE_LIST_CAP and total > shown):
                return False
        elif total != shown:
            return False
    sites = ev.get("call_sites", [])
    return all(type(s) is int and s >= 1 for s in sites)


def _placeholder_ok(edge: dict[str, Any]) -> bool:
    """Resolution follows from the target the response names; a placeholder has
    no path and its label is what follows the prefix."""
    to_id, resolution = edge["to_id"], edge["target_resolution"]
    label, to_path = edge.get("symbolic_label"), edge.get("to_path")
    if to_id.startswith("EXTERNAL_SYMBOL:"):
        return (
            resolution == "unresolved_name"
            and label == to_id[len("EXTERNAL_SYMBOL:") :]
            and to_path is None
        )
    if to_id.startswith("EXTERNAL_MODULE:"):
        return (
            resolution == "unresolved_import_root"
            and label == to_id[len("EXTERNAL_MODULE:") :]
            and to_path is None
        )
    return resolution == "indexed_target" and label is None and to_path is not None


def _endpoint_ok(identity: str, path: str | None) -> bool:
    if path is None:
        return identity.startswith(("EXTERNAL_SYMBOL:", "EXTERNAL_MODULE:"))
    return returned_path_ok(path) and (
        identity == path or identity.startswith(path + "#")
    )


def _check_edge(
    edge: dict[str, Any], anchor: str, direction: str, types: list[str]
) -> None:
    if edge["relation_type"] not in types:
        raise invalid_upstream()
    if (edge["from_id"] if direction == "outgoing" else edge["to_id"]) != anchor:
        raise invalid_upstream()  # the stored orientation, around the anchor
    if edge["stored_record_count"] < 1:
        raise invalid_upstream()
    if not (
        _endpoint_ok(edge["from_id"], edge.get("from_path"))
        and _endpoint_ok(edge["to_id"], edge.get("to_path"))
        and _placeholder_ok(edge)
        and _evidence_ok(edge)
    ):
        raise invalid_upstream()
    if edge["from_id"].startswith("EXTERNAL_"):
        raise invalid_upstream()  # a placeholder is only ever a target


def _check_anchor(body: dict[str, Any], anchor: str) -> None:
    got = body["anchor"]
    symbol, path, cid = got.get("symbol_path"), got["path"], got["canonical_id"]
    expected = path if symbol is None else f"{path}#{symbol}"
    if cid != anchor or cid != expected or not returned_path_ok(path):
        raise invalid_upstream()


def _check_paging(body: dict[str, Any], limit: int, first_page: bool) -> None:
    edges, total = body["edges"], body["total_edges"]
    more = body.get("next_cursor") is not None
    if total < 0 or len(edges) > min(limit, total):
        raise invalid_upstream()
    if more and (len(edges) >= total or len(edges) != limit):
        raise invalid_upstream()
    if first_page and len(edges) != min(limit, total):
        raise invalid_upstream()
    if first_page and more != (total > limit):
        raise invalid_upstream()


def check_relationships(
    body: dict[str, Any],
    anchor: str,
    direction: str,
    types: list[str],
    limit: int,
    first_page: bool = True,
) -> None:
    """Everything the adapter can verify about a /relationships answer without
    trusting it (spec 028 FR-020, FR-084)."""
    if body["direction"] != direction or body["relation_types"] != types:
        raise invalid_upstream()
    _check_anchor(body, anchor)
    _check_paging(body, limit, first_page)
    previous: tuple[str, str, str] | None = None
    for edge in body["edges"]:
        _check_edge(edge, anchor, direction, types)
        key = (edge["relation_type"], edge["from_id"], edge["to_id"])
        if previous is not None and key <= previous:
            raise invalid_upstream()  # ordered by (type, from, to), no repeats
        previous = key


def _ask_less(edges: list[dict[str, Any]]) -> str:
    """How to ask for less: the largest page that fits the evidence budget when
    the page holds more than one edge; no advice to shrink a page of one."""
    fit = 0
    for count in range(1, len(edges) + 1):
        if serialized_size(edges[:count]) > EVIDENCE_BUDGET:
            break
        fit = count
    if fit == 0:
        return (
            "A single recorded edge is larger than the evidence budget; no "
            "smaller limit helps."
        )
    if fit < len(edges):
        return f"Use limit {fit} or smaller."
    return "Use a smaller limit."


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    canonical_id: object,
    direction: object = None,
    relation_types: object = None,
    limit: object = None,
    cursor: object = None,
) -> Outcome:
    require_structural_approval(deps)
    repo, gen = authorize(deps, repo_id, generation_id)
    anchor = require_query(canonical_id, "canonical_id")
    way = require_direction(direction)
    types = require_relation_types(relation_types)
    size = require_limit(limit, RELATIONSHIPS_DEFAULT, RELATIONSHIPS_MAX)
    filters = {"canonical_id": anchor, "direction": way, "relation_types": types}
    upstream_cursor = unwrap_cursor(cursor, TOOL, repo, gen, filters)
    upstream = await deps.client.get(
        repo,
        "relationships",
        {
            "generation_id": gen,
            "canonical_id": anchor,
            "direction": way,
            "relation_types": types,
            "limit": size,
            "cursor": upstream_cursor,
        },
    )
    body = dump(parse(Relationships, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    check_relationships(body, anchor, way, types, size, upstream_cursor is None)
    out = {
        **body,
        "next_cursor": wrap_cursor(TOOL, repo, gen, filters, body.get("next_cursor")),
        "pin": pin(deps),
    }
    return Outcome(out, body["edges"], _ask_less(body["edges"]))
