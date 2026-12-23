"""find_symbols: which indexed graph entities match an exact name (via /symbols,
spec 028 FR-010 to FR-015)."""

from __future__ import annotations

from typing import Any

from ..errors import ToolFailure, build_failure
from ..models import Symbols, dump, parse
from ..validation import (
    SYMBOLS_DEFAULT,
    SYMBOLS_MAX,
    check_envelope,
    check_identity,
    invalid_upstream,
    require_limit,
    require_path,
    require_query,
    returned_path_ok,
    unwrap_cursor,
    wrap_cursor,
)
from .common import Deps, Outcome, authorize, pin

TOOL = "find_symbols"

DESCRIPTION = (
    "Find the indexed code entities (functions, classes, methods and similar) "
    "whose name is EXACTLY `query` (case-sensitive; a bare name such as `get`, a "
    "graph-qualified name such as `Client.get`, or an exact `canonical_id`). "
    "`resolution` is none, unique or ambiguous over the WHOLE match set and "
    "`candidate_count` is its exact size, whatever `limit` is: several matches are "
    "data, not an error, and a page that shows one is not proof there is one. "
    "Each candidate has its `canonical_id` (use it with other tools), its stored "
    "`path` and `symbol_path`, and a `location`. `verified_range` means a complete "
    "scan of that file's recorded declarations found one occurrence (under partial "
    "coverage: unique among the RECORDED declarations only); `range_unconfirmed` is "
    "the range stored for the node, which may be one of several same-named "
    "definitions; `multiple_occurrences` gives no single range; `unavailable` means "
    "nothing was verified. `kind` is null unless it was established. Use "
    "`list_declarations` on the file when in doubt. Only indexed code symbols "
    "match: not imports, Markdown, configuration, files or unresolved names. "
    "`limit` defaults to 10 (maximum 50); pass `next_cursor` back as `cursor`."
)

NOT_APPROVED = (
    "Structural metadata (symbol names, paths and relationships) is not approved "
    "for this adapter."
)
NOT_APPROVED_RECOVERY = (
    "The operator must add structural_metadata_approved to the approval record "
    "and restart the adapter; no request was made."
)


def require_structural_approval(deps: Deps) -> None:
    """Refuse before any request unless the operator approved structural
    metadata (FR-080). Identical for every caller; reveals nothing."""
    if not deps.approval.structural_metadata_approved:
        raise ToolFailure(
            build_failure(
                "denied", message=NOT_APPROVED, recovery=NOT_APPROVED_RECOVERY
            )
        )


def _line_range(loc: dict[str, Any]) -> bool:
    start, end = loc.get("start_line"), loc.get("end_line")
    return type(start) is int and type(end) is int and 1 <= start <= end


def _check_location(candidate: dict[str, Any]) -> None:
    """A location the adapter relays must be consistent with its own words."""
    loc = candidate["location"]
    status, check = loc["status"], loc["declaration_check"]
    has_range = loc.get("start_line") is not None or loc.get("end_line") is not None
    count = loc.get("occurrence_count")
    if status == "verified_range":
        ok = (
            _line_range(loc)
            and check == "one_occurrence"
            and count == 1
            and loc.get("basis") in ("stored_span", "declaration_inventory")
            and loc.get("inventory_coverage") in ("partial", "verified_empty")
        )
    elif status == "multiple_occurrences":
        ok = (
            not has_range
            and loc.get("basis") is None
            and check == "multiple_occurrences"
            and type(count) is int
            and count >= 2
        )
    elif status == "range_unconfirmed":
        ok = (
            _line_range(loc)
            and loc.get("basis") == "stored_span"
            and check not in ("one_occurrence", "multiple_occurrences")
        )
    else:  # unavailable
        ok = not has_range and loc.get("basis") is None
    kind, basis = candidate.get("kind"), candidate.get("kind_basis")
    if kind is not None and not (status == "verified_range" and basis):
        ok = False  # a kind only comes from an established occurrence
    if kind is None and basis is not None:
        ok = False
    if not ok:
        raise invalid_upstream()


def _matches_query(candidate: dict[str, Any], query: str) -> bool:
    symbol = candidate["symbol_path"]
    return query in (candidate["canonical_id"], symbol, symbol.rsplit(".", 1)[-1])


def _check_candidate(candidate: dict[str, Any], query: str, path: str | None) -> None:
    cid, cpath, symbol = (
        candidate["canonical_id"],
        candidate["path"],
        candidate["symbol_path"],
    )
    if not returned_path_ok(cpath) or not symbol or len(cid) > 2 * MAX_ID_CHARS:
        raise invalid_upstream()
    if cid != f"{cpath}#{symbol}" or (path is not None and cpath != path):
        raise invalid_upstream()
    if any(ord(c) < 32 or ord(c) == 127 for c in symbol):
        raise invalid_upstream()
    if not _matches_query(candidate, query):
        raise invalid_upstream()
    _check_location(candidate)


def check_symbols(
    body: dict[str, Any], query: str, path: str | None, limit: int
) -> None:
    """Everything the adapter can verify about a /symbols answer without
    trusting it (spec 028 FR-012, FR-082)."""
    if body["query"] != query or body.get("path") != path:
        raise invalid_upstream()
    candidates, count = body["candidates"], body["candidate_count"]
    resolution = body["resolution"]
    if count < 0 or len(candidates) > min(limit, count):
        raise invalid_upstream()
    if resolution != (
        "none" if count == 0 else "unique" if count == 1 else "ambiguous"
    ):
        raise invalid_upstream()
    if body.get("next_cursor") is not None and len(candidates) >= count:
        raise invalid_upstream()  # a continuation with nothing left to continue
    previous = None
    for candidate in candidates:
        _check_candidate(candidate, query, path)
        cid = candidate["canonical_id"]
        if previous is not None and cid <= previous:
            raise invalid_upstream()  # ordered by identity, no duplicates
        previous = cid


MAX_ID_CHARS = 1100


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    query: object,
    path: object = None,
    limit: object = None,
    cursor: object = None,
) -> Outcome:
    require_structural_approval(deps)
    repo, gen = authorize(deps, repo_id, generation_id)
    needle = require_query(query)
    where = None if path is None else require_path(path)
    size = require_limit(limit, SYMBOLS_DEFAULT, SYMBOLS_MAX)
    filters = {"query": needle, "path": where}
    upstream_cursor = unwrap_cursor(cursor, TOOL, repo, gen, filters)
    upstream = await deps.client.get(
        repo,
        "symbols",
        {
            "generation_id": gen,
            "query": needle,
            "path": where,
            "limit": size,
            "cursor": upstream_cursor,
        },
    )
    body = dump(parse(Symbols, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    check_symbols(body, needle, where, size)
    out = {
        **body,
        "next_cursor": wrap_cursor(TOOL, repo, gen, filters, body.get("next_cursor")),
        "pin": pin(deps),
    }
    return Outcome(out, body["candidates"], "Use a smaller limit.")
