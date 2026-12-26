# ingestion_service/src/core/db_utils.py
"""
Database utilities for ingestion_service.

This module centralizes all database access logic so that:
- API routes remain thin (HTTP only)
- DB logic is reusable and testable
- No duplicate SQL queries exist in endpoints
"""

from typing import Optional, List, Dict
from uuid import UUID
import logging

from sqlalchemy import Text, cast, func, text, select
from time import monotonic
from copy import deepcopy

from .database_session import read_snapshot
from .config import get_settings

from .database_session import get_sessionmaker
from .models import IngestionRequest
from shared.models.document_node import DocumentNode
from shared.models.document_relationship import DocumentRelationship

logger = logging.getLogger(__name__)
SessionLocal = get_sessionmaker()


# ==============================================================
# INGESTION HELPERS
# ==============================================================


def create_ingestion_request(
    source_type: str,
    metadata: Dict,
    ingestion_id: Optional[UUID] = None,
) -> UUID:
    """
    Create a new ingestion request row.
    """
    from uuid import uuid4

    if not ingestion_id:
        ingestion_id = uuid4()

    with SessionLocal() as session:
        req = IngestionRequest()
        req.ingestion_id = ingestion_id
        req.source_type = source_type
        req.ingestion_metadata = metadata
        req.status = "accepted"

        session.add(req)
        session.commit()

        logger.info(f"Created ingestion request {ingestion_id}")

    return ingestion_id


def get_ingestion_status(ingestion_id: UUID) -> Optional[str]:
    """
    Get ingestion status by ID.
    """
    with SessionLocal() as session:
        req = (
            session.query(IngestionRequest).filter_by(ingestion_id=ingestion_id).first()
        )
        return req.status if req else None


# ==============================================================
# CHUNK HELPERS
# ==============================================================


def get_chunk_texts_by_ingestion_id(ingestion_id: str) -> List[str]:
    """
    Return all chunk texts for a given ingestion_id.
    Used by llm_service summarization — no vector math involved.

    ADR compliance: ingestion_db is owned exclusively by ingestion_service.
    llm_service calls GET /v1/chunks/{ingestion_id} which calls this function.
    No other service queries ingestion_db directly.
    """
    from shared.models.vector_chunk import VectorChunk

    with SessionLocal() as session:
        rows = (
            session.query(VectorChunk.chunk_text)
            .filter(VectorChunk.ingestion_id == ingestion_id)
            .all()
        )
        texts = [row.chunk_text for row in rows]
        logger.info(
            f"DB: get_chunk_texts_by_ingestion_id "
            f"ingestion_id={ingestion_id} → {len(texts)} chunks"
        )
        return texts


# ==============================================================
# REPOSITORY HELPERS
# ==============================================================


def list_complete_repos() -> List[Dict]:
    """
    Return metadata for all repositories with completed ingestions.

    Each dict contains:
        repo_id
        ingestion_id
        status
        created_at
        file_count
        node_count
        ingestion_metadata
    """
    with SessionLocal() as session:
        repo_rows = (
            session.query(
                DocumentNode.repo_id,
                DocumentNode.ingestion_id,
                IngestionRequest.status,
                IngestionRequest.created_at,
            )
            .join(
                IngestionRequest,
                DocumentNode.ingestion_id == IngestionRequest.ingestion_id,
            )
            .filter(IngestionRequest.status == "completed")
            .group_by(
                DocumentNode.repo_id,
                DocumentNode.ingestion_id,
                IngestionRequest.status,
                IngestionRequest.created_at,
            )
            .all()
        )

        results: List[Dict] = []

        # JSON columns can't be grouped in Postgres, so fetch the
        # ingestion metadata (git_url/local_path/…) in a second query
        # keyed by the already-grouped ingestion_ids (issue #30 Part 5).
        ingestion_ids = [row[1] for row in repo_rows]
        metadata_by_ingestion = (
            dict(
                session.query(
                    IngestionRequest.ingestion_id,
                    IngestionRequest.ingestion_metadata,
                )
                .filter(IngestionRequest.ingestion_id.in_(ingestion_ids))
                .all()
            )
            if ingestion_ids
            else {}
        )

        for repo_id, ingestion_id, status, created_at in repo_rows:
            node_count = (
                session.query(func.count(DocumentNode.document_id))
                .filter(DocumentNode.repo_id == repo_id)
                .scalar()
            )

            file_count = (
                session.query(func.count(func.distinct(DocumentNode.relative_path)))
                .filter(DocumentNode.repo_id == repo_id)
                .scalar()
            )

            results.append(
                {
                    "repo_id": repo_id,
                    "ingestion_id": ingestion_id,
                    "status": status,
                    "created_at": created_at,
                    "file_count": int(file_count or 0),
                    "node_count": int(node_count or 0),
                    "ingestion_metadata": metadata_by_ingestion.get(ingestion_id),
                }
            )

        logger.info(f"DB: Found {len(results)} complete repositories")

        return results


