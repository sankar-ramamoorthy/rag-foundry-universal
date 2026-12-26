# rag_orchestrator/src/core/service.py
# ADR-045 Hybrid Vector + Graph RAG (HTTP-only, clean boundaries)

import asyncio
import hashlib
import logging
import re
import uuid
from dataclasses import asdict, dataclass
from typing import List, Optional, Callable, Dict, Any, Set, cast
import httpx

from fastapi import HTTPException
from pydantic import BaseModel, Field

from src.core.config import get_settings
from src.core.citations import Citation
from src.core.envelope import EvidenceEnvelope
from shared.embedders.query import embed_query
from shared.embedders.factory import get_embedder

from shared.retrieval.retrieval_plan import (
    ExpansionMetadata,
    RetrievalConstraints,
    RetrievalPlan,
)
from rag_orchestrator.src.retrieval.execute_plan import execute_retrieval_plan
from rag_orchestrator.src.retrieval.agent_adapter import (
    build_final_context_manifest,
    assemble_context,
    conservative_token_count,
    build_sources,
    prepare_chunks_for_agent,
)
from rag_orchestrator.src.retrieval.exact_source_preservation import (
    prioritize_exact_sources,
)
from rag_orchestrator.src.retrieval.named_symbol_first import (
    promote_named_symbol_chunks,
)
from rag_orchestrator.src.retrieval.types import RetrievedChunk, RetrievedContext
from src.core.reranker import rerank_chunks
from src.core.search_completeness import combined_status, is_unfinished

from rag_orchestrator.src.retrieval.codebase_utils import (
    canonical_id_from_metadata,
    doc_type_from_metadata,
    provenance_from_metadata,
    extract_canonical_ids_from_chunks,
    dedupe_near_identical_chunks,
)
from rag_orchestrator.src.retrieval.evidence_trace import (
    compute_partial_evidence_survival,
    finalize_evidence_survival,
)
from rag_orchestrator.src.retrieval.traversal_selector import (
    select_traversal_strategies,
    execute_traversals_from_seeds_detailed,
    expand_mentioned_methods,
)
from rag_orchestrator.src.retrieval.codebase_queries import CodebaseGraph
from rag_orchestrator.src.retrieval.provenance_diagnostics import (
    ClaimType,
    diagnose_manifest,
)
from rag_orchestrator.src.retrieval.repository_overview_policy import (
    assess_repository_overview,
    canonical_evidence_ids,
    evidence_obligation,
    qualify_historical_note_answer,
    render_repository_overview_policy,
    select_current_evidence,
)
from rag_orchestrator.src.retrieval.repository_typed_facts import (
    EXPERIMENTS,
    render_typed_facts,
)
from rag_orchestrator.src.retrieval.repository_structured_results import (
    build_architecture_result,
    build_inventory_result,
    build_service_result,
    render_architecture_answer,
    render_inventory_answer,
    render_service_answer,
    validate_architecture_result,
    validate_inventory_result,
    validate_service_result,
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def _new_trace_id() -> str:
    """WP-T1b: one trace_id per /v1/rag request."""
    return uuid.uuid4().hex


def _llm_correlation_headers(
    trace_id: str, repo_id: Optional[str], generation_id: Optional[Any]
) -> Dict[str, str]:
    """Issue #344: correlation headers for llm_service's opt-in provider
    capture. They never change the /generate body or generation."""
    headers = {"X-Trace-Id": trace_id}
    if repo_id:
        headers["X-Repo-Id"] = str(repo_id)
    if generation_id:
        headers["X-Generation-Id"] = str(generation_id)
    return headers


def _log_stage(trace_id: str, stage: str, **fields: Any) -> None:
    """
    WP-T1b: one structured-ish log line per retrieval-pipeline checkpoint,
    all carrying the same trace_id so a single request's stages can be
    correlated (by grepping for the trace_id) without reconstructing the
    call by hand from unrelated log lines. Deliberately plain `logging`,
    not a new structured-logging/tracing framework -- see WP-T1's scope
    note in DOCS/audit/WP-T1-retrieval-evidence-trace.md (that belongs to
    Phase 4's WP-E5, sequenced after this).
    """
    rendered = " ".join(f"{key}={value}" for key, value in fields.items())
    logger.info(f"trace_id={trace_id} stage={stage} {rendered}".rstrip())


# ------------------------------------------------------------------
# Response Model
# ------------------------------------------------------------------


class RAGResult(BaseModel):
    answer: str
    sources: List[str]
    repo_id: str
    retrieval_plan: Dict[str, Any]
    # WP-M5: model actually used by llm_service (incl. WP-M2 fallbacks)
    model_used: Optional[str] = None
    model_alias: Optional[str] = None
    fallback_from: Optional[str] = None
    # Issue #489: what actually ran, as reported by llm_service.
    effective: Optional[Dict[str, Any]] = None
    # WP-T1b: one ID connecting every stage-event log line for this
    # request, for evidence-survival tracing.
    trace_id: Optional[str] = None
    # Whether the optional cross-encoder reranker actually ran for this
    # request (WP-S8) -- lets an A/B comparison confirm which arm a given
    # response came from, independent of the flag's current default.
    reranked: bool = False
    # Issue #406: set by the route layer, never by run_rag itself.
    envelope: Optional[EvidenceEnvelope] = None
    citations: List[Citation] = Field(default_factory=list)


# ------------------------------------------------------------------
# REPO RESOLUTION (HTTP via ingestion_service)
# ------------------------------------------------------------------


async def resolve_repo_id_http(repo_id: Optional[str]) -> str:
    """
    Resolve repo_id using ingestion_service /v1/repos endpoint.
    """
    settings = get_settings()
    repos_url = f"{settings.INGESTION_SERVICE_URL}/v1/repos"

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(repos_url)
        if resp.status_code != 200:
            raise HTTPException(500, "Failed to fetch repositories")

        repos = resp.json()

        # If repo explicitly provided → validate
        if repo_id:
            if any(r["id"] == repo_id for r in repos):
                logger.info(f"Using explicit repo_id: {repo_id[:8]}...")
                return repo_id
            raise HTTPException(404, "Repository not found")

        # Otherwise use first complete repo
        complete = [r for r in repos if r.get("status") == "completed"]
        if complete:
            selected = complete[0]["id"]
            logger.info(f"Using first complete repo: {selected[:8]}...")
            return selected

    raise HTTPException(400, "No complete repositories available")


# ------------------------------------------------------------------
# GRAPH API: canonical_ids → document_ids
# ------------------------------------------------------------------


async def canonical_to_document_map_http(
    repo_id: str,
    canonical_ids: Set[str],
) -> Dict[str, str]:
    """
    Resolve canonical_ids to a canonical_id → document_id map via the
    ingestion_service graph API. The mapping (not just a set) lets the
    caller apply the expansion ranking when capping fetched docs
    (issue #30 Part 3).
    """
    if not canonical_ids:
        return {}

    settings = get_settings()
    # Issue #107: POST with a JSON body, not GET with a query string. A
    # combined seed+expansion canonical_id set of a few hundred entries
    # (routine on a dense repo/query, e.g. a large monorepo) can produce
    # a query string long enough to exceed the server's URL/header
    # length limit, which previously came back as a plain HTTP 400 that
    # this function's except-and-swallow turned into an empty mapping --
    # identical, from every caller's perspective, to "none of these
    # canonical_ids matched anything." That silently broke graph
    # expansion (every expanded canonical_id fails to resolve a
    # document_id, so none get fetched) whenever the combined ID count
    # got large enough, with no visible error anywhere. Confirmed live:
    # a 344-canonical_id GET request to this endpoint returned 400
    # "Invalid HTTP request received." while the same lookup one ID at a
    # time succeeded. A POST body has no such practical size limit.
    url = f"{settings.INGESTION_SERVICE_URL}/v1/graph/repos/{repo_id}/nodes/lookup"
    payload = {"canonical_ids": sorted(canonical_ids)}

    async with httpx.AsyncClient(timeout=200) as client:
        try:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()

            mapping = {
                node["canonical_id"]: node["document_id"]
                for node in data.get("nodes", [])
                if node.get("canonical_id") and node.get("document_id")
            }
            logger.info(
                f"Graph API: {len(canonical_ids)} canonical_ids → "
                f"{len(mapping)} document_ids"
            )
            return mapping

        except httpx.HTTPStatusError as e:
            logger.error(
                f"Graph lookup failed with HTTP {e.response.status_code} for "
                f"{len(canonical_ids)} canonical_ids: {e.response.text[:200]!r}"
            )
            return {}
        except Exception as e:
            logger.warning(f"Graph lookup failed: {e}")
            return {}


# ------------------------------------------------------------------
# HYBRID RETRIEVAL (Vector → Canonical → Graph → Docs → Chunks)
# ------------------------------------------------------------------


@dataclass(frozen=True)
class ExpansionRanking:
    """
    WP-T1a: `_rank_expanded_canonical_ids`'s result, extended with the
    relation type and originating seed for each expanded canonical_id
    (previously computed by traversal_selector and then discarded) so
    `hybrid_retrieve` can populate RetrievalPlan.expansion_metadata
    instead of leaving it always empty.
    """

    expanded_ranked: List[str]
    relation_type_by_canonical_id: Dict[str, str]
    source_seed_by_canonical_id: Dict[str, str]
    # Issue #257/#254: canonical_ids admitted only because the query
    # explicitly named them (`expand_mentioned_methods`), not ordinary
    # CALL/DEFINES-adjacency expansion. Lets `hybrid_retrieve` identify
    # which *documents* earned the narrow context-allocation priority
    # bump (#254 follow-up) without re-deriving it from strategy_index,
    # which this dataclass otherwise discards.
    explicit_mention_canonical_ids: Set[str]


def _rank_expanded_canonical_ids(
    query: str,
    repo_id: str,
    seed_canonical_ids: Set[str],
) -> ExpansionRanking:
    """
    Graph-expand from every seed and return expanded canonical_ids,
    most seed-adjacent first, seeds excluded. The order drives the
    MAX_EXPANDED_DOCS cap (issue #30 Part 3).
    """
    if not seed_canonical_ids:
        return ExpansionRanking([], {}, {}, set())

    from rag_orchestrator.src.retrieval.codebase_utils import get_cached_graph

    graph: CodebaseGraph = get_cached_graph(repo_id)
    strategies = select_traversal_strategies(query, seed_canonical_ids)
    # F-12: expand from every seed, not just the longest-named one
    candidates = execute_traversals_from_seeds_detailed(
        graph, seed_canonical_ids, strategies
    )
    # Issue #257: a class that reaches the candidate set only via a
    # *different* seed's non-DEFINES expansion never gets its own DEFINES
    # children explored (`_seed_and_defines_descendants` only covers a
    # class/method that is itself a seed). Take one additional, bounded,
    # query-driven DEFINES hop when the query explicitly names one of an
    # already-candidate class's methods.
    mentioned_candidates = expand_mentioned_methods(
        graph, query, candidates, seed_canonical_ids
    )
    explicit_mention_cids = {c.node.canonical_id for c in mentioned_candidates}
    candidates = candidates + mentioned_candidates
    # Preserve relation priority; within a relation prefer query-matching
    # symbols over arbitrary alphabetical truncation under the document cap.
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    candidates.sort(
        key=lambda candidate: (
            candidate.strategy_index,
            -len(
                terms
                & set(
                    re.findall(
                        r"[a-z0-9]+",
                        candidate.node.canonical_id.lower(),
                    )
                )
            ),
        )
    )
    expanded_ranked: List[str] = []
    relation_type_by_cid: Dict[str, str] = {}
    source_seed_by_cid: Dict[str, str] = {}
    for candidate in candidates:
        cid = candidate.node.canonical_id
        if cid in seed_canonical_ids:
            continue
        expanded_ranked.append(cid)
        relation_type_by_cid[cid] = candidate.relation_type
        source_seed_by_cid[cid] = candidate.source_seed_canonical_id
    return ExpansionRanking(
        expanded_ranked, relation_type_by_cid, source_seed_by_cid,
        explicit_mention_cids,
    )


async def _fetch_expanded_doc_chunks(
    expanded_doc_ids: List[str],
    *,
    query_embedding: Optional[List[float]] = None,
    repo_id: Optional[str] = None,
    ingestion_id: Optional[str] = None,
) -> List[tuple[str, List[Dict[str, Any]]]]:
    """
    Fetch chunks for the capped expanded docs concurrently (bounded by
    MAX_CONCURRENT_DOC_FETCHES), k=EXPANDED_DOC_CHUNKS per doc. Results
    come back in expanded_doc_ids order, so output stays deterministic.
    """
    settings = get_settings()
    doc_url = f"{settings.VECTOR_STORE_URL}/v1/vectors/search-by-doc"
    fetch_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_DOC_FETCHES)

    async with httpx.AsyncClient(timeout=200) as client:

        async def fetch_one(doc_id: str) -> tuple[str, List[Dict[str, Any]]]:
            async with fetch_semaphore:
                try:
                    resp = await client.post(
                        doc_url,
                        json={
                            "document_id": doc_id,
                            "k": settings.EXPANDED_DOC_CHUNKS,
                            "query_vector": query_embedding,
                            "repo_id": repo_id,
                            "ingestion_id": ingestion_id,
                        },
                    )
                    if resp.status_code == 200:
                        return doc_id, resp.json().get("results", [])
                    logger.warning(
                        f"search-by-doc non-200 for {doc_id[:8]}: {resp.status_code}"
                    )
                except Exception as e:
                    logger.warning(f"Failed fetching expanded doc {doc_id[:8]}: {e}")
                return doc_id, []

        return list(
            await asyncio.gather(*(fetch_one(doc_id) for doc_id in expanded_doc_ids))
        )


