# ingestion_service/src/api/v1/graph.py

from fastapi import APIRouter, HTTPException, Query
from typing import List, Dict, Optional
from typing import Literal
from uuid import UUID
from sqlalchemy.exc import OperationalError
from pydantic import BaseModel
import logging

from src.core import db_utils

router = APIRouter(prefix="/graph", tags=["graph"])
logger = logging.getLogger(__name__)


# -------------------------------
# Response Models
# -------------------------------

class GraphNode(BaseModel):
    document_id: str
    canonical_id: str
    relative_path: str
    title: str
    doc_type: str
    # Issue #199 (ADR-053, Stage C prerequisite): transport only, same
    # spirit as Stage B2's vector-path transport -- TRACE/IMPACT/ORIENT
    # consume the in-memory graph this API backs, which had no provenance
    # reachability at all before this field. None for a pre-B1 row.
    provenance: Optional[dict] = None
    # Spec 028 (#578): verified inclusive source range stored at ingestion
    # (issue #412); None when unverified or written before #412.
    start_line: Optional[int] = None
    end_line: Optional[int] = None


class CanonicalLookupResponse(BaseModel):
    nodes: List[GraphNode]
    total: int


class FullGraphResponse(BaseModel):
    repo_id: str
    ingestion_id: Optional[str]
    nodes: List[GraphNode]
    relationships: Dict
    total_nodes: int
    # #166: "ready" (current completed generation returned), "building"
    # (repo has an active ingestion, no completed generation to serve yet),
    # or "unknown" (repo_id has no ingestion_requests row at all). Callers
    # must not treat an empty "building" response as "repo has no nodes".
    generation_status: Literal["ready", "building", "failed", "unknown"]


class GraphSizeResponse(BaseModel):
    """Spec 028 (#578), D2: the size of a generation's graph export, read in one
    snapshot with its identity. Counts are of what the export would contain."""

    repo_id: str
    ingestion_id: Optional[str]
    generation_status: Literal["ready", "building", "failed", "unknown"]
    node_count: int
    relationship_count: int
    node_identity_bytes: int
    relationship_metadata_bytes: int


# New models for document relationships endpoint
class RelationshipItem(BaseModel):
    target_document_id: str
    relation_type: str


class DocumentRelationshipsResponse(BaseModel):
    document_id: str
    relationships: List[RelationshipItem]
    total: int



# -------------------------------
# Shared lookup logic (GET + POST below)
# -------------------------------

def _lookup_nodes_by_canonical_ids(
    repo_id: str, cids: List[str], log_label: str
) -> CanonicalLookupResponse:
    if not cids:
        return CanonicalLookupResponse(nodes=[], total=0)

    logger.debug(f"Graph lookup ({log_label}): repo={repo_id[:8]}, cids={len(cids)}")

    nodes = db_utils.get_document_nodes_by_canonical_ids(repo_id, cids)

    result = [
        GraphNode(
            document_id=str(node.document_id),
            canonical_id=node.canonical_id,
            relative_path=node.relative_path or "",
            title=node.title or "",
            doc_type=node.doc_type or "",
            provenance=node.provenance,
        )
        for node in nodes
    ]

    logger.info(
        f"Graph lookup ({log_label}): {len(cids)} canonical_ids → {len(result)} nodes"
    )

    return CanonicalLookupResponse(nodes=result, total=len(result))


class CanonicalLookupRequest(BaseModel):
    canonical_ids: List[str]


# -------------------------------
# GET /graph/repos/{repo_id}/nodes
# -------------------------------

@router.get("/repos/{repo_id}/nodes", response_model=CanonicalLookupResponse)
async def get_nodes_by_canonical_ids(
    repo_id: str,
    canonical_ids: str = Query(..., description="Comma-separated canonical_ids"),
):
    """
    Convert canonical_ids → document_ids for graph traversal.

    Example:
        /v1/graph/repos/<repo_id>/nodes?canonical_ids=file.py,file.py#function

    Issue #107: a large combined seed+expansion canonical_id set (a few
    hundred IDs is common on a dense repo/query) can overflow the
    server's URL/header length limit here, returning a 400 that looks
    to callers like "nothing matched" rather than a request-size error.
    Prefer POST /repos/{repo_id}/nodes/lookup for any caller whose
    canonical_id count isn't small and fixed (this GET form stays for
    small/ad hoc lookups, e.g. from a browser or curl).
    """
    if not canonical_ids.strip():
        raise HTTPException(400, "canonical_ids required")

    cids = [cid.strip() for cid in canonical_ids.split(",") if cid.strip()]
    return _lookup_nodes_by_canonical_ids(repo_id, cids, log_label="GET")


# -------------------------------
# POST /graph/repos/{repo_id}/nodes/lookup
# -------------------------------