def list_ingestion_ids_for_repo(repo_id: str) -> List[str]:
    """
    Return every historical ingestion_id ever associated with repo_id.

    #166: repo_id is now persisted directly on ingestion_requests (set at
    HTTP accept time), so this is the primary source and — unlike the old
    document_nodes-only lookup — still works after graph rows are gone
    (retry after a delete that failed partway through, an attempt that
    never wrote a single node). document_nodes.repo_id is kept as a
    fallback union for historical rows predating the repo_id column that
    the migration's backfill could not reach (should not happen post-
    backfill, but costs nothing to keep as a second source of truth).
    This intentionally does not filter by IngestionRequest.status: a repo
    delete must sweep every ingestion_id ever recorded for it, active or not.
    """
    with SessionLocal() as session:
        from_requests = (
            session.query(IngestionRequest.ingestion_id)
            .filter(IngestionRequest.repo_id == repo_id)
            .distinct()
            .all()
        )
        from_nodes = (
            session.query(DocumentNode.ingestion_id)
            .filter(DocumentNode.repo_id == repo_id)
            .distinct()
            .all()
        )
        ingestion_ids = sorted({str(row[0]) for row in (*from_requests, *from_nodes)})
        logger.info(
            f"DB: {len(ingestion_ids)} historical ingestion_id(s) found for "
            f"repo {repo_id[:8]}"
        )
        return ingestion_ids


def superseded_ingestion_ids_for_repo(
    repo_id: str,
    current_ingestion_id: str,
) -> List[str]:
    """Every historical ingestion_id for repo_id other than current_ingestion_id.

    #166: a successful rebuild's persist_graph atomically replaces
    document_nodes for repo_id (DocumentNode enforces one row per
    (repo_id, canonical_id), so two generations' graph rows can never
    coexist) -- but vector_store_service has no such constraint and keeps
    every ingestion_id's vectors until something explicitly deletes them.
    Left alone, every rebuild leaks the previous generation's vectors:
    they still match repo_id-filtered search after their document_ids have
    been deleted from document_nodes, degrading retrieval with dead links
    forever. Used only after the new generation is confirmed complete.
    """
    current = str(current_ingestion_id)
    return [i for i in list_ingestion_ids_for_repo(repo_id) if i != current]


def has_active_ingestion_for_repo(repo_id: str) -> bool:
    """True if repo_id has an accepted/running ingestion_requests row (#166).

    Used to reject a delete while a repository is actively being built, so
    delete and ingest never mutate the same repository concurrently even
    outside the advisory-lock race window (e.g. a delete arriving between
    admission and the repo lock being taken is still visible here once the
    accepted row is committed).
    """
    with SessionLocal() as session:
        active = (
            session.query(IngestionRequest.ingestion_id)
            .filter(
                IngestionRequest.repo_id == repo_id,
                IngestionRequest.status.in_(("accepted", "running")),
            )
            .first()
        )
        return active is not None


def delete_ingestion_requests(ingestion_ids: List[str]) -> int:
    """
    Delete ingestion_requests rows for the given ingestion_ids.

    Issue #158: this is the *last* step of a repo delete — ingestion_requests
    is the only durable record a retry could use to rediscover what still
    needs cleaning up if an earlier step (vector or graph deletion) failed
    partway, so it must not be removed until those steps have both
    succeeded for every id in the list. Idempotent: deleting an id that's
    already gone is a no-op, not an error.
    """
    if not ingestion_ids:
        return 0

    with SessionLocal() as session:
        deleted = (
            session.query(IngestionRequest)
            .filter(IngestionRequest.ingestion_id.in_(ingestion_ids))
            .delete(synchronize_session=False)
        )
        session.commit()
        logger.info(f"DB: deleted {deleted} ingestion_requests row(s)")
        return deleted


# ==============================================================
# GRAPH HELPERS
# ==============================================================