def _add_chunks(
    doc_id: str,
    results: List[Dict[str, Any]],
    seen_chunk_ids: Set[str],
    retrieved_chunks_by_document: Dict[str, List[RetrievedChunk]],
) -> List[RetrievedChunk]:
    """Append result rows as RetrievedChunks, skipping seen chunk_ids."""
    added: List[RetrievedChunk] = []
    for index, r in enumerate(results):
        if r["chunk_id"] in seen_chunk_ids:
            continue
        seen_chunk_ids.add(r["chunk_id"])
        metadata = r.get("metadata", {})
        chunk = RetrievedChunk(
            document_id=doc_id,
            chunk_id=r["chunk_id"],
            text=r["text"],
            score=r.get("score"),
            metadata=metadata,
            canonical_id=canonical_id_from_metadata(metadata) or None,
            # Preserve persisted identity; fetch order is separate provenance.
            chunk_index=metadata.get("chunk_index"),
            fetch_position=index,
            # Issue #142: for the doc-type-aware seed tie-break.
            doc_type=doc_type_from_metadata(metadata),
            # Issue #199 (Stage B2): transport only, not consulted below.
            provenance=provenance_from_metadata(metadata),
        )
        added.append(chunk)
        retrieved_chunks_by_document.setdefault(doc_id, []).append(chunk)
    return added


def _build_expansion_metadata(
    *,
    expanded_ranked: List[str],
    expanded_doc_ids: List[str],
    ranking: "ExpansionRanking",
    canonical_to_doc: Dict[str, str],
    retrieved_chunks_by_document: Dict[str, List[RetrievedChunk]],
) -> Dict[str, ExpansionMetadata]:
    """
    WP-T1a: populate RetrievalPlan.expansion_metadata (previously always
    {} on this path) with the relation type and source seed for every
    expanded document that actually survived the cap and had chunks
    fetched -- restricted to expanded_doc_ids (the post-cap list) so this
    exactly matches the set of documents run_rag treats as "expanded"
    elsewhere, with no behavior change to what gets fetched or ranked.
    """
    expansion_metadata: Dict[str, ExpansionMetadata] = {}
    expanded_doc_ids_with_chunks = set(expanded_doc_ids) & set(
        retrieved_chunks_by_document.keys()
    )
    for cid in expanded_ranked:
        doc_id = canonical_to_doc.get(cid)
        if (
            not doc_id
            or doc_id not in expanded_doc_ids_with_chunks
            or doc_id in expansion_metadata
        ):
            continue
        source_seed_cid = ranking.source_seed_by_canonical_id.get(cid)
        source_doc_id = (
            canonical_to_doc.get(source_seed_cid) if source_seed_cid else None
        )
        if not source_doc_id:
            continue
        expansion_metadata[doc_id] = ExpansionMetadata(
            source_document_id=source_doc_id,
            relation_type=ranking.relation_type_by_canonical_id.get(cid, "UNKNOWN"),
        )
    return expansion_metadata


