"""get_relationships: the recorded direct typed edges around one exact entity (via
/relationships, spec 028 FR-020 to FR-025, FR-050, FR-081, FR-084)."""

from __future__ import annotations

from typing import Any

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
    UPSTREAM_CURSOR_MAX,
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


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _group_ok(ev: dict[str, Any], items: str, count: str, truncated: str) -> bool:
    """A list, its exact count and its truncation flag come together, the list is
    within the declared cap, and the three agree (FR-025)."""
    present = [key for key in (items, count, truncated) if key in ev]
    if not present:
        return True
    if len(present) != 3:
        return False  # a list without its exact count and flag, or the reverse
    shown, total, cut = len(ev[items]), ev[count], ev[truncated]
    if shown > EVIDENCE_LIST_CAP:
        return False  # more than the declared cap is never legitimate
    if cut:
        return shown == EVIDENCE_LIST_CAP and total > shown
    return total == shown


def _evidence_ok(edge: dict[str, Any]) -> bool:
    """Evidence has only the fields of its relation type, none of them null (an
    unrecorded field is absent), each group complete and within its cap, and the
    numbers agree with the lists they describe."""
    rel, ev = edge["relation_type"], edge["evidence"]
    allowed = {
        "CALL": {"call_sites", "call_site_count", "call_sites_truncated", "confidence"},
        "IMPORTS": {"imports", "import_count", "imports_truncated"},
        "INHERITS": {"bases", "base_count", "bases_truncated", "confidence"},
        "OVERRIDES": {"method_name"},
        "DEFINES": set(),
    }[rel]
    if not set(ev) <= allowed or any(value is None for value in ev.values()):
        return False
    confidence = ev.get("confidence")
    if confidence is not None and not 0 <= confidence <= 1:
        return False
    if not (
        _group_ok(ev, "call_sites", "call_site_count", "call_sites_truncated")
        and _group_ok(ev, "imports", "import_count", "imports_truncated")
        and _group_ok(ev, "bases", "base_count", "bases_truncated")
    ):
        return False
    if not all(type(site) is int and site >= 1 for site in ev.get("call_sites", [])):
        return False
    if not all(_text(name) for name in ev.get("bases", [])):
        return False
    for item in ev.get("imports", []):
        alias = item.get("alias")
        if not _text(item.get("name")) or (alias is not None and not _text(alias)):
            return False
    return "method_name" not in ev or _text(ev["method_name"])


PLACEHOLDER_PREFIXES = ("EXTERNAL_SYMBOL:", "EXTERNAL_MODULE:")


def _target_ok(edge: dict[str, Any]) -> bool:
    """What the target is follows from the PATH Foundry reports, not from how its
    identity is spelled: a placeholder has no path and the stored prefix, while a
    code or file node (a file may well be called `EXTERNAL_tools.py`) has a path
    that holds its identity."""
    to_id, resolution = edge["to_id"], edge["target_resolution"]
    label, to_path = edge.get("symbolic_label"), edge.get("to_path")
    if to_path is not None:
        return (
            resolution == "indexed_target"
            and label is None
            and _endpoint_ok(to_id, to_path)
        )
    for prefix, state in (
        ("EXTERNAL_SYMBOL:", "unresolved_name"),
        ("EXTERNAL_MODULE:", "unresolved_import_root"),
    ):
        if to_id.startswith(prefix):
            return resolution == state and label == to_id[len(prefix) :]
    return False


def _endpoint_ok(identity: str, path: str) -> bool:
    return returned_path_ok(path) and (
        identity == path or identity.startswith(path + "#")
    )


def _check_edge(
    edge: dict[str, Any], anchor: dict[str, Any], direction: str, types: list[str]
) -> None:
    out = direction == "outgoing"
    near, far = ("from", "to") if out else ("to", "from")
    if edge["relation_type"] not in types or edge["stored_record_count"] < 1:
        raise invalid_upstream()
    # The stored orientation, around the anchor; the anchor's own side names the
    # anchor's path (a path that is merely a prefix of the identity is not enough).
    if edge[f"{near}_id"] != anchor["canonical_id"]:
        raise invalid_upstream()
    if edge.get(f"{near}_path") != anchor["path"]:
        raise invalid_upstream()
    far_path = edge.get(f"{far}_path")
    if out:
        ok = _target_ok(edge)
    else:  # the far end is the source: never a placeholder, so it has a path
        ok = far_path is not None and _endpoint_ok(edge["from_id"], far_path)
        ok = ok and edge["target_resolution"] == "indexed_target"
        ok = ok and edge.get("symbolic_label") is None
    if not (ok and _evidence_ok(edge)):
        raise invalid_upstream()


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
        _check_edge(edge, body["anchor"], direction, types)
        key = (edge["relation_type"], edge["from_id"], edge["to_id"])
        if previous is not None and key <= previous:
            raise invalid_upstream()  # ordered by (type, from, to), no repeats
        previous = key


def _worst_case_cursor(repo: str, gen: str, filters: dict[str, Any]) -> str:
    """The longest continuation this adapter would ever issue, for measuring a
    smaller page that would carry one (advice must never be optimistic)."""
    token = wrap_cursor(TOOL, repo, gen, filters, "A" * UPSTREAM_CURSOR_MAX)
    assert token is not None
    return token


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
    edges = body["edges"]
    worst = _worst_case_cursor(repo, gen, filters)

    def fewer(count: int) -> tuple[dict[str, Any], Any]:
        """The answer as it would be for the first `count` edges: a smaller limit
        always leaves more edges, so it always carries a continuation."""
        return {**out, "edges": edges[:count], "next_cursor": worst}, edges[:count]

    return Outcome(out, edges, "Use a smaller limit.", fewer, len(edges))