def _document_node_owner(session, repo_id: str) -> Optional[str]:
    """The single ingestion_id currently reflected in document_nodes for
    repo_id, or None if it has no graph rows right now.

    persist_graph atomically deletes+replaces ALL of repo_id's document_nodes
    inside one transaction (a transaction-scoped advisory lock keyed on
    repo_id serializes concurrent rebuilds — see CodebaseGraphPersistence.
    persist_graph). The writer protocol maintains one owner; the canonical-ID
    uniqueness constraint alone does not enforce that repository-wide invariant.
    scalar() rejects multiple owners instead of choosing an arbitrary one.
    """
    return (
        session.query(DocumentNode.ingestion_id)
        .filter(
            DocumentNode.repo_id == repo_id,
        )
        .distinct()
        .scalar()
    )


def resolve_current_generation(repo_id: str) -> Optional[str]:
    """Return the ingestion_id to serve graph reads from for repo_id (#166),
    or None if there is nothing safe to serve right now.

    Critically, persist_graph's atomic replace runs at *graph-build* time,
    well before embedding finishes and mark_completed is written — so
    "document_nodes currently holds ingestion_id X" does NOT by itself mean
    X's ingestion is complete (or even that X's vectors exist yet). Only
    return an ingestion_id whose ingestion_requests.status is "completed";
    a rebuild in flight (graph replaced, embedding still running, or the
    attempt later failed) must not be served as if it were a stable
    generation, even though its rows are the only ones physically present.
    """
    with SessionLocal() as session:
        owner = _document_node_owner(session, repo_id)
        if owner is None:
            return None
        status = (
            session.query(IngestionRequest.status)
            .filter(
                IngestionRequest.ingestion_id == owner,
            )
            .scalar()
        )
        return str(owner) if status == "completed" else None


def generation_status(repo_id: str) -> str:
    """ "ready" (document_nodes hold a completed generation), "building" (an
    ingestion is accepted/running for repo_id -- its document_nodes, if any,
    may be a not-yet-embedded rebuild and must not be treated as stable),
    "failed" (the most recent ingestion for repo_id failed and none is
    currently active), or "unknown" (no ingestion_requests row for repo_id
    at all, or the owner of its document_nodes has no matching row -- both
    should not happen post-migration but are handled rather than assumed).
    """
    with SessionLocal() as session:
        owner = _document_node_owner(session, repo_id)
        if owner is not None:
            status = (
                session.query(IngestionRequest.status)
                .filter(
                    IngestionRequest.ingestion_id == owner,
                )
                .scalar()
            )
            if status == "completed":
                return "ready"
            if status in ("accepted", "running"):
                return "building"
        latest_status = (
            session.query(IngestionRequest.status)
            .filter(
                IngestionRequest.repo_id == repo_id,
            )
            .order_by(IngestionRequest.created_at.desc())
            .limit(1)
            .scalar()
        )
        if latest_status in ("accepted", "running"):
            return "building"
        if latest_status == "failed":
            return "failed"
        return "unknown"


def file_content_hashes(
    repo_id: str,
    ingestion_id: str,
) -> Dict[str, Optional[str]]:
    """{canonical_id: content_hash} for repo_id's file-level nodes owned by
    ingestion_id (issue #196, R3/R6/T021).

    File-level nodes are identified by symbol_path IS NULL (ADR-031: a
    canonical_id with no #symbol suffix, one row per file). Read *before*
    persist_graph runs for the new generation, since persist_graph's
    upsert (R1) overwrites content_hash in place for changed files. A
    NULL content_hash (pre-#196 row) is returned as None rather than
    omitted, so snapshot_diff.classify() correctly reports it as
    "changed" (never-matching None != a real hash) instead of "new" --
    degrading safely per data-model.md, not making an incorrect reuse call.
    """
    with SessionLocal() as session:
        rows = (
            session.query(DocumentNode.canonical_id, DocumentNode.content_hash)
            .filter(
                DocumentNode.repo_id == repo_id,
                DocumentNode.ingestion_id == ingestion_id,
                DocumentNode.symbol_path.is_(None),
            )
            .all()
        )
        return dict(rows)


def generation_config_versions(
    ingestion_id: str,
) -> tuple[Optional[str], Optional[str]]:
    """(chunking_config_version, embedding_config_version) recorded for a
    generation's ingestion_requests row (issue #196, R4/T021), or
    (None, None) if the row is missing or predates #196 (both NULL).
    """
    with SessionLocal() as session:
        row = (
            session.query(
                IngestionRequest.chunking_config_version,
                IngestionRequest.embedding_config_version,
            )
            .filter(IngestionRequest.ingestion_id == ingestion_id)
            .one_or_none()
        )
        return tuple(row) if row is not None else (None, None)