def _apply_doc_type_tie_break(
    chunks: List[RetrievedChunk],
    top_k: int,
    epsilon: float,
    implementation_doc_types: frozenset,
) -> List[RetrievedChunk]:
    """
    Issue #142 (fix for #141): select the top_k seed chunks from a wider
    candidate pool, preferring an "implementation" doc_type (python
    source / rust source / etc.) over any other doc_type (chiefly
    markdown_section / markdown_module) when their scores are within
    `epsilon` of each other.

    This is a near-tie preference, not a hard reorder or filter: a
    documentation chunk that is unambiguously the best match (its score
    margin over every implementation-doc_type candidate exceeds epsilon)
    is left exactly where vector search ranked it, so a genuinely
    documentation-seeking query is unaffected. It only corrects the
    specific failure mode issue #141 demonstrated -- a near-verbatim
    text match inflating a documentation chunk's score into a band where
    it's statistically indistinguishable from the real answer.

    `chunks` must already be sorted by score descending (vector search's
    own order); this function does not re-sort by anything other than
    the tie-break itself. Requires the caller to have over-fetched (see
    settings.DOC_TYPE_TIE_BREAK_SEED_POOL_SIZE) when top_k < len(chunks)
    is meant to matter -- if the pool is already == top_k, this is a
    no-op by construction (nothing to promote from beyond the cut line).
    """
    if not chunks or top_k >= len(chunks):
        return chunks

    remaining = list(chunks)
    selected: List[RetrievedChunk] = []
    while remaining and len(selected) < top_k:
        best = remaining[0]
        best_score = best.score if best.score is not None else 0.0
        chosen = best
        for candidate in remaining[1:]:
            candidate_score = candidate.score if candidate.score is not None else 0.0
            if best_score - candidate_score > epsilon:
                break  # remaining is score-sorted; nothing further qualifies
            if (
                candidate.doc_type in implementation_doc_types
                and best.doc_type not in implementation_doc_types
            ):
                chosen = candidate
                break
        selected.append(chosen)
        remaining.remove(chosen)
    return selected


def _seed_search_k(top_k: int, settings) -> int:
    """Issue #142: over-fetch a wider candidate pool when the doc-type
    tie-break is enabled -- see _apply_doc_type_tie_break's docstring for
    why this is load-bearing, not cosmetic."""
    if not settings.DOC_TYPE_TIE_BREAK_ENABLED:
        return top_k
    return max(top_k, settings.DOC_TYPE_TIE_BREAK_SEED_POOL_SIZE)


async def _query_generation(repo_id: str) -> str:
    settings = get_settings()
    url = f"{settings.INGESTION_SERVICE_URL}/v1/repos/{repo_id}/generation"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Repository generation unavailable; retry") from exc
    generation = data.get("ingestion_id")
    if data.get("generation_status") != "ready" or not generation:
        raise HTTPException(503, "Repository is not ready; retry")
    return str(generation)


async def _verify_generation(repo_id: str, expected: str) -> None:
    if await _query_generation(repo_id) != expected:
        raise HTTPException(409, "Repository generation changed; retry")


async def _fetch_repository_overview(
    repo_id: str, expected_generation: str, strict_generation: bool = False
) -> dict[str, Any] | None:
    """Read the pinned generation's deterministic ORIENT inventory.

    A missing inventory is a diagnostic gap, not a reason to fail an otherwise
    valid RAG request. The policy renderer then instructs generation to report
    the gap instead of inventing current structure.
    """
    settings = get_settings()
    url = f"{settings.INGESTION_SERVICE_URL}/v1/repos/{repo_id}/orient"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url)
            if response.status_code == 200:
                payload = response.json()
                if payload.get("ingestion_id") != expected_generation:
                    if strict_generation:
                        raise HTTPException(409, "ORIENT generation mismatch; retry")
                    logger.info(
                        "ORIENT inventory generation mismatch: expected=%s actual=%s",
                        expected_generation,
                        payload.get("ingestion_id"),
                    )
                    return None
                return payload
            logger.info("ORIENT inventory unavailable: status=%s", response.status_code)
    except httpx.HTTPError as exc:
        logger.info("ORIENT inventory unavailable: %s", exc)
    return None