@router.post("/repos/{repo_id}/nodes/lookup", response_model=CanonicalLookupResponse)
async def post_nodes_by_canonical_ids(repo_id: str, payload: CanonicalLookupRequest):
    """
    POST variant of GET /repos/{repo_id}/nodes (issue #107): canonical_ids
    travel in the JSON request body instead of the query string, so a
    large canonical_id batch can't hit the URL/header length limit that
    silently turns into an empty, indistinguishable-from-"nothing
    matched" result for the caller. This is the endpoint
    rag_orchestrator's canonical_to_document_map_http uses.
    """
    cids = [cid.strip() for cid in payload.canonical_ids if cid and cid.strip()]
    return _lookup_nodes_by_canonical_ids(repo_id, cids, log_label="POST")


# -------------------------------
# GET /graph/repos/{repo_id}
# -------------------------------

@router.get("/repos/{repo_id}/size", response_model=GraphSizeResponse)
def get_graph_size(
    repo_id: str,
    expected_generation_id: Optional[UUID] = None,
):
    """Size of the graph export for the repository's ready generation, without
    exporting it (spec 028, D2). 409 when `expected_generation_id` is not the
    current ready generation, so the size always describes the generation the
    caller named. Plain `def`: synchronous database work runs in the thread pool."""
    try:
        size = db_utils.get_graph_size_for_repo(
            repo_id,
            str(expected_generation_id) if expected_generation_id else None,
        )
    except db_utils.GraphGenerationConflict as exc:
        raise HTTPException(409, exc.detail) from exc
    except (TimeoutError, OperationalError) as exc:
        logger.warning("Graph size unavailable for %s", repo_id, exc_info=True)
        raise HTTPException(503, "Graph size temporarily unavailable") from exc
    return GraphSizeResponse(**size)


@router.get("/repos/{repo_id}", response_model=FullGraphResponse)
def get_full_graph(
    repo_id: str,
    expected_generation_id: Optional[UUID] = None,
):
    """
    Export the entire graph (nodes and relationships) for the given repository.

    Deliberately a plain `def` (issue #271): the export is a synchronous,
    multi-second DB read, so FastAPI must run it in its thread pool. As an
    `async def` it ran on the event loop and stalled every other request to
    this single-process service (including /version) for the whole export.

    Returns:
        nodes: list of GraphNode
        relationships: dict of {from_canonical_id: [{to_canonical_id, relation_type}]}
        total_nodes: int

    Example:
        /v1/graph/repos/<repo_id>
    """
    logger.debug(f"Graph export: repo={repo_id[:8]}")

    try:
        graph_data = db_utils.get_full_graph_for_repo(
            repo_id,
            str(expected_generation_id) if expected_generation_id else None,
        )
    except db_utils.GraphGenerationConflict as exc:
        raise HTTPException(409, exc.detail) from exc
    except (TimeoutError, OperationalError) as exc:
        logger.warning("Graph snapshot unavailable for %s", repo_id, exc_info=True)
        raise HTTPException(503, "Graph snapshot temporarily unavailable") from exc

    # Values were fully materialized inside the database snapshot.
    nodes = [GraphNode(**node) for canonical_id, node in graph_data["nodes"].items()]

    logger.info(
        f"Graph export: repo={repo_id[:8]} — "
        f"{len(nodes)} nodes, "
        f"{len(graph_data['relationships'])} relationship groups, "
        f"generation_status={graph_data.get('generation_status', 'ready')}"
    )

    return FullGraphResponse(
        repo_id=graph_data["repo_id"],
        ingestion_id=graph_data["ingestion_id"],
        nodes=nodes,
        relationships=graph_data["relationships"],
        total_nodes=len(nodes),
        generation_status=graph_data["generation_status"],
    )


# GET /graph/docs/{document_id}/relationships
@router.get("/docs/{document_id}/relationships",
            response_model=DocumentRelationshipsResponse)
async def get_document_relationships(
    document_id: str,
):
    """
    Return outgoing relationships for a single document.
    Used by rag_orchestrator simple_service to expand retrieval plan
    via traversal_planner.expand_retrieval_plan().

    Example:
        /v1/graph/docs/486dcf66-c9ba-4f99-9dd6-296e81039c48/relationships
    """
    logger.debug(f"Relationships lookup: document_id={document_id[:8]}")

    from src.core.database_session import get_sessionmaker
    from src.core.crud.document_relationships import list_outgoing_relationships

    SessionLocal = get_sessionmaker()

    with SessionLocal() as session:
        rels = list_outgoing_relationships(session, document_id=document_id)

    result = [
        RelationshipItem(
            target_document_id=str(rel.to_document_id),
            relation_type=rel.relation_type,
        )
        for rel in rels
    ]

    logger.info(
        f"Relationships lookup: document_id={document_id[:8]} "
        f"→ {len(result)} outgoing relationships"
    )

    return DocumentRelationshipsResponse(
        document_id=document_id,
        relationships=result,
        total=len(result),
    )