def generation_lineage(ingestion_id: str) -> Dict:
    """Snapshot lineage for a single generation (issue #196, T032):
    {commit_sha, ingested_at, parent_generation_id, is_incremental}.

    Returns all-None/False if the row is missing. Callers gate this on
    generation_status == "ready" (contracts/repo-generation-lineage.md)
    -- this function itself does not check status.
    """
    with SessionLocal() as session:
        row = (
            session.query(
                IngestionRequest.commit_sha,
                IngestionRequest.finished_at,
                IngestionRequest.parent_generation_id,
                IngestionRequest.is_incremental,
            )
            .filter(IngestionRequest.ingestion_id == ingestion_id)
            .one_or_none()
        )
        if row is None:
            return {
                "commit_sha": None,
                "ingested_at": None,
                "parent_generation_id": None,
                "is_incremental": False,
            }
        commit_sha, ingested_at, parent_generation_id, is_incremental = row
        return {
            "commit_sha": commit_sha,
            "ingested_at": ingested_at,
            "parent_generation_id": (
                str(parent_generation_id) if parent_generation_id else None
            ),
            "is_incremental": bool(is_incremental),
        }


def record_structural_summary(ingestion_id: UUID, summary: Dict) -> None:
    """Persist the generation-aggregate ORIENT facts (issue #197) onto this
    generation's ingestion_requests row. Called once, at the same
    "finalize this generation's metadata" point as record_completion_lineage
    -- before mark_completed, so structural_summary is populated before the
    generation can ever be served as "ready".
    """
    with SessionLocal() as session:
        session.query(IngestionRequest).filter(
            IngestionRequest.ingestion_id == ingestion_id,
        ).update({"structural_summary": summary})
        session.commit()


def record_screening(ingestion_id: UUID, record: Dict) -> None:
    """Spec 026 FR-014: this generation's screening record."""
    with SessionLocal() as session:
        session.query(IngestionRequest).filter(
            IngestionRequest.ingestion_id == ingestion_id,
        ).update({"screening_record": record})
        session.commit()


def get_screening_record(ingestion_id: str) -> Optional[Dict]:
    """The record of a generation, or None when it was not screened."""
    with SessionLocal() as session:
        return (
            session.query(IngestionRequest.screening_record)
            .filter(IngestionRequest.ingestion_id == ingestion_id)
            .scalar()
        )


def get_structural_summary(ingestion_id: str) -> Optional[Dict]:
    """The generation-aggregate ORIENT facts recorded by
    record_structural_summary, or None if this generation predates #197 (no
    re-ingestion has happened yet) or the row doesn't exist.
    """
    with SessionLocal() as session:
        return (
            session.query(IngestionRequest.structural_summary)
            .filter(
                IngestionRequest.ingestion_id == ingestion_id,
            )
            .scalar()
        )


def get_document_nodes_by_canonical_ids(
    repo_id: str,
    canonical_ids: List[str],
) -> List[DocumentNode]:
    """
    Return DocumentNode rows for a repo's *current completed generation*
    and list of canonical_ids. Used by graph lookup endpoint.
    """
    if not canonical_ids:
        return []

    current_ingestion_id = resolve_current_generation(repo_id)
    if current_ingestion_id is None:
        return []

    with SessionLocal() as session:
        nodes = (
            session.query(DocumentNode)
            .filter(
                DocumentNode.repo_id == repo_id,
                DocumentNode.ingestion_id == current_ingestion_id,
                DocumentNode.canonical_id.in_(canonical_ids),
            )
            .all()
        )

        logger.info(
            f"DB: {len(nodes)} nodes found for "
            f"{len(canonical_ids)} canonical_ids "
            f"in repo {repo_id[:8]} generation {str(current_ingestion_id)[:8]}"
        )

        return nodes


class GraphGenerationConflict(Exception):
    def __init__(self, repo_id: str, expected: str, actual: str):
        self.detail = {
            "code": "generation_conflict",
            "repo_id": repo_id,
            "expected_generation_id": expected,
            "ingestion_id": actual,
            "generation_status": "ready",
        }
        super().__init__("Repository generation changed")