async def _fetch_repository_graph(
    repo_id: str, expected_generation: str
) -> dict[str, Any] | None:
    """Read graph facts, then check that the selected generation stayed pinned."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.get(
                f"{settings.INGESTION_SERVICE_URL}/v1/graph/repos/{repo_id}"
            )
            response.raise_for_status()
        await _verify_generation(repo_id, expected_generation)
        graph = response.json()
        if graph.get("generation_status") == "ready":
            return graph
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.info("Repository graph unavailable for typed facts: %s", exc)
    return None


def _structured_overview_focus(query: str, obligation: str) -> str | None:
    """Route only the measured finite-claim families; other queries keep RAG."""
    question = query.lower().strip()
    if obligation == "current_architecture" and "architectural map" in question:
        return "q4"
    if obligation != "current_structure":
        return None
    if question == "i need information about the repo structure.":
        return "q1"
    if "actual directory, service, and package structure" in question:
        return "q2" if " of this repository" in question else "q3"
    return None


async def _fetch_compose_snapshot(
    repo_id: str, generation_id: str
) -> dict[str, Any]:
    settings = get_settings()
    url = f"{settings.INGESTION_SERVICE_URL}/v1/repos/{repo_id}/compose-snapshot"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(url, params={"generation_id": generation_id})
            if response.status_code == 409:
                raise HTTPException(409, "Repository generation changed; retry")
            if response.status_code == 404:
                raise HTTPException(
                    503, "Compose snapshot unavailable; re-ingest repository"
                )
            response.raise_for_status()
            snapshot = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Compose snapshot unavailable; retry") from exc
    if snapshot.get("ingestion_id") != generation_id:
        raise HTTPException(409, "Compose snapshot generation mismatch; retry")
    return snapshot


async def _validated_compose_files(
    repo_id: str, generation_id: str, inventory: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    snapshot = await _fetch_compose_snapshot(repo_id, generation_id)
    documents = snapshot.get("compose_documents")
    if not isinstance(documents, dict) or not documents:
        raise HTTPException(503, "No Compose source content in generation")
    if snapshot.get("commit_sha") != inventory.get("commit_sha"):
        raise HTTPException(409, "Compose source commit mismatch; retry")
    expected_paths = {row["compose_file"] for row in inventory.get("services", [])}
    if not expected_paths.issubset(documents):
        raise HTTPException(503, "Compose snapshot omits declared source files")
    if any(
        not isinstance(entry, dict)
        or not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", "")))
        or not isinstance(entry.get("content"), dict)
        or not isinstance(entry["content"].get("services"), dict)
        for entry in documents.values()
    ):
        raise HTTPException(503, "Invalid Compose snapshot content")
    return (
        {path: entry["content"] for path, entry in documents.items()},
        {path: entry["sha256"] for path, entry in documents.items()},
    )


async def _structured_overview_answer(
    repo_id: str,
    generation_id: str,
    focus: str,
    inventory: dict[str, Any] | None,
    repository_name: str | None,
) -> tuple[str, dict[str, Any], list[str]]:
    if inventory is None:
        raise HTTPException(503, "Current structural inventory unavailable")
    if focus == "q1":
        try:
            result = build_inventory_result(inventory)
            errors = validate_inventory_result(result, inventory)
        except (TypeError, ValueError) as exc:
            raise HTTPException(503, "Incomplete structural inventory") from exc
        if errors:
            raise HTTPException(503, "Structural fact validation failed")
        answer = render_inventory_answer(result)
        await _verify_generation(repo_id, generation_id)
        evidence = sorted({
            *(row["compose_file"] for row in inventory["services"]),
            *(row["path"] for row in inventory["manifests"]),
        })
        return answer, {
            "focus": focus,
            "generation_id": generation_id,
            "evidence_apis": [f"/v1/repos/{repo_id}/orient"],
            "schema": result["schema"],
            "result": result,
            "source_snapshots": {},
            "validation_errors": errors,
        }, evidence
    graph = await _fetch_repository_graph(repo_id, generation_id)
    if graph is None:
        raise HTTPException(503, "Current repository graph unavailable")
    service_result = build_service_result(inventory, graph)
    errors = validate_service_result(service_result, inventory, graph)
    if errors:
        raise HTTPException(503, "Structural fact validation failed")
    evidence = sorted({
        row["compose_file"] for row in inventory.get("services", [])
    })
    source_snapshots: dict[str, str] = {}
    if focus in {"q2", "q3"}:
        answer = render_service_answer(service_result, focus)
        if focus == "q3":
            answer = (
                f"Selected repository: {repository_name or repo_id} "
                f"(repo_id {repo_id}, generation {generation_id}).\n" + answer
            )
        result = service_result
    else:
        compose_files, source_snapshots = await _validated_compose_files(
            repo_id, generation_id, inventory
        )
        result = build_architecture_result(service_result, graph, compose_files)
        errors = validate_architecture_result(
            result, service_result, graph, compose_files
        )
        if errors:
            raise HTTPException(503, "Architecture fact validation failed")
        answer = render_architecture_answer(result)
        evidence = sorted(set(evidence) | set(compose_files))
    await _verify_generation(repo_id, generation_id)
    return answer, {
        "focus": focus,
        "generation_id": generation_id,
        "evidence_apis": [
            f"/v1/repos/{repo_id}/orient",
            f"/v1/graph/repos/{repo_id}",
        ] + (
            [f"/v1/repos/{repo_id}/compose-snapshot"] if focus == "q4" else []
        ),
        "schema": result["schema"],
        "result": result,
        "source_snapshots": source_snapshots,
        "validation_errors": errors,
    }, evidence


async def _overview_policy_text(
    repo_id: str,
    generation_id: str,
    inventory: dict[str, Any] | None,
    assessment: dict[str, Any],
    obligation: str,
    repository_name: str | None,
    claim_selection: bool,
    experiment: str,
) -> tuple[str, dict[str, str]]:
    policy_text = render_repository_overview_policy(
        repo_id,
        inventory,
        assessment,
        obligation if claim_selection else "current_structure",
        repository_name,
    )
    eligible = (
        claim_selection
        and inventory is not None
        and experiment in EXPERIMENTS
        and (
            obligation == "current_architecture"
            if experiment == "architecture_edges"
            else obligation == "current_structure"
        )
    )
    if not eligible or inventory is None:
        return policy_text, {}
    graph = await _fetch_repository_graph(repo_id, generation_id)
    if graph is None:
        return policy_text, {"typed_fact_experiment_gap": "graph_unavailable"}
    return (
        render_typed_facts(experiment, inventory, graph, repo_id, repository_name),
        {"typed_fact_experiment": experiment},
    )


async def _fetch_repository_name(repo_id: str, expected_generation: str) -> str | None:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{settings.INGESTION_SERVICE_URL}/v1/repos")
            response.raise_for_status()
        for item in response.json():
            if (
                item.get("id") == repo_id
                and item.get("ingestion_id") == expected_generation
            ):
                return item.get("display_name") or item.get("name")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        logger.info("Repository name unavailable: %s", exc)
    return None


async def _fetch_canonical_overview_chunks(
    repo_id: str,
    generation_id: str,
    query_embedding: List[float],
    canonical_id: str,
) -> tuple[str | None, List[RetrievedChunk]]:
    """Resolve one selected-repository source, then fetch its pinned chunks."""
    settings = get_settings()
    url = f"{settings.INGESTION_SERVICE_URL}/v1/graph/repos/{repo_id}/nodes/lookup"
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(url, json={"canonical_ids": [canonical_id]})
        response.raise_for_status()
    nodes = response.json().get("nodes", [])
    node = next(
        (item for item in nodes if item.get("canonical_id") == canonical_id),
        None,
    )
    if not node or not node.get("document_id"):
        return None, []
    doc_id = str(node["document_id"])
    fetched = await _fetch_expanded_doc_chunks(
        [doc_id],
        query_embedding=query_embedding,
        repo_id=repo_id,
        ingestion_id=generation_id,
    )
    rows = fetched[0][1] if fetched else []
    chunks = _add_chunks(doc_id, rows, set(), {})
    chunks = [chunk for chunk in chunks if chunk.canonical_id == canonical_id]
    await _verify_generation(repo_id, generation_id)
    return doc_id, chunks


def _prepend_policy_chunks(
    agent_chunks: List[Dict[str, Any]],
    policy_chunks: List[Dict[str, Any]],
    max_total_chunks: int,
) -> List[Dict[str, Any]]:
    """Prioritize selected canonical evidence without duplicating a chunk."""
    policy_ids = {chunk["chunk_id"] for chunk in policy_chunks}
    return (
        policy_chunks
        + [chunk for chunk in agent_chunks if chunk["chunk_id"] not in policy_ids]
    )[:max_total_chunks]


def _sort_passages(chunks_by_document: Dict[str, List[RetrievedChunk]]) -> None:
    for chunks in chunks_by_document.values():
        chunks.sort(key=lambda c: (-(c.score or 0.0), c.chunk_id))


async def _apply_overview_selection(
    chunks: List[Dict[str, Any]],
    query: str,
    repo_id: str,
    generation_id: str,
    query_embedding: List[float],
    max_chunks_per_doc: int,
    max_total_chunks: int,
    claim_selection: bool,
    legacy_selection: bool,
) -> tuple[List[Dict[str, Any]], set[str], str, dict[str, Any]]:
    obligation = evidence_obligation(query)
    selected_ids = (
        canonical_evidence_ids(obligation)
        if claim_selection
        else canonical_evidence_ids("repository_purpose")
        if legacy_selection
        else ()
    )
    policy_document_ids: set[str] = set()
    trace: dict[str, Any] = {}
    selected_found: list[str] = []
    for selected_id in selected_ids:
        policy_doc_id, policy_chunks = await _fetch_canonical_overview_chunks(
            repo_id,
            generation_id,
            query_embedding,
            selected_id,
        )
        if policy_doc_id and policy_chunks:
            policy_ready = prepare_chunks_for_agent(
                RetrievedContext({policy_doc_id: policy_chunks}),
                document_order=[policy_doc_id],
                max_chunks_per_doc=max_chunks_per_doc,
                max_total_chunks=max_total_chunks,
            )
            chunks = _prepend_policy_chunks(
                chunks,
                [cast(Dict[str, Any], c) for c in policy_ready],
                max_total_chunks,
            )
            policy_document_ids.add(policy_doc_id)
            selected_found.append(selected_id)
    if selected_ids:
        trace["policy_selected_canonical_ids"] = selected_found
    if claim_selection:
        chunks, excluded = select_current_evidence(chunks, obligation)
        trace["evidence_obligation"] = obligation
        trace["excluded_evidence"] = excluded
    return chunks, policy_document_ids, obligation, trace


async def _search_seeds(
    search_url: str, payload: Dict[str, Any], fallback_filter: Dict[str, Any]
) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """Seed search, retried without ``source_type`` when it finds nothing.

    The retry must never leave the repository or the requested language, or
    queries against a sparsely-populated scope silently answer from outside it
    (issue #30 Part 1; WP-L6a extends the same reasoning to language). The
    second value is the combined ``search_status`` of both searches (#176).
    """
    statuses: List[Optional[str]] = []
    async with httpx.AsyncClient(timeout=200) as client:
        resp = await client.post(search_url, json=payload)
        if resp.status_code == 200:
            statuses.append(resp.json().get("search_status"))
        if resp.status_code != 200 or not resp.json().get("results"):
            logger.info("No code chunks found. Falling back to repo-scoped search.")
            payload["metadata_filter"] = fallback_filter
            resp = await client.post(search_url, json=payload)
            if resp.status_code == 200:
                statuses.append(resp.json().get("search_status"))
        resp.raise_for_status()
        return resp.json().get("results", []), combined_status(statuses)


async def hybrid_retrieve(
    query: str,
    repo_id: str,
    query_embedding: List[float],
    top_k: int = 20,
    language: Optional[str] = None,
    trace_canonical_ids: Optional[Set[str]] = None,
    trace_id: Optional[str] = None,
) -> tuple[Dict[str, List[RetrievedChunk]], Dict[str, Any]]:
    """
    Implements ADR-045 hybrid retrieval pipeline.

    `trace_id` (WP-T1b) identifies this request across every stage-event
    log line hybrid_retrieve emits; generated if omitted, so callers that
    invoke hybrid_retrieve directly (e.g. tests, notebooks) still get one.

    `trace_canonical_ids` (issue #89) is an optional evaluation/debug hook:
    when given, the returned retrieval_plan_dict carries a
    "_evidence_trace_partial" entry recording, for each of those canonical
    IDs, whether it was found by vector search, found by graph expansion (and
    at what rank), survived the MAX_EXPANDED_DOCS cap, and had a chunk
    fetched. It costs nothing when omitted (the default, used by every
    production call) and does not affect retrieval behavior either way.

    `language` (WP-L6a, #85) optionally scopes the seed search to one
    language (python/typescript/javascript); omitted, retrieval is
    unfiltered by language exactly as before this feature existed. The
    scope survives the source_type-relaxation fallback below the same way
    repo_id already does (issue #30 Part 1) — graph-traversal expansion
    needs no separate language filter, since it only ever expands from an
    already-scoped seed set.

    Returns:
        retrieved_chunks_by_document,
        retrieval_plan_dict
    """
    settings = get_settings()
    trace_id = trace_id or _new_trace_id()
    logger.info(f"🔄 Hybrid retrieval | repo={repo_id[:8]} | q='{query[:50]}...'")

    search_url = f"{settings.VECTOR_STORE_URL}/v1/vectors/search"
    generation_id = await _query_generation(repo_id)
    seed_filter: Dict[str, Any] = {
        "source_type": "code",
        "repo_id": repo_id,
        "ingestion_id": generation_id,
    }
    if language:
        seed_filter["language"] = language
    seed_k = _seed_search_k(top_k, settings)
    payload = {
        "query_vector": query_embedding,
        "k": seed_k,
        "metadata_filter": seed_filter,
    }

    fallback_filter: Dict[str, Any] = {
        "repo_id": repo_id,
        "ingestion_id": generation_id,
    }
    if language:
        fallback_filter["language"] = language
    raw_results, search_status = await _search_seeds(
        search_url, payload, fallback_filter
    )

    retrieved_chunks_by_document: Dict[str, List[RetrievedChunk]] = {}
    seen_chunk_ids: Set[str] = set()
    seed_chunks: List[RetrievedChunk] = []
    for r in raw_results:
        doc_id = r.get("document_id") or r.get("metadata", {}).get("document_id")
        if not doc_id:
            continue
        seed_chunks.extend(
            _add_chunks(doc_id, [r], seen_chunk_ids, retrieved_chunks_by_document)
        )

    # Issue #65: drop near-duplicate seed chunks (a module/root artifact
    # whose sole child covers ~the same text) before they consume top-k
    # candidate slots. Only seed chunks are populated in
    # retrieved_chunks_by_document at this point — expansion below adds
    # more, untouched by this filter.
    seed_chunks = dedupe_near_identical_chunks(seed_chunks)

    # Issue #142 (fix for #141): narrow the (possibly over-fetched) seed
    # pool down to top_k, preferring implementation doc_types over
    # documentation-about-implementation within a near-tie score band.
    # A no-op when the flag is off (seed_k == top_k above, so there's
    # nothing beyond the cut line to promote from).
    seed_chunks = _apply_doc_type_tie_break(
        seed_chunks,
        top_k,
        settings.DOC_TYPE_TIE_BREAK_EPSILON,
        settings.IMPLEMENTATION_DOC_TYPES,
    )

    kept_chunk_ids = {c.chunk_id for c in seed_chunks}
    retrieved_chunks_by_document = {
        doc_id: kept
        for doc_id, doc_chunks in retrieved_chunks_by_document.items()
        if (kept := [c for c in doc_chunks if c.chunk_id in kept_chunk_ids])
    }

    seed_canonical_ids = extract_canonical_ids_from_chunks(seed_chunks)
    logger.info(
        f"📊 {len(seed_chunks)} chunks → {len(seed_canonical_ids)} canonical_ids"
    )
    _log_stage(
        trace_id,
        "retrieval.seed.completed",
        seed_chunks=len(seed_chunks),
        seed_canonical_ids=len(seed_canonical_ids),
        seed_docs=len(retrieved_chunks_by_document),
        search_status=search_status,
    )

    # #170 (WP-R7): _rank_expanded_canonical_ids -> get_cached_graph makes
    # a synchronous generation check (#168/WP-R5) on every call plus, on a
    # cache miss, a synchronous full-graph HTTP fetch; off the event loop.
    ranking = await asyncio.to_thread(
        _rank_expanded_canonical_ids,
        query,
        repo_id,
        seed_canonical_ids,
    )
    expanded_ranked = ranking.expanded_ranked
    expanded_canonical_ids = set(expanded_ranked)
    _log_stage(
        trace_id,
        "graph.expand.completed",
        expanded_canonical_ids=len(expanded_canonical_ids),
    )

    all_canonical_ids = seed_canonical_ids | expanded_canonical_ids
    canonical_to_doc = await canonical_to_document_map_http(repo_id, all_canonical_ids)

    # Issue #254 (context-allocation follow-up to #257): documents reached
    # only via an explicit `ClassName.method_name` mention, for run_rag to
    # give a narrow, bounded context-allocation priority bump ahead of
    # ordinary seeds -- never a blanket "all expansion before seeds"
    # reversal. Computed here, not in run_rag, because only this function
    # has the canonical_id -> document_id mapping.
    explicit_mention_document_ids = {
        canonical_to_doc[cid]
        for cid in ranking.explicit_mention_canonical_ids
        if cid in canonical_to_doc
    }

    seed_doc_ids = set(retrieved_chunks_by_document.keys())

    # Issue #30 Part 3: cap expansion breadth. Rank order is preserved
    # from execute_traversals_from_seeds; docs beyond MAX_EXPANDED_DOCS
    # are counted as considered but never fetched.
    expanded_doc_ids: List[str] = []
    expanded_doc_seen: Set[str] = set(seed_doc_ids)
    for cid in expanded_ranked:
        doc_id = canonical_to_doc.get(cid)
        if not doc_id or doc_id in expanded_doc_seen:
            continue
        expanded_doc_seen.add(doc_id)
        expanded_doc_ids.append(doc_id)

    expanded_docs_considered = len(expanded_doc_ids)
    expanded_doc_ids = expanded_doc_ids[: settings.MAX_EXPANDED_DOCS]
    _log_stage(
        trace_id,
        "expansion.cap.applied",
        expanded_docs_considered=expanded_docs_considered,
        expanded_docs_used=len(expanded_doc_ids),
    )

    passage_doc_ids = list(retrieved_chunks_by_document) + expanded_doc_ids
    fetched = await _fetch_expanded_doc_chunks(
        passage_doc_ids,
        query_embedding=query_embedding,
        repo_id=repo_id,
        ingestion_id=generation_id,
    )
    # Requests specify a count, not stored ordinal ranges.
    chunks_requested_by_document = dict.fromkeys(
        passage_doc_ids,
        settings.EXPANDED_DOC_CHUNKS,
    )
    chunks_returned_by_document: Dict[str, List[int]] = {}
    for doc_id, doc_results in fetched:
        added = _add_chunks(
            doc_id, doc_results, seen_chunk_ids, retrieved_chunks_by_document
        )
        chunks_returned_by_document[doc_id] = [
            c.chunk_index for c in added if c.chunk_index is not None
        ]
    _sort_passages(retrieved_chunks_by_document)
    _log_stage(
        trace_id,
        "chunks.fetch.completed",
        docs_fetched=len(expanded_doc_ids),
        docs_with_chunks=sum(1 for _, results in fetched if results),
        total_docs=len(retrieved_chunks_by_document),
    )

    expansion_metadata = _build_expansion_metadata(
        expanded_ranked=expanded_ranked,
        expanded_doc_ids=expanded_doc_ids,
        ranking=ranking,
        canonical_to_doc=canonical_to_doc,
        retrieved_chunks_by_document=retrieved_chunks_by_document,
    )

    await _verify_generation(repo_id, generation_id)

    retrieval_plan_dict = {
        "generation_id": generation_id,
        # #176: carried to the evidence envelope and the evidence search.
        "search_status": search_status,
        "search_incomplete": is_unfinished(search_status),
        # WP-T1b: one ID connecting every stage-event log line above for
        # this request.
        "trace_id": trace_id,
        "seed_canonical_ids": sorted(seed_canonical_ids),
        "expanded_canonical_ids": sorted(expanded_canonical_ids),
        "seed_docs": len(seed_doc_ids),
        "expanded_docs_considered": expanded_docs_considered,
        "expanded_docs_used": len(expanded_doc_ids),
        "expanded_docs": len(expanded_doc_ids),
        "total_docs": len(retrieved_chunks_by_document),
        # WP-T1a: raw pieces run_rag needs to build a properly split
        # RetrievalPlan (seed_document_ids/expanded_document_ids used to
        # both be collapsed into one set with expansion_metadata always
        # empty). Kept in the dict (not popped) so they're also visible
        # in RAGResult.retrieval_plan for inspection.
        "seed_document_ids": sorted(seed_doc_ids),
        "expanded_document_ids": sorted(expansion_metadata.keys()),
        # Issue #254/#257: documents reached only via an explicit
        # `ClassName.method_name` mention -- run_rag gives these a bounded
        # context-allocation priority bump ahead of ordinary seeds. Never
        # affects which documents are expanded/fetched, only their later
        # ordering for chunk-budget assembly.
        "explicit_mention_document_ids": sorted(
            explicit_mention_document_ids & set(expansion_metadata.keys())
        ),
        "expansion_metadata": {
            doc_id: {
                "source_document_id": meta.source_document_id,
                "relation_type": meta.relation_type,
            }
            for doc_id, meta in expansion_metadata.items()
        },
        # WP-T1c: chunk-index-level detail on /search-by-doc fetches.
        "chunks_requested_by_document": chunks_requested_by_document,
        "chunks_returned_by_document": chunks_returned_by_document,
    }

    if trace_canonical_ids:
        fetched_doc_ids_with_chunks = {doc_id for doc_id, results in fetched if results}
        retrieval_plan_dict["_evidence_trace_partial"] = (
            compute_partial_evidence_survival(
                target_canonical_ids=trace_canonical_ids,
                seed_canonical_ids=seed_canonical_ids,
                expanded_ranked=expanded_ranked,
                canonical_to_doc=canonical_to_doc,
                expanded_doc_ids_used=expanded_doc_ids,
                fetched_doc_ids_with_chunks=fetched_doc_ids_with_chunks,
            )
        )

    logger.info(f"✅ Hybrid retrieval complete: {retrieval_plan_dict}")
    return retrieved_chunks_by_document, retrieval_plan_dict


def _prioritize_explicit_mentions(
    document_ids: List[str],
    explicit_mention_document_ids: List[str],
) -> List[str]:
    """
    Issue #254 (context-allocation follow-up to #257): move documents
    reached only via an explicit `ClassName.method_name` mention ahead of
    every other document, preserving relative order within each group
    otherwise. `document_ids` is seeds-then-expansion, in that order;
    `explicit_mention_document_ids` is the narrow, already-bounded subset
    of the expansion half that #257 admitted for an explicit mention.

    Deliberately narrow: this does not reorder expansion ahead of seeds
    in general (issue #30 Part 3's seed-first default is unchanged for
    every other document), and it never adds or removes a document --
    only reorders. A no-op (returns `document_ids` unchanged, same
    object identity) when nothing was explicitly mentioned, so every
    existing query's behavior is provably unaffected.
    """
    if not explicit_mention_document_ids:
        return document_ids
    promote = set(explicit_mention_document_ids)
    prioritized = [doc_id for doc_id in document_ids if doc_id in promote]
    rest = [doc_id for doc_id in document_ids if doc_id not in promote]
    return prioritized + rest


# ------------------------------------------------------------------
# MAIN RAG PIPELINE
# ------------------------------------------------------------------


def _order_named_symbol_first(
    agent_chunks: list[Any],
    query: str,
    enabled: bool,
    retrieval_plan_dict: dict[str, Any],
) -> list[Any]:
    if not enabled:
        return agent_chunks
    ordered, trace = promote_named_symbol_chunks(agent_chunks, query)
    retrieval_plan_dict["named_symbol_first"] = trace
    return ordered


async def prepare_rag_evidence(
    query: str, resolved_repo_id: str, trace_id: str, *,
    top_k: int = 20, max_chunks_per_doc: int = 5, max_total_tokens: int = 4096,
    chunk_filter_fn=None, language=None, trace_canonical_ids=None, rerank=None,
    claim_type=None, claim_selection=False, structured_answers=False,
    canonical_selection=False, named_symbol_first=False, provider_manages_window=False,
):
    """Build the ordinary pre-generation context and its passage manifest."""
    settings = get_settings()
    embedder = get_embedder(
        provider=settings.EMBEDDING_PROVIDER,
        ollama_base_url=settings.OLLAMA_BASE_URL,
        ollama_model=settings.OLLAMA_EMBED_MODEL,
        ollama_batch_size=settings.OLLAMA_BATCH_SIZE,
    )
    # #170 (WP-R7): embed_query -> OllamaEmbedder.embed makes a synchronous
    # requests.post; off the event loop.
    query_embedding = await asyncio.to_thread(embed_query, query, embedder)

    retrieved_chunks_by_document, retrieval_plan_dict = await hybrid_retrieve(
        query,
        resolved_repo_id,
        query_embedding,
        top_k,
        language=language,
        trace_canonical_ids=trace_canonical_ids,
        trace_id=trace_id,
    )
    retrieval_plan_dict["repository_overview_controls"] = {
        "claim_type": claim_type,
        "active": claim_type == "repository_overview",
        "claim_selection_enabled": claim_selection,
        "structured_answers_enabled": structured_answers,
        "canonical_selection_enabled": canonical_selection,
    }
    # NOTE: seed_document_ids here means "every document with retrieved
    # chunks, seed and expanded merged" -- prepare_chunks_for_agent below
    # relies on this dict's insertion order (seeds added before expanded
    # docs) to drop expansion first on truncation. It is NOT the same as
    # the true seed-only set used to build `plan` below (WP-T1a).
    #
    # Issue #254 (context-allocation follow-up to #257): that seed-before-
    # expansion ordering is deliberate (issue #30 Part 3) and stays the
    # default, but it also means a document reached *only* because the
    # query explicitly named one of its methods was being placed behind
    # every seed document regardless of that explicit relevance signal --
    # confirmed live to starve `agent.py#Agent.run`'s chunks out of the
    # 4096-byte context budget entirely, even though they were correctly
    # discovered and fetched (#258). `_prioritize_explicit_mentions` moves
    # just that narrow, already-bounded set of documents (and only those)
    # ahead of ordinary seeds -- not a blanket "expansion before seeds"
    # reversal, which would just invert the same bias.
    seed_document_ids = _prioritize_explicit_mentions(
        list(retrieved_chunks_by_document.keys()),
        retrieval_plan_dict.get("explicit_mention_document_ids", []),
    )

    # WP-T1a: build the RetrievalPlan from the actual seed/expanded split
    # and per-document expansion metadata hybrid_retrieve computed, instead
    # of collapsing everything into seed_document_ids with an always-empty
    # expansion_metadata.
    true_seed_document_ids = set(retrieval_plan_dict["seed_document_ids"])
    expanded_document_ids = set(retrieval_plan_dict["expanded_document_ids"])
    expansion_metadata = {
        doc_id: ExpansionMetadata(**meta)
        for doc_id, meta in retrieval_plan_dict["expansion_metadata"].items()
    }

    plan = RetrievalPlan(
        seed_document_ids=true_seed_document_ids,
        expanded_document_ids=expanded_document_ids,
        expansion_metadata=expansion_metadata,
        constraints=RetrievalConstraints(),
    )
    retrieved_context = execute_retrieval_plan(
        plan=plan,
        retrieved_chunks_by_document=retrieved_chunks_by_document,
        top_k_per_document=max_chunks_per_doc,
        debug=True,
    )

    agent_chunks_raw = prepare_chunks_for_agent(
        retrieved_context,
        document_order=seed_document_ids,
        max_chunks_per_doc=max_chunks_per_doc,
        # Issue #30 Part 3: real cap (was 9999). document_order lists
        # seed docs before expanded ones, so truncation drops expansion
        # first.
        max_total_chunks=settings.MAX_TOTAL_CHUNKS,
        filter_chunk=chunk_filter_fn,
        debug=True,
    )
    agent_chunks = [cast(Dict[str, Any], c) for c in agent_chunks_raw]

    chunk_limited_document_ids = {str(c["document_id"]) for c in agent_chunks}

    # WP-S8: optional cross-encoder reranker, off by default. `rerank`
    # (per-request) overrides settings.RERANK_ENABLED when explicitly
    # passed, so the same deployment can serve A/B-compared requests
    # without a redeploy.
    rerank_active = settings.RERANK_ENABLED if rerank is None else rerank
    if rerank_active:
        # #170 (WP-R7): CrossEncoder.predict is synchronous CPU/GPU work;
        # off the event loop.
        agent_chunks = await asyncio.to_thread(
            rerank_chunks,
            query,
            agent_chunks,
            top_k=settings.RERANK_TOP_K,
            model_name=settings.RERANK_MODEL,
        )
        _log_stage(trace_id, "rerank.applied", chunks_kept=len(agent_chunks))

    policy_document_ids: set[str] = set()
    obligation = "current_structure"
    if claim_type == "repository_overview":
        (
            agent_chunks,
            policy_document_ids,
            obligation,
            selection_trace,
        ) = await _apply_overview_selection(
            agent_chunks,
            query,
            resolved_repo_id,
            retrieval_plan_dict["generation_id"],
            query_embedding,
            max_chunks_per_doc,
            settings.MAX_TOTAL_CHUNKS,
            claim_selection,
            canonical_selection,
        )
        retrieval_plan_dict.update(selection_trace)

    # WP-T1c: two genuinely distinct survival stages, both computed before
    # the LLM call so the evidence trace and retrieval_plan can report
    # each separately instead of conflating them.
    #   1. survives_chunk_limits: made it past execute_retrieval_plan's
    #      per-document slice and prepare_chunks_for_agent's chunk-count
    #      limits -- this is `agent_chunks` as-is.
    #   2. reaches_final_context: of those, which also survive
    #      build_labeled_context's token-budget truncation.
    reranked_document_ids = {str(c["document_id"]) for c in agent_chunks}
    _log_stage(
        trace_id,
        "chunks.limit.applied",
        agent_chunks=len(agent_chunks),
        documents=len(chunk_limited_document_ids),
    )
    tokens_before_budget = assemble_context(agent_chunks, 2**63).token_count
    context_budget = max_total_tokens
    if not provider_manages_window:
        available = (
            settings.CONTEXT_WINDOW_TOKENS
            - settings.PROMPT_RESERVE_TOKENS
            - settings.OUTPUT_RESERVE_TOKENS - conservative_token_count(query)
        )
        context_budget = min(context_budget, max(0, available))
    # E1 #323: ordering-only; runs after the unbounded pool call above so the
    # observed pool matches the control. Diagnostic key is never read.
    agent_chunks = _order_named_symbol_first(
        agent_chunks, query, named_symbol_first, retrieval_plan_dict
    )
    agent_chunks, preservation_trace = prioritize_exact_sources(
        agent_chunks,
        query,
        context_budget,
        enabled=claim_type == "repository_overview" and claim_selection,
    )
    retrieval_plan_dict.update(preservation_trace)
    assembled = assemble_context(agent_chunks, context_budget)
    chunks_in_final_context = assembled.chunks
    final_context_document_ids = {
        cast(str, c["document_id"]) for c in chunks_in_final_context
    }
    _log_stage(
        trace_id,
        "context.token_budget.applied",
        tokens_before_budget=tokens_before_budget,
        chunks_in_final_context=len(chunks_in_final_context),
        documents=len(final_context_document_ids),
    )

    evidence_trace_partial = retrieval_plan_dict.pop("_evidence_trace_partial", None)
    if evidence_trace_partial is not None:
        retrieval_plan_dict["evidence_trace"] = finalize_evidence_survival(
            evidence_trace_partial,
            chunk_limited_document_ids,
            final_context_document_ids,
            reranked_document_ids=reranked_document_ids,
        )

    # Token budget
    token_count = assembled.token_count
    retrieval_plan_dict["token_count_method"] = "utf8_bytes_upper_estimate"
    retrieval_plan_dict["context_budget"] = context_budget
    retrieval_plan_dict["tokens_before_budget"] = tokens_before_budget
    retrieval_plan_dict["tokens_after_budget"] = token_count
    logger.info(f"Final context: ~{token_count} tokens from {len(agent_chunks)} chunks")

    # WP-T1d: structured pre-LLM-call record of exactly what crossed into
    # the assembled context -- built from the same chunk list
    # build_labeled_context joined, so it can never drift from what the
    # model actually receives.
    final_context_manifest = build_final_context_manifest(
        chunks_in_final_context,
        seed_document_ids=true_seed_document_ids,
        expansion_metadata=retrieval_plan_dict["expansion_metadata"],
        policy_document_ids=policy_document_ids,
    )
    retrieval_plan_dict["final_context_manifest"] = final_context_manifest
    _log_stage(
        trace_id,
        "context.finalized",
        manifest_entries=len(final_context_manifest),
    )

    # Issue #199 (ADR-053, Stage B3): shadow diagnostics only, only when
    # explicitly requested -- never affects agent_chunks/context_str/the
    # LLM call below. See provenance_diagnostics.py for the constraint.
    if claim_type is not None:
        retrieval_plan_dict["provenance_diagnostics"] = [
            asdict(finding)
            for finding in diagnose_manifest(claim_type, final_context_manifest)
        ]

    return assembled, retrieval_plan_dict, rerank_active, obligation, query_embedding


def _apply_delivery_receipt(assembled, plan, capacity, claim_type):
    """Use the serving candidate's confirmed prefix for citations and diagnostics."""
    if not isinstance(capacity, dict):
        raise HTTPException(502, "LLM service returned no valid evidence receipt.")
    count = capacity.get("delivered_passage_count")
    allowance = capacity.get("evidence_allowance_bytes")
    if (type(count) is not int or not 0 <= count <= len(assembled.passages)
            or type(allowance) is not int or allowance < 0):
        raise HTTPException(502, "LLM service returned no valid evidence receipt.")
    delivered = "\n\n".join(assembled.passages[:count]).encode("utf-8")
    digest = hashlib.sha256(delivered).hexdigest()
    if (digest != capacity.get("delivered_evidence_sha256")
            or len(delivered) > allowance):
        raise HTTPException(502, "LLM evidence receipt differs from the sent passages.")
    manifest = plan["final_context_manifest"]
    budget = plan["evidence_budget"]
    budget["omitted_by_provider_capacity"] = [
        row["chunk_id"] for row in manifest[count:]
    ]
    budget["delivered_evidence_bytes"] = len(delivered)
    if allowance < budget["effective_evidence_bytes"]:
        budget.update(effective_evidence_bytes=allowance, binding_limit="serving_model")
    plan["context_budget"] = budget["effective_evidence_bytes"]
    plan["tokens_after_budget"] = len(delivered)
    plan["final_context_manifest"] = manifest[:count]
    chunks = assembled.chunks[:count]
    delivered_docs = {chunk["document_id"] for chunk in chunks}
    for target in plan.get("evidence_trace", []):
        if (target["reaches_final_context"]
                and target["document_id"] not in delivered_docs):
            target.update(reaches_final_context=False, drop_reason="provider_capacity")
    if claim_type:
        plan["provenance_diagnostics"] = [
            asdict(finding)
            for finding in diagnose_manifest(claim_type, manifest[:count])
        ]
    return chunks


_ADMISSION_BASIS = {
    # llm_service capacity `method` -> (admission, how the window was known)
    "unknown_legacy_primary": ("unverified", "unknown"),
    "ollama_utf8_upper_bound": ("profile", "profile"),
    "ollama_profile": ("profile", "profile"),
    "ollama_rendered_utf8": ("runner", "runner"),
}


def _effective_with_capacity(
    result: Dict[str, Any],
    budget_trace: Dict[str, Any],
    delivered_passages: int,
    reserve_configured: int,
) -> Optional[Dict[str, Any]]:
    """Issue #490/#502: the effective record plus a bounded account of how
    evidence capacity shaped this answer, with four kinds of value kept apart.

    configured: the deployment's output reserve and evidence budget.
    requested:  the evidence bytes this request asked for.
    measured:   passages and bytes actually delivered; a window only when a
                profile or the serving runner verified it, otherwise None.
    enforced:   what was actually sent to the provider (`num_ctx`, output
                limit). A reserve that was only a header is not enforced.
    Digests and token-level detail are left out."""
    effective = result.get("effective")
    if effective is None:
        return None
    effective = {k: v for k, v in effective.items() if k != "enforced"}
    enforced = (result.get("effective") or {}).get("enforced") or {}
    capacity = result.get("capacity")
    if not isinstance(capacity, dict):
        return effective
    admission, basis = _ADMISSION_BASIS.get(
        capacity.get("method"), ("unverified", "unknown")
    )
    window = capacity.get("window_tokens")
    return {
        **effective,
        "capacity": {
            "admission": admission,
            "method": capacity.get("method"),
            "evidence": {
                "policy": budget_trace.get("policy"),
                "requested_bytes": budget_trace.get("requested_evidence_bytes"),
                "budget_bytes": budget_trace.get("effective_evidence_bytes"),
                "delivered_bytes": budget_trace.get("delivered_evidence_bytes"),
                "delivered_passages": delivered_passages,
            },
            "window": {
                "tokens": window if basis != "unknown" else None,
                "basis": basis,
                "enforced": "num_ctx" in enforced,
            },
            "output": {
                "reserve_tokens_configured": reserve_configured,
                "limit_enforced": enforced.get("max_tokens"),
            },
            "skipped_candidates": list(capacity.get("skipped_candidates") or []),
        },
    }


async def _generate_rag_answer(
    llm_context, query, passages, provider, model, trace_id, resolved_repo_id,
    generation_id, effective, settings, generation_settings=None,
    capture=False,
):
    llm_payload: dict[str, Any] = {"context": llm_context, "query": query}
    if passages is not None:
        llm_payload["evidence_passages"] = passages
    if generation_settings:
        llm_payload["settings"] = generation_settings
    params: Dict[str, str] = {}
    if provider:
        params["provider"] = provider
    if model:
        params["model"] = model

    llm_headers = _llm_correlation_headers(
        trace_id, resolved_repo_id, generation_id
    )

    if capture:
        llm_headers["X-LLM-Capture"] = "true"  # issue #492: this request only
    llm_headers["X-RAG-Capacity"] = "enlarged" if effective > 4096 else "compatibility"
    llm_headers["X-RAG-Output-Reserve"] = str(settings.OUTPUT_RESERVE_TOKENS)
    llm_url = f"{settings.LLM_SERVICE_URL}/generate"
    async with httpx.AsyncClient(timeout=200) as client:
        resp = await client.post(
            llm_url, json=llm_payload, params=params, headers=llm_headers
        )
        if resp.status_code == 413:
            raise HTTPException(413, resp.json())
        if resp.status_code == 422:
            # Issue #489: an unsupported setting names its field; relay it.
            body = resp.json()
            if isinstance(body, dict) and body.get("error") == "unsupported_setting":
                raise HTTPException(
                    422, f"{body.get('field')}: {body.get('detail')}"
                )
        resp.raise_for_status()
        return resp.json()


async def run_rag(
    query: str,
    repo_id: Optional[str] = None,
    top_k: int = 20,
    max_chunks_per_doc: int = 5,
    max_total_tokens: int = 4096,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    chunk_filter_fn: Optional[Callable[[RetrievedChunk], bool]] = None,
    language: Optional[str] = None,
    trace_canonical_ids: Optional[Set[str]] = None,
    rerank: Optional[bool] = None,
    claim_type: Optional[ClaimType] = None,
    repository_overview_claim_selection_enabled: Optional[bool] = None,
    repository_overview_structured_answers_enabled: Optional[bool] = None,
    repository_overview_canonical_selection_enabled: Optional[bool] = None,
    named_symbol_first: bool = False,
    context_mode: str = "auto",
    max_evidence_bytes: int | None = None,
    generation_settings: Optional[Dict[str, Any]] = None,
    capture: bool = False,
) -> RAGResult:
    settings = get_settings()
    claim_selection = (
        settings.REPOSITORY_OVERVIEW_CLAIM_SELECTION_ENABLED
        if repository_overview_claim_selection_enabled is None
        else repository_overview_claim_selection_enabled
    )
    structured_answers = (
        settings.REPOSITORY_OVERVIEW_STRUCTURED_ANSWERS_ENABLED
        if repository_overview_structured_answers_enabled is None
        else repository_overview_structured_answers_enabled
    )
    canonical_selection = (
        settings.REPOSITORY_OVERVIEW_CANONICAL_SELECTION_ENABLED
        if repository_overview_canonical_selection_enabled is None
        else repository_overview_canonical_selection_enabled
    )
    trace_id = _new_trace_id()
    _log_stage(trace_id, "rag.query.started", repo_id=repo_id, top_k=top_k)

    if context_mode not in {"auto", "compact", "custom"} or (
        (context_mode == "custom") != (max_evidence_bytes is not None)
    ):
        raise ValueError("invalid evidence budget mode or override")
    if max_evidence_bytes is not None and max_evidence_bytes <= 0:
        raise ValueError("max_evidence_bytes must be positive")
    requested = max_total_tokens if max_evidence_bytes is None else max_evidence_bytes
    if context_mode == "compact":
        requested = min(requested, settings.COMPACT_EVIDENCE_BYTES)
    allowance = min(requested, settings.MAX_EVIDENCE_BYTES)
    adaptive = context_mode == "custom" and claim_type != "repository_overview"
    resolved_repo_id = await resolve_repo_id_http(repo_id)

    assembled, retrieval_plan_dict, rerank_active, obligation, query_embedding = (
        await prepare_rag_evidence(
            query, resolved_repo_id, trace_id, top_k=top_k,
            max_chunks_per_doc=max_chunks_per_doc, max_total_tokens=allowance,
            chunk_filter_fn=chunk_filter_fn, language=language,
            trace_canonical_ids=trace_canonical_ids, rerank=rerank,
            claim_type=claim_type, claim_selection=claim_selection,
            structured_answers=structured_answers,
            canonical_selection=canonical_selection,
            named_symbol_first=named_symbol_first,
            provider_manages_window=adaptive,
        )
    )
    chunks_in_final_context = assembled.chunks
    final_context_manifest = retrieval_plan_dict["final_context_manifest"]
    context_str = assembled.text
    effective = retrieval_plan_dict["context_budget"]
    budget_trace = {
        "policy": "serving_model" if adaptive else "compatibility_v1",
        "mode": context_mode,
        "requested_evidence_bytes": requested, "effective_evidence_bytes": effective,
        "binding_limit": ("orchestrator_reserves" if effective < allowance else
                          "deployment_ceiling" if allowance < requested else "request"),
        "delivered_evidence_bytes": assembled.token_count,
        "omitted_by_byte_budget": assembled.omitted,
    }
    retrieval_plan_dict["evidence_budget"] = budget_trace
    llm_context = context_str
    if claim_type == "repository_overview":
        focus = _structured_overview_focus(query, obligation)
        orient_response = await _fetch_repository_overview(
            resolved_repo_id,
            retrieval_plan_dict["generation_id"],
            strict_generation=(
                structured_answers
                and focus is not None
            ),
        )
        repository_name = (
            await _fetch_repository_name(
                resolved_repo_id, retrieval_plan_dict["generation_id"]
            )
            if claim_selection
            else None
        )
        overview_assessment = assess_repository_overview(
            final_context_manifest, orient_response
        )
        retrieval_plan_dict["repository_overview_policy"] = overview_assessment
        if claim_selection:
            retrieval_plan_dict["repository_display_name"] = repository_name
        policy_text, typed_trace = await _overview_policy_text(
            resolved_repo_id,
            retrieval_plan_dict["generation_id"],
            orient_response,
            overview_assessment,
            obligation,
            repository_name,
            claim_selection,
            settings.REPOSITORY_OVERVIEW_TYPED_FACT_EXPERIMENT,
        )
        retrieval_plan_dict.update(typed_trace)
        llm_context = policy_text + "\nRETRIEVED EVIDENCE\n" + context_str

        if structured_answers and focus:
            answer, structured_trace, structured_sources = (
                await _structured_overview_answer(
                    resolved_repo_id,
                    retrieval_plan_dict["generation_id"],
                    focus,
                    orient_response,
                    repository_name,
                )
            )
            retrieval_plan_dict["structured_answer"] = structured_trace
            sources = list(dict.fromkeys(
                build_sources(chunks_in_final_context) + structured_sources
            ))
            return RAGResult(
                answer=answer,
                sources=sources,
                repo_id=resolved_repo_id,
                retrieval_plan=retrieval_plan_dict,
                trace_id=trace_id,
                reranked=rerank_active,
            )

    result = await _generate_rag_answer(
        llm_context, query, assembled.passages if adaptive else None,
        provider, model, trace_id, resolved_repo_id,
        retrieval_plan_dict.get("generation_id"), effective, settings,
        generation_settings, capture,
    )
    if adaptive:
        chunks_in_final_context = _apply_delivery_receipt(
            assembled, retrieval_plan_dict, result.get("capacity"), claim_type,
        )
    budget_trace["provider_capacity"] = result.get("capacity")
    budget_trace["provider_usage"] = result.get("usage")
    budget_trace["serving_model"] = result.get("model")
    _log_stage(
        trace_id,
        "llm.generate.completed",
        model=result.get("model"),
        fallback_from=result.get("fallback_from"),
    )
    answer, qualification_trace = qualify_historical_note_answer(
        query,
        chunks_in_final_context,
        str(result.get("response") or ""),
        enabled=claim_type == "repository_overview" and claim_selection
        and obligation == "explicit_source",
    )
    retrieval_plan_dict.update(qualification_trace)

    # Issue #30 Part 4: canonical IDs / paths, deduplicated, seeds first
    sources = build_sources(chunks_in_final_context)

    _log_stage(
        trace_id,
        "rag.query.completed",
        sources=len(sources),
        answer_chars=len(answer),
    )

    return RAGResult(
        answer=answer,
        sources=sources,
        repo_id=resolved_repo_id,
        retrieval_plan=retrieval_plan_dict,
        model_used=result.get("model"),
        model_alias=result.get("model_alias"),
        fallback_from=result.get("fallback_from"),
        effective=_effective_with_capacity(
            result, budget_trace, len(chunks_in_final_context),
            settings.OUTPUT_RESERVE_TOKENS,
        ),
        trace_id=trace_id,
        reranked=rerank_active,
    )
