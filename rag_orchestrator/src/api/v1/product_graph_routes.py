# rag_orchestrator/src/api/v1/product_graph_routes.py
"""
Structural navigation over the stored graph, read side (spec 028, MCP-2, #578).

S1 publishes `GET /v1/product/repos/{repo_id}/symbols`: which indexed code
entities match an exact name, whether that is none, one or several, and where
each is, with an honest basis. Relationships and trace follow in later slices.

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

from fastapi import APIRouter
from pydantic import BaseModel, Field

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


def _encode_cursor(repo: str, gen: str, digest: str, last_id: str) -> str:
    raw = json.dumps(
        [CURSOR_TAG, repo, gen, digest, last_id],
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


def _decode_cursor(token: str, repo: str, gen: str, digest: str) -> str:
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
        and values[:4] == [CURSOR_TAG, repo, gen, digest]
        and isinstance(values[4], str)
    ):
        return values[4]
    raise bad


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