def _read_generation(session, repo_id: str, deadline: float) -> Dict:
    """Resolve owner/status/lineage inside the caller's snapshot (#335)."""
    owner = _document_node_owner(session, repo_id)
    _remaining_export_time(session, deadline)
    result = {"repo_id": repo_id, "ingestion_id": None, "generation_status": "unknown"}
    if owner is not None:
        request = (
            session.query(
                IngestionRequest.status,
                IngestionRequest.commit_sha,
                IngestionRequest.finished_at,
                IngestionRequest.parent_generation_id,
                IngestionRequest.is_incremental,
            )
            .filter(
                IngestionRequest.ingestion_id == owner,
            )
            .one_or_none()
        )
        if request is None:
            logger.error("Graph owner has no ingestion request: %s", repo_id)
            return result
        status = request.status
        if status == "completed":
            result.update(
                ingestion_id=str(owner),
                generation_status="ready",
                commit_sha=request.commit_sha,
                ingested_at=request.finished_at,
                parent_generation_id=(
                    str(request.parent_generation_id)
                    if request.parent_generation_id
                    else None
                ),
                is_incremental=bool(request.is_incremental),
            )
            return result
    else:
        status = (
            session.query(IngestionRequest.status)
            .filter(
                IngestionRequest.repo_id == repo_id,
            )
            .order_by(
                IngestionRequest.created_at.desc(), IngestionRequest.ingestion_id.desc()
            )
            .limit(1)
            .scalar()
        )
    if status in ("accepted", "running"):
        result["generation_status"] = "building"
    elif status == "failed":
        result["generation_status"] = "failed"
    return result


def _remaining_export_time(session, deadline: float) -> None:
    remaining_ms = int((deadline - monotonic()) * 1000)
    if remaining_ms <= 0:
        raise TimeoutError("Graph snapshot deadline exceeded")
    # Trusted integer, transaction-local; never interpolate request data.
    session.execute(text(f"SET LOCAL statement_timeout = {remaining_ms}"))
    session.execute(
        text(f"SET LOCAL idle_in_transaction_session_timeout = {remaining_ms}")
    )


def get_repo_generation_snapshot(repo_id: str) -> Dict:
    """Cheap coherent identity/status/lineage; no graph export."""
    deadline = monotonic() + get_settings().GRAPH_EXPORT_TIMEOUT_SECONDS
    with read_snapshot(SessionLocal) as session:
        _remaining_export_time(session, deadline)
        result = _read_generation(session, repo_id, deadline)
        _remaining_export_time(session, deadline)
        return result


def get_screening_snapshot(repo_id: str) -> Dict:
    """Spec 026 FR-015: the serving generation and its screening record, read
    in one snapshot."""
    deadline = monotonic() + get_settings().GRAPH_EXPORT_TIMEOUT_SECONDS
    with read_snapshot(SessionLocal) as session:
        _remaining_export_time(session, deadline)
        generation = _read_generation(session, repo_id, deadline)
        record = None
        if generation["generation_status"] == "ready":
            record = (
                session.query(IngestionRequest.screening_record)
                .filter(IngestionRequest.ingestion_id == generation["ingestion_id"])
                .scalar()
            )
        return {
            "repo_id": repo_id,
            "ingestion_id": generation["ingestion_id"],
            "generation_status": generation["generation_status"],
            "record": record,
        }


def get_graph_size_for_repo(
    repo_id: str,
    expected_generation_id: Optional[str] = None,
) -> Dict:
    """Spec 028 (#578), D2: what a graph export would materialise, without
    exporting it, read in one snapshot together with the generation identity.

    Used by the orchestrator on a cache miss only, so an oversized graph is
    refused before it is loaded. Raises GraphGenerationConflict when the caller
    names a generation that is not the repository's current ready one, so the
    size reported is always the size of the generation the caller asked about.
    Counts nodes of the owning generation and the repository's relationships
    exactly as the export selects them; `relationship_metadata_bytes` and
    `node_identity_bytes` account for volume that counts alone hide.
    """
    deadline = monotonic() + get_settings().GRAPH_EXPORT_TIMEOUT_SECONDS
    with read_snapshot(SessionLocal) as session:
        _remaining_export_time(session, deadline)
        generation = _read_generation(session, repo_id, deadline)
        result = {
            "repo_id": repo_id,
            "ingestion_id": generation["ingestion_id"],
            "generation_status": generation["generation_status"],
            "node_count": 0,
            "relationship_count": 0,
            "node_identity_bytes": 0,
            "relationship_metadata_bytes": 0,
        }
        if generation["generation_status"] != "ready":
            return result
        owner = generation["ingestion_id"]
        if expected_generation_id is not None and expected_generation_id != owner:
            raise GraphGenerationConflict(repo_id, expected_generation_id, owner)
        _remaining_export_time(session, deadline)
        nodes = session.execute(
            select(
                func.count(),
                func.coalesce(
                    func.sum(
                        func.octet_length(DocumentNode.canonical_id)
                        + func.octet_length(
                            func.coalesce(DocumentNode.relative_path, "")
                        )
                        + func.octet_length(func.coalesce(DocumentNode.title, ""))
                    ),
                    0,
                ),
            ).where(DocumentNode.repo_id == repo_id, DocumentNode.ingestion_id == owner)
        ).one()
        _remaining_export_time(session, deadline)
        rels = session.execute(
            select(
                func.count(),
                func.coalesce(
                    func.sum(
                        func.octet_length(
                            cast(DocumentRelationship.relationship_metadata, Text)
                        )
                    ),
                    0,
                ),
            ).where(DocumentRelationship.repo_id == repo_id)
        ).one()
        result.update(
            node_count=int(nodes[0]),
            node_identity_bytes=int(nodes[1]),
            relationship_count=int(rels[0]),
            relationship_metadata_bytes=int(rels[1]),
        )
        _remaining_export_time(session, deadline)
        return result


