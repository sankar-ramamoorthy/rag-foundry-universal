# rag_orchestrator/src/api/v1/product_graph_routes.py
"""
Structural navigation over the stored graph, read side (spec 028, MCP-2, #578).

S1 publishes `GET /v1/product/repos/{repo_id}/symbols`: which indexed code
entities match an exact name, whether that is none, one or several, and where
each is, with an honest basis. S2 publishes `.../relationships`: the recorded
direct edges around one exact anchor. Trace follows in a later slice.

Order of work for every request (spec 028 D2): validate; check readiness and the
requested generation; admit and load the graph of exactly that generation on a
worker thread (the event loop is never blocked) with a bounded wait; compute;
check a bounded number of declaration inventories; build the envelope; recheck
the generation; answer. Any difference in the generation at any step is `stale`
with no result, including an empty page.

No storage, no model, no embedding. Names, paths and labels are disclosure: the
only fields returned are the contract's, and only visible code symbols match
(`product_graph.visible`), so a withheld node is indistinguishable from an
absent one.
"""

import asyncio
import base64
import hashlib
import json
import logging
from time import monotonic
from typing import Literal, Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, model_serializer

from shared.declaration_navigation import DeclarationPage

from src.api.v1 import source_routes
from src.api.v1.product_routes import (
    ERRORS,
    ProductFailure,
    _canonical_uuid,
    failure_response,
    unexpected_failure_response,
)
from src.core import envelope
from src.core.envelope import EvidenceEnvelope
from src.retrieval import product_graph, product_graph_location
from src.retrieval.codebase_queries import CodebaseGraph
from src.retrieval.product_graph_access import (
    AdmissionLimits,
    ProductGraphAccess,
    ProductGraphError,
    default_access,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/product", tags=["product"])

# Fail at start-up, naming the variable, when a PRODUCT_GRAPH_* limit is wrong.
AdmissionLimits.from_environ()

# The whole request, graph wait included, must end before the MCP adapter's own
# 20 s request deadline, so the caller receives a product answer (a retry hint)
# rather than a transport timeout. The cold wait is whatever is left of this,
# capped by the configured cold wait; declaration checks get their own slice.
#
# Time is budgeted backwards from the deadline, and EVERY step after the graph
# is in hand is cut off by it (S1 review, finding 1):
#   graph wait   up to deadline - 7 s (capped by the configured cold wait);
#   enrichment   at most 5 s, and never past deadline - 4 s;
#   commit       whatever is left beyond the final check's reserve; a lookup
#                that does not finish leaves commit_sha null, with the reason;
#   final check  the generation recheck is never skipped: it keeps the last 3 s
#                and, if it cannot finish, the answer is `unavailable`, not a
#                result nobody confirmed was current.
REQUEST_DEADLINE_SECONDS = 18.0
ENRICHMENT_SECONDS = 5.0
GRAPH_WAIT_HOLDBACK_SECONDS = 7.0  # keeps the approved effective 11 s cold wait
COMMIT_RESERVE_SECONDS = 1.0
FINAL_CHECK_RESERVE_SECONDS = 3.0
BUDGET_RETRY_SECONDS = 5

MAX_QUERY_CHARS = 4_500  # a canonical identity is a path (4,096) plus a symbol
MAX_PATH_CHARS = 4_096
DEFAULT_LIMIT, MAX_LIMIT = 10, 50
MAX_CURSOR_CHARS = 4_096
CURSOR_TAG = "symbols-v1"

STANDING_LIMITATION = (
    "matches are indexed code symbols with an exact, case-sensitive name; a name "
    "the index did not extract is not found, and a location is a stored range "
    "unless it is marked verified"
)
MORE_PAGES = "more pages available; pass next_cursor"


def get_access() -> ProductGraphAccess:
    return default_access()


# --- response models


class SymbolLocation(BaseModel):
    status: Literal[
        "verified_range", "range_unconfirmed", "multiple_occurrences", "unavailable"
    ] = Field(
        description=(
            "verified_range: a complete scan of the file's recorded declarations "
            "found one occurrence of this name (unique among the RECORDED "
            "declarations when coverage is partial). range_unconfirmed: the range "
            "stored for the node, which may be one of several same-named "
            "definitions. multiple_occurrences: two or more were found, no single "
            "range (the count is a lower bound when occurrence_count_kind is "
            "at_least). unavailable: no range could be given; a kind may still "
            "be present when a complete scan found one occurrence."
        )
    )
    start_line: Optional[int] = None
    end_line: Optional[int] = None
    basis: Optional[Literal["stored_span", "declaration_inventory"]] = None
    declaration_check: Literal[
        "one_occurrence",
        "multiple_occurrences",
        "not_in_inventory",
        "scan_incomplete",
        "not_checked",
        "inventory_unavailable",
        "range_mismatch",
    ]
    occurrence_count: Optional[int] = None
    occurrence_count_kind: Optional[Literal["exact", "at_least"]] = Field(
        default=None,
        description=(
            "exact: the total in a complete scan of the recorded declarations. "
            "at_least: occurrences observed in a scan that stopped before the "
            "inventory ended, so the total may be higher. Null with no count."
        ),
    )
    inventory_coverage: Optional[
        Literal["partial", "verified_empty", "unavailable"]
    ] = None


class SymbolCandidate(BaseModel):
    canonical_id: str
    path: str
    symbol_path: str
    kind: Optional[str] = Field(
        default=None,
        description="Null unless established from the declaration inventory.",
    )
    kind_basis: Optional[Literal["declaration_inventory"]] = None
    location: SymbolLocation


class ProductSymbols(BaseModel):
    repo_id: str
    generation_id: str
    commit_sha: Optional[str] = None
    query: str
    path: Optional[str] = None
    resolution: Literal["none", "unique", "ambiguous"] = Field(
        description=(
            "Over the ENTIRE filtered set, independent of the page size: none, "
            "unique, or ambiguous (two or more)."
        )
    )
    candidate_count: int = Field(description="Exact size of the whole filtered set.")
    candidates: list[SymbolCandidate]
    next_cursor: Optional[str] = None
    envelope: EvidenceEnvelope


# --- cursor


def _filter_digest(query: str, path: Optional[str]) -> str:
    raw = json.dumps([query, path], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _pack_cursor(tag: str, repo: str, gen: str, digest: str, last: object) -> str:
    raw = json.dumps(
        [tag, repo, gen, digest, last],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    token = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    if len(token) > MAX_CURSOR_CHARS:
        # A continuation that cannot be issued is a limit, never a silent end.
        raise ProductFailure(
            "resource_limit",
            413,
            "a continuation cannot be issued for this result",
            {"limit": "cursor_chars", "measured": len(token)},
        )
    return token


def _encode_cursor(repo: str, gen: str, digest: str, last_id: str) -> str:
    return _pack_cursor(CURSOR_TAG, repo, gen, digest, last_id)


def _unpack_cursor(token: str, tag: str, repo: str, gen: str, digest: str) -> object:
    """The resume key of a cursor issued for exactly this operation, repository,
    generation and scope digest; anything else is `invalid_request`."""
    bad = ProductFailure("invalid_request", 400, "cursor is not valid for this request")
    if len(token) > MAX_CURSOR_CHARS:
        raise bad
    try:
        raw = base64.b64decode(
            token + "=" * (-len(token) % 4), altchars=b"-_", validate=True
        )
        values = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        raise bad from None
    if (
        isinstance(values, list)
        and len(values) == 5
        and values[:4] == [tag, repo, gen, digest]
    ):
        return values[4]
    raise bad


def _decode_cursor(token: str, repo: str, gen: str, digest: str) -> str:
    last = _unpack_cursor(token, CURSOR_TAG, repo, gen, digest)
    if not isinstance(last, str):
        raise ProductFailure(
            "invalid_request", 400, "cursor is not valid for this request"
        )
    return last


# --- helpers


def _text(name: str, value: str, limit: int) -> str:
    if (
        not value
        or len(value) > limit
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ProductFailure("invalid_request", 400, f"{name} is not valid")
    return value


def _product_failure(exc: ProductGraphError) -> ProductFailure:
    status = {"stale": 409, "unavailable": 503, "resource_limit": 413}[exc.code]
    return ProductFailure(exc.code, status, exc.message, exc.details)  # type: ignore[arg-type]


def _budget_exhausted() -> ProductFailure:
    return ProductFailure(
        "unavailable",
        503,
        "the request time budget was used up",
        {"retry_after_seconds": BUDGET_RETRY_SECONDS},
    )


async def _within(deadline: float, make_awaitable):
    """Await `make_awaitable()` but not past the monotonic `deadline`; running
    out of time is `unavailable` with a retry hint, never a late answer."""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _budget_exhausted()
    try:
        return await asyncio.wait_for(make_awaitable(), timeout=remaining)
    except asyncio.TimeoutError:
        raise _budget_exhausted() from None


async def _graph_call(function, *args, until: Optional[float] = None):
    """Run blocking graph work off the event loop; surface product outcomes.
    With `until` (a monotonic instant) the call is abandoned at that time."""
    try:
        if until is None:
            return await asyncio.to_thread(function, *args)
        return await _within(until, lambda: asyncio.to_thread(function, *args))
    except ProductGraphError as exc:
        raise _product_failure(exc) from exc


async def _commit(repo: str, gen: str, until: float):
    """The generation's commit, or null with the reason when the lookup cannot
    finish before `until`. Never raises, never delays past `until`."""
    remaining = until - monotonic()
    if remaining > 0:
        try:
            return await asyncio.wait_for(
                envelope.fetch_commit_sha(repo, gen), timeout=remaining
            )
        except asyncio.TimeoutError:
            pass
    return None, ["commit_sha lookup did not finish within the request time budget"]


def _declaration_fetcher(repo: str, gen: str, access: ProductGraphAccess):
    async def fetch(path: str, cursor: Optional[str]) -> Optional[DeclarationPage]:
        response = await source_routes._ingestion_get(
            repo,
            "declarations",
            {
                "generation_id": gen,
                "path": path,
                "limit": product_graph_location.PAGE_SIZE,
                "cursor": cursor,
            },
        )
        if response.is_error:
            try:
                body = response.json()
            except ValueError:
                body = None
            if (
                isinstance(body, dict)
                and body.get("error_code") == "GENERATION_MISMATCH"
            ):
                await _graph_call(access.ensure_current, repo, gen)  # raises `stale`
                raise ProductFailure("stale", 409, "repository generation changed")
            return None  # this file's inventory could not be read
        try:
            page = DeclarationPage.model_validate(response.json())
        except ValueError:
            return None
        if page.generation_id != gen:
            raise ProductFailure(
                "stale",
                409,
                "repository generation is not the requested generation",
                {"current_generation_id": page.generation_id},
            )
        if page.repo_id != repo or page.path != path:
            return None
        return page

    return fetch


def _candidate(entry: product_graph.SymbolEntry, found) -> SymbolCandidate:
    return SymbolCandidate(
        canonical_id=entry.canonical_id,
        path=entry.path,
        symbol_path=entry.symbol_path,
        kind=found.kind,
        kind_basis=found.kind_basis,  # type: ignore[arg-type]
        location=SymbolLocation(
            status=found.status,  # type: ignore[arg-type]
            start_line=found.start_line,
            end_line=found.end_line,
            basis=found.basis,  # type: ignore[arg-type]
            declaration_check=found.declaration_check,  # type: ignore[arg-type]
            occurrence_count=found.occurrence_count,
            occurrence_count_kind=found.count_kind,  # type: ignore[arg-type]
            inventory_coverage=found.inventory_coverage,  # type: ignore[arg-type]
        ),
    )


def _search(graph: CodebaseGraph, query: str, path: Optional[str]):
    index = product_graph.ensure_symbol_index(graph)
    node = graph.nodes.get(query)
    if (
        node is not None
        and product_graph.classify(node).kind is product_graph.NodeClass.FILE
    ):
        # A file identity is an anchor for other tools, not a symbol (contract).
        raise ProductFailure(
            "invalid_request", 400, "a file identity is not a symbol; use find_files"
        )
    try:
        return product_graph.search_symbols(index, query, path)
    except product_graph.TooManyMatches as exc:
        raise ProductFailure(
            "resource_limit",
            413,
            "too many matches for this name; narrow it with a path",
            {"limit": "matches", "measured": exc.measured},
        ) from exc


# --- the route


@router.get("/repos/{repo_id}/symbols", response_model=ProductSymbols, responses=ERRORS)
async def symbols(
    repo_id: str,
    generation_id: str,
    query: str,
    path: Optional[str] = None,
    limit: int = DEFAULT_LIMIT,
    cursor: Optional[str] = None,
):
    """Indexed code symbols matching an exact name, with where each is."""
    try:
        started = monotonic()
        deadline = started + REQUEST_DEADLINE_SECONDS
        repo = _canonical_uuid("repo_id", repo_id)
        gen = _canonical_uuid("generation_id", generation_id)
        needle = _text("query", query, MAX_QUERY_CHARS)
        where = _text("path", path, MAX_PATH_CHARS) if path is not None else None
        if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
            raise ProductFailure(
                "invalid_request", 400, f"limit must be between 1 and {MAX_LIMIT}"
            )
        digest = _filter_digest(needle, where)
        after = _decode_cursor(cursor, repo, gen, digest) if cursor else None

        access = get_access()
        graph_wait = max(0.0, deadline - monotonic() - GRAPH_WAIT_HOLDBACK_SECONDS)
        # The accessor enforces the wait itself; the outer bound is a backstop
        # for a step it cannot interrupt (the generation lookup).
        graph = await _graph_call(
            access.acquire, repo, gen, graph_wait, until=monotonic() + graph_wait + 1.0
        )
        matches = await _within(
            deadline - FINAL_CHECK_RESERVE_SECONDS,
            lambda: asyncio.to_thread(_search, graph, needle, where),
        )
        page = matches.page(after, limit)

        enrich_until = min(
            monotonic() + ENRICHMENT_SECONDS,
            deadline - FINAL_CHECK_RESERVE_SECONDS - COMMIT_RESERVE_SECONDS,
        )
        report = await product_graph_location.locate_candidates(
            page, _declaration_fetcher(repo, gen, access), deadline=enrich_until
        )
        more = bool(page) and page[-1].canonical_id != matches.entries[-1].canonical_id
        next_cursor = (
            _encode_cursor(repo, gen, digest, page[-1].canonical_id) if more else None
        )

        limitations = [STANDING_LIMITATION, *report.limitations]
        if next_cursor:
            limitations.append(MORE_PAGES)
        commit, commit_notes = await _commit(
            repo, gen, deadline - FINAL_CHECK_RESERVE_SECONDS
        )
        env = envelope.EvidenceEnvelope(
            repo_id=repo,
            generation_id=gen,
            commit_sha=commit,
            coverage="partial" if (next_cursor or report.limitations) else "complete",
            limitations=[*limitations, *commit_notes],
        )
        # The final recheck: nothing is returned, not even an empty page, for a
        # generation that is no longer the ready one. It is never skipped; if it
        # cannot finish in the time left the answer is `unavailable`.
        await _graph_call(access.ensure_current, repo, gen, until=deadline)
        return ProductSymbols(
            repo_id=repo,
            generation_id=gen,
            commit_sha=env.commit_sha,
            query=needle,
            path=where,
            resolution=matches.resolution,  # type: ignore[arg-type]
            candidate_count=matches.count,
            candidates=[_candidate(e, report.locations[e.canonical_id]) for e in page],
            next_cursor=next_cursor,
            envelope=env,
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()


# --- S2: relationships ----------------------------------------------------------

RELATIONSHIPS_CURSOR_TAG = "relationships-v1"
MAX_RELATION_TYPE_VALUES = 10  # repeated values accepted before duplicates collapse
DIRECTIONS = ("outgoing", "incoming")

RELATIONSHIPS_LIMITATION = (
    "these are the relationships the index recorded around this entity, not every "
    "call or reference that exists; a target marked unresolved is a name the index "
    "could not bind, not proof of an external dependency; nothing here says what "
    "runs or in what order; read the source at the listed lines for the statement"
)
LIMITED_VISIBILITY_LIMITATION = (
    "some recorded edges are not shown because an endpoint is not available to "
    "this operation"
)
_NOTE_TEXT = {
    product_graph.NOTE_COUNT_MISMATCH: (
        "a stored call-site count disagrees with the recorded list; the list "
        "length is returned"
    ),
    product_graph.NOTE_EVIDENCE_MALFORMED: (
        "evidence recorded for some edges was not in the expected form and is omitted"
    ),
    product_graph.NOTE_DUPLICATE_RECORDS: (
        "some edges were stored more than once; stored_record_count says how often"
    ),
}


class RelationshipAnchor(BaseModel):
    canonical_id: str
    path: str
    symbol_path: Optional[str] = Field(
        default=None, description="Null for a file node."
    )


class ImportedName(BaseModel):
    name: str
    alias: Optional[str] = None


class EdgeEvidence(BaseModel):
    """Only fields the index recorded for this edge, from a fixed per-type
    allow-list. A field that was not recorded is ABSENT (never null, never a
    zero): there is no way to tell from the response what was not recorded
    except by its absence."""

    call_sites: Optional[list[int]] = Field(
        default=None,
        description=(
            "CALL: one-based lines of the recorded call sites in the CALLER's "
            "file, in recorded order, repeats kept, at most 64."
        ),
    )
    call_site_count: Optional[int] = Field(
        default=None, description="CALL: the exact number of recorded call sites."
    )
    call_sites_truncated: Optional[bool] = Field(
        default=None,
        description="CALL: true when call_site_count exceeds the list returned.",
    )
    confidence: Optional[float] = Field(
        default=None,
        description=(
            "CALL, INHERITS: the confidence of the aggregate edge as the index "
            "stored it. Neither a per-site probability nor a runtime frequency."
        ),
    )
    imports: Optional[list[ImportedName]] = Field(
        default=None, description="IMPORTS: imported names with aliases, at most 64."
    )
    import_count: Optional[int] = None
    imports_truncated: Optional[bool] = None
    bases: Optional[list[str]] = Field(
        default=None,
        description="INHERITS: base expressions as written, at most 64.",
    )
    base_count: Optional[int] = None
    bases_truncated: Optional[bool] = None
    method_name: Optional[str] = Field(default=None, description="OVERRIDES.")

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler):
        return {k: v for k, v in handler(self).items() if v is not None}


class RelationshipEdge(BaseModel):
    from_id: str
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    to_id: str
    from_path: Optional[str] = Field(
        default=None, description="Null for a placeholder."
    )
    to_path: Optional[str] = Field(default=None, description="Null for a placeholder.")
    target_resolution: Literal[
        "indexed_target", "unresolved_name", "unresolved_import_root"
    ] = Field(
        description=(
            "Of to_id. indexed_target: a node of this generation. "
            "unresolved_name: a name the index could not bind (a builtin, a "
            "third-party name, an ambiguous in-repo name or an unresolved "
            "receiver; the index does not say which). unresolved_import_root: an "
            "import names this root package and it did not resolve to an indexed "
            "module. None of these asserts an external dependency."
        )
    )
    symbolic_label: Optional[str] = Field(
        default=None,
        description="The stored label of an unresolved target; null otherwise.",
    )
    stored_record_count: int = Field(
        description="1, or more when the export stored this triple more than once."
    )
    evidence: EdgeEvidence


class ProductRelationships(BaseModel):
    repo_id: str
    generation_id: str
    commit_sha: Optional[str] = None
    anchor: RelationshipAnchor
    direction: Literal["outgoing", "incoming"]
    relation_types: list[str]
    total_edges: int = Field(
        description="Exact size of the whole filtered, visible edge set."
    )
    edges: list[RelationshipEdge]
    limited_visibility: bool = Field(
        description=(
            "True when at least one edge was left out because an endpoint is not "
            "available to this operation. Carries no count and no identity."
        )
    )
    next_cursor: Optional[str] = None
    envelope: EvidenceEnvelope


def _scope_digest(anchor: str, direction: str, types: tuple[str, ...]) -> str:
    raw = json.dumps([anchor, direction, list(types)], ensure_ascii=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _decode_edge_cursor(
    token: str, repo: str, gen: str, digest: str
) -> product_graph.EdgeKey:
    last = _unpack_cursor(token, RELATIONSHIPS_CURSOR_TAG, repo, gen, digest)
    if (
        isinstance(last, list)
        and len(last) == 3
        and all(isinstance(part, str) for part in last)
    ):
        return product_graph.EdgeKey(last[0], last[1], last[2])
    raise ProductFailure("invalid_request", 400, "cursor is not valid for this request")


def _relation_types(values: Optional[list[str]]) -> tuple[str, ...]:
    """The selected types: the default is CALL; anything outside the five stored
    structural types (DOCUMENTS included) or an empty selection is invalid."""
    if values is None:
        return product_graph.DEFAULT_RELATIONSHIP_TYPES
    if (
        not values
        or len(values) > MAX_RELATION_TYPE_VALUES
        or any(v not in product_graph.RELATIONSHIP_TYPES for v in values)
    ):
        raise ProductFailure(
            "invalid_request",
            400,
            "relation_types must name one or more of "
            + ", ".join(product_graph.RELATIONSHIP_TYPES),
        )
    return tuple(sorted(set(values)))


def _not_found() -> ProductFailure:
    # One response for an absent anchor, a placeholder, an import record, a
    # Markdown or configuration node and a withheld node, byte for byte: nothing
    # of the request is echoed and nothing varies (FR-081, E3a).
    return ProductFailure("not_found", 404, "no such entity in this generation")


def _enumerate(graph: CodebaseGraph, canonical_id: str, direction: str, types):
    anchor = product_graph.resolve_anchor(graph, canonical_id)
    if anchor is None:
        raise _not_found()
    try:
        return product_graph.enumerate_relationships(graph, anchor, direction, types)
    except product_graph.TooManyEdges as exc:
        raise ProductFailure(
            "resource_limit",
            413,
            "too many recorded edges for this selection; select fewer types",
            {
                "limit": "edges",
                "measured": exc.measured,
                "allowed": product_graph.MAX_EDGE_SCAN,
            },
        ) from exc


def _edge(record: product_graph.EdgeRecord) -> RelationshipEdge:
    return RelationshipEdge(
        from_id=record.from_id,
        relation_type=record.relation_type,  # type: ignore[arg-type]
        to_id=record.to_id,
        from_path=record.from_path,
        to_path=record.to_path,
        target_resolution=record.target_resolution,  # type: ignore[arg-type]
        symbolic_label=record.symbolic_label,
        stored_record_count=record.stored_record_count,
        evidence=EdgeEvidence(**record.evidence),
    )


@router.get(
    "/repos/{repo_id}/relationships",
    response_model=ProductRelationships,
    responses=ERRORS,
)
async def relationships(
    repo_id: str,
    generation_id: str,
    canonical_id: str,
    direction: str = "outgoing",
    relation_types: Optional[list[str]] = Query(default=None),
    limit: int = DEFAULT_LIMIT,
    cursor: Optional[str] = None,
):
    """The recorded direct edges around one exact anchor, in stored orientation."""
    try:
        started = monotonic()
        deadline = started + REQUEST_DEADLINE_SECONDS
        repo = _canonical_uuid("repo_id", repo_id)
        gen = _canonical_uuid("generation_id", generation_id)
        anchor_id = _text("canonical_id", canonical_id, MAX_QUERY_CHARS)
        if direction not in DIRECTIONS:
            raise ProductFailure(
                "invalid_request", 400, "direction must be outgoing or incoming"
            )
        types = _relation_types(relation_types)
        if type(limit) is not int or not 1 <= limit <= MAX_LIMIT:
            raise ProductFailure(
                "invalid_request", 400, f"limit must be between 1 and {MAX_LIMIT}"
            )
        digest = _scope_digest(anchor_id, direction, types)
        after = _decode_edge_cursor(cursor, repo, gen, digest) if cursor else None

        access = get_access()
        graph_wait = max(0.0, deadline - monotonic() - GRAPH_WAIT_HOLDBACK_SECONDS)
        graph = await _graph_call(
            access.acquire, repo, gen, graph_wait, until=monotonic() + graph_wait + 1.0
        )
        try:
            found = await _within(
                deadline - FINAL_CHECK_RESERVE_SECONDS,
                lambda: asyncio.to_thread(
                    _enumerate, graph, anchor_id, direction, types
                ),
            )
        except ProductFailure as exc:
            if exc.code == "not_found":
                # A generation that has moved on is `stale`, whatever was asked.
                await _graph_call(access.ensure_current, repo, gen, until=deadline)
            raise
        page_keys = found.page(after, limit)
        # Off the event loop and inside the budget: stored evidence lists can be
        # long, and describing a page must never stall other requests.
        records, notes = await _within(
            deadline - FINAL_CHECK_RESERVE_SECONDS,
            lambda: asyncio.to_thread(product_graph.describe_edges, graph, page_keys),
        )
        more = bool(page_keys) and page_keys[-1] != found.keys[-1]
        next_cursor = (
            _pack_cursor(
                RELATIONSHIPS_CURSOR_TAG,
                repo,
                gen,
                digest,
                [
                    page_keys[-1].relation_type,
                    page_keys[-1].from_id,
                    page_keys[-1].to_id,
                ],
            )
            if more
            else None
        )

        limitations = [RELATIONSHIPS_LIMITATION]
        limitations += [_NOTE_TEXT[n] for n in sorted(notes)]
        if found.limited_visibility:
            limitations.append(LIMITED_VISIBILITY_LIMITATION)
        if next_cursor:
            limitations.append(MORE_PAGES)
        commit, commit_notes = await _commit(
            repo, gen, deadline - FINAL_CHECK_RESERVE_SECONDS
        )
        env = envelope.EvidenceEnvelope(
            repo_id=repo,
            generation_id=gen,
            commit_sha=commit,
            coverage="partial"
            if (next_cursor or notes or found.limited_visibility)
            else "complete",
            limitations=[*limitations, *commit_notes],
        )
        await _graph_call(access.ensure_current, repo, gen, until=deadline)
        return ProductRelationships(
            repo_id=repo,
            generation_id=gen,
            commit_sha=env.commit_sha,
            anchor=RelationshipAnchor(
                canonical_id=found.anchor.canonical_id,
                path=found.anchor.path,
                symbol_path=found.anchor.symbol_path,
            ),
            direction=direction,  # type: ignore[arg-type]
            relation_types=list(found.relation_types),
            total_edges=found.count,
            edges=[_edge(r) for r in records],
            limited_visibility=found.limited_visibility,
            next_cursor=next_cursor,
            envelope=env,
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()


# --- S3: trace (product API 0.14.0) -----------------------------------------------

TRACE_LIMITATION = (
    "this is the bounded first-discovery tree of recorded edges from the start, "
    "each node attributed to the first edge that reached it: not every path, not "
    "all callers or callees, not an execution order and not an impact assessment; "
    "unresolved names are listed as gaps and are not followed; a node absent here "
    "is not thereby unreachable; read the source at the listed lines for the "
    "statement"
)
DEPTH_LIMITED_LIMITATION = (
    "the depth limit stopped the walk with matching edges still unexplored"
)
TRUNCATED_LIMITATION = (
    "the node limit stopped the walk before every reachable indexed node was included"
)
GAPS_TRUNCATED_LIMITATION = "more unresolved names were found than the gap limit lists"


class TraceLimits(BaseModel):
    max_depth: int
    max_nodes: int
    max_gaps: int


class TraceEdge(BaseModel):
    from_id: str
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    to_id: str
    evidence: EdgeEvidence


class TraceHop(BaseModel):
    depth: int = Field(description="Edges from the start, at least 1.")
    parent_id: str = Field(
        description="The node this one was first reached from (a start or a hop)."
    )
    node: RelationshipAnchor
    edge: TraceEdge = Field(
        description="The first edge that reached this node, in stored orientation."
    )


class TraceGap(BaseModel):
    parent_id: str
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    reason: Literal["unresolved_name", "unresolved_import_root"] = Field(
        description=(
            "The index could not bind this name to an indexed node. It does not "
            "say the name is external or where it is defined."
        )
    )
    symbolic_label: Optional[str] = None
    call_sites: Optional[list[int]] = None
    call_site_count: Optional[int] = None
    call_sites_truncated: Optional[bool] = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler):
        return {k: v for k, v in handler(self).items() if v is not None}


class ProductTrace(BaseModel):
    repo_id: str
    generation_id: str
    commit_sha: Optional[str] = None
    start: RelationshipAnchor
    direction: Literal["outgoing", "incoming"]
    relation_types: list[str]
    limits: TraceLimits
    hops: list[TraceHop]
    gaps: list[TraceGap]
    depth_limited: bool = Field(
        description=(
            "True only when an unexplored matching edge was cut off by max_depth."
        )
    )
    truncated: bool = Field(
        description=(
            "True only when max_nodes stopped the walk before an unvisited "
            "indexed node."
        )
    )
    gaps_truncated: bool
    limited_visibility: bool = Field(
        description=(
            "True when at least one edge was left out because an endpoint is not "
            "available to this operation. Carries no count and no identity."
        )
    )
    envelope: EvidenceEnvelope


def _bounded(name: str, value: int, default_ceiling: int) -> int:
    if type(value) is not int or not 1 <= value <= default_ceiling:
        raise ProductFailure(
            "invalid_request", 400, f"{name} must be between 1 and {default_ceiling}"
        )
    return value


def _trace_walk(graph, canonical_id, direction, types, max_depth, max_nodes):
    anchor = product_graph.resolve_anchor(graph, canonical_id)
    if anchor is None:
        raise _not_found()
    try:
        return product_graph.trace(
            graph, anchor, direction, types, max_depth, max_nodes
        )
    except product_graph.TooManyEdges as exc:
        raise ProductFailure(
            "resource_limit",
            413,
            "the trace would examine too many recorded edges; "
            "select fewer types or a smaller depth",
            {
                "limit": "edges",
                "measured": exc.measured,
                "allowed": product_graph.MAX_TRACE_SCAN,
            },
        ) from exc


def _anchor_model(info: product_graph.AnchorInfo) -> RelationshipAnchor:
    return RelationshipAnchor(
        canonical_id=info.canonical_id, path=info.path, symbol_path=info.symbol_path
    )


def _trace_hop(hop: product_graph.TraceHop) -> TraceHop:
    edge = hop.edge
    return TraceHop(
        depth=hop.depth,
        parent_id=hop.parent_id,
        node=_anchor_model(hop.node),
        edge=TraceEdge(
            from_id=edge.from_id,
            relation_type=edge.relation_type,  # type: ignore[arg-type]
            to_id=edge.to_id,
            evidence=EdgeEvidence(**edge.evidence),
        ),
    )


def _trace_gap(gap: product_graph.TraceGap) -> TraceGap:
    return TraceGap(
        parent_id=gap.parent_id,
        relation_type=gap.relation_type,  # type: ignore[arg-type]
        reason=gap.reason,  # type: ignore[arg-type]
        symbolic_label=gap.symbolic_label,
        **gap.evidence,
    )


def _trace_limitations(result: product_graph.TraceResult) -> list[str]:
    out = [TRACE_LIMITATION]
    out += [_NOTE_TEXT[n] for n in sorted(result.notes)]
    for flag, text in (
        (result.depth_limited, DEPTH_LIMITED_LIMITATION),
        (result.truncated, TRUNCATED_LIMITATION),
        (result.gaps_truncated, GAPS_TRUNCATED_LIMITATION),
        (result.limited_visibility, LIMITED_VISIBILITY_LIMITATION),
    ):
        if flag:
            out.append(text)
    return out


@router.get("/repos/{repo_id}/trace", response_model=ProductTrace, responses=ERRORS)
async def trace(
    repo_id: str,
    generation_id: str,
    canonical_id: str,
    direction: str = "outgoing",
    relation_types: Optional[list[str]] = Query(default=None),
    max_depth: int = product_graph.TRACE_DEFAULT_DEPTH,
    max_nodes: int = product_graph.TRACE_DEFAULT_NODES,
):
    """A bounded first-discovery tree of recorded edges around one exact anchor."""
    try:
        started = monotonic()
        deadline = started + REQUEST_DEADLINE_SECONDS
        repo = _canonical_uuid("repo_id", repo_id)
        gen = _canonical_uuid("generation_id", generation_id)
        anchor_id = _text("canonical_id", canonical_id, MAX_QUERY_CHARS)
        if direction not in DIRECTIONS:
            raise ProductFailure(
                "invalid_request", 400, "direction must be outgoing or incoming"
            )
        types = _relation_types(relation_types)
        depth = _bounded("max_depth", max_depth, product_graph.TRACE_MAX_DEPTH)
        nodes = _bounded("max_nodes", max_nodes, product_graph.TRACE_MAX_NODES)

        access = get_access()
        graph_wait = max(0.0, deadline - monotonic() - GRAPH_WAIT_HOLDBACK_SECONDS)
        graph = await _graph_call(
            access.acquire, repo, gen, graph_wait, until=monotonic() + graph_wait + 1.0
        )
        try:
            result = await _within(
                deadline - FINAL_CHECK_RESERVE_SECONDS,
                lambda: asyncio.to_thread(
                    _trace_walk, graph, anchor_id, direction, types, depth, nodes
                ),
            )
        except ProductFailure as exc:
            if exc.code == "not_found":
                # A generation that has moved on is `stale`, whatever was asked.
                await _graph_call(access.ensure_current, repo, gen, until=deadline)
            raise
        commit, commit_notes = await _commit(
            repo, gen, deadline - FINAL_CHECK_RESERVE_SECONDS
        )
        partial = (
            result.depth_limited
            or result.truncated
            or result.gaps_truncated
            or result.limited_visibility
            or bool(result.notes)
        )
        env = envelope.EvidenceEnvelope(
            repo_id=repo,
            generation_id=gen,
            commit_sha=commit,
            coverage="partial" if partial else "complete",
            limitations=[*_trace_limitations(result), *commit_notes],
        )
        await _graph_call(access.ensure_current, repo, gen, until=deadline)
        return ProductTrace(
            repo_id=repo,
            generation_id=gen,
            commit_sha=env.commit_sha,
            start=_anchor_model(result.start),
            direction=direction,  # type: ignore[arg-type]
            relation_types=list(result.relation_types),
            limits=TraceLimits(
                max_depth=result.max_depth,
                max_nodes=result.max_nodes,
                max_gaps=result.max_gaps,
            ),
            hops=[_trace_hop(h) for h in result.hops],
            gaps=[_trace_gap(g) for g in result.gaps],
            depth_limited=result.depth_limited,
            truncated=result.truncated,
            gaps_truncated=result.gaps_truncated,
            limited_visibility=result.limited_visibility,
            envelope=env,
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()