def get_full_graph_for_repo(
    repo_id: str,
    expected_generation_id: Optional[str] = None,
) -> Dict:
    """CI-01: identify and materialize a graph in one read-only snapshot."""
    deadline = monotonic() + get_settings().GRAPH_EXPORT_TIMEOUT_SECONDS
    with read_snapshot(SessionLocal) as session:
        _remaining_export_time(session, deadline)
        generation = _read_generation(session, repo_id, deadline)
        result = {
            "repo_id": repo_id,
            "ingestion_id": generation["ingestion_id"],
            "generation_status": generation["generation_status"],
            "nodes": {},
            "relationships": {},
        }
        if generation["generation_status"] != "ready":
            return result
        owner = generation["ingestion_id"]
        if expected_generation_id is not None and expected_generation_id != owner:
            raise GraphGenerationConflict(repo_id, expected_generation_id, owner)
        _remaining_export_time(session, deadline)
        # Select only wire fields; no detached ORM objects or source-text loads.
        nodes = session.execute(
            select(
                DocumentNode.document_id,
                DocumentNode.canonical_id,
                DocumentNode.relative_path,
                DocumentNode.title,
                DocumentNode.doc_type,
                DocumentNode.provenance,
                DocumentNode.start_line,
                DocumentNode.end_line,
            ).where(DocumentNode.repo_id == repo_id, DocumentNode.ingestion_id == owner)
        ).all()
        if not nodes:
            raise RuntimeError("Ready graph owner has no nodes in its snapshot")
        doc_to_cid = {}
        for node in nodes:
            if monotonic() >= deadline:
                raise TimeoutError("Graph snapshot materialization deadline exceeded")
            doc_to_cid[node.document_id] = node.canonical_id
            result["nodes"][node.canonical_id] = {
                "document_id": str(node.document_id),
                "canonical_id": node.canonical_id,
                "relative_path": node.relative_path or "",
                "title": node.title or "",
                "doc_type": node.doc_type or "",
                "provenance": deepcopy(node.provenance),
                # Spec 028 (#578): the verified inclusive range stored at
                # ingestion (issue #412), NULL when unverified or written
                # before #412. Additive; consumers that ignore it are unchanged.
                "start_line": node.start_line,
                "end_line": node.end_line,
            }
        _remaining_export_time(session, deadline)
        relationships = session.execute(
            select(
                DocumentRelationship.from_document_id,
                DocumentRelationship.to_document_id,
                DocumentRelationship.relation_type,
                DocumentRelationship.relationship_metadata,
            ).where(
                DocumentRelationship.repo_id == repo_id,
            )
        ).all()
        for rel in relationships:
            if monotonic() >= deadline:
                raise TimeoutError("Graph snapshot materialization deadline exceeded")
            from_cid = doc_to_cid.get(rel.from_document_id)
            to_cid = doc_to_cid.get(rel.to_document_id)
            if from_cid is None or to_cid is None:
                raise RuntimeError(
                    "Graph relationship endpoint is outside its snapshot"
                )
            result["relationships"].setdefault(from_cid, []).append(
                {
                    "to_canonical_id": to_cid,
                    "relation_type": rel.relation_type,
                    "relationship_metadata": deepcopy(rel.relationship_metadata or {}),
                }
            )
        _remaining_export_time(session, deadline)
        return result
