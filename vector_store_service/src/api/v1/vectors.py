# vector_store_service/src/api/v1/vectors.py
import asyncio
from functools import partial
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import List, Dict, Any, Optional
import logging

from src.core.vectorstore import search_stats
from src.core.vectorstore.pgvector_store import PgVectorStore
from src.core.config import get_vector_store
from shared.models.vector import VectorRecord, VectorMetadata

router = APIRouter(prefix="/v1/vectors", tags=["vectors"])
RANGES_SKIPPED_REPORT_LIMIT = 200
logger = logging.getLogger(__name__)

class VectorMetadataAPI(BaseModel):
    ingestion_id: str
    chunk_id: str
    chunk_index: int
    chunk_strategy: str
    chunk_text: str
    source_metadata: Optional[Dict[str, Any]] = {}
    provider: str = "mock"
    document_id: Optional[str] = None

class VectorRecordAPI(BaseModel):
    vector: List[float]
    metadata: VectorMetadataAPI

class VectorBatchRequest(BaseModel):
    records: List[VectorRecordAPI]

class VectorSearchRequest(BaseModel):
    query_vector: List[float]
    k: int = 5
    metadata_filter: Optional[Dict[str, Any]] = None

class SourceRangePatch(BaseModel):
    """Issue #416 WP3: location metadata for one stored passage of a reused
    artifact. Location only: this model has no field that could carry text, a
    vector or an ordinal, and unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")

    chunk_index: int = Field(ge=0)
    # Digest of the stored passage the range was computed for; the vector store
    # patches a row only when its stored passage hashes to exactly this.
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    start_line: Optional[int] = Field(default=None, ge=1)
    end_line: Optional[int] = Field(default=None, ge=1)
    range_reason: Optional[str] = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _range_xor_reason(self):
        has_range = self.start_line is not None or self.end_line is not None
        if has_range:
            if self.start_line is None or self.end_line is None:
                raise ValueError("start_line and end_line go together")
            if self.start_line > self.end_line:
                raise ValueError("start_line must not exceed end_line")
            if self.range_reason is not None:
                raise ValueError("a passage with a range has no range_reason")
        elif not self.range_reason:
            raise ValueError("a passage with no range needs a range_reason")
        return self


class VectorRetagRequest(BaseModel):
    document_ids: List[str]
    new_ingestion_id: str
    # CI-06 review R2 (#337): only rows of this generation (the reused prior
    # generation) are retagged. Required: an unfenced retag could relabel a
    # stale generation's rows that failed cleanup into the new generation.
    expected_ingestion_id: str
    # Issue #199 (Stage B2 incremental-reuse fix): document_id -> the
    # ADR-053 provenance envelope to patch into that document's rows'
    # source_metadata.provenance, in the same update. Every other
    # source_metadata key is preserved. Omitted/absent for a given
    # document_id -> retag only, no provenance change.
    provenance_by_document_id: Optional[Dict[str, Dict[str, Any]]] = None
    # Issue #416 WP3 (spec 015): document_id -> location metadata for that
    # document's reused passages. Digest-guarded, fenced to the new generation,
    # applied in the same transaction as the retag. Only source-location keys
    # can change. Omitted -> today's behavior.
    source_ranges_by_document_id: Optional[Dict[str, List[SourceRangePatch]]] = None


class VectorSearchByDocRequest(BaseModel):
    document_id: str
    k: int = Field(default=3, ge=1, le=100)
    query_vector: Optional[List[float]] = None
    ingestion_id: Optional[str] = None
    repo_id: Optional[str] = None

@router.post("/batch")
async def add_vectors(
    batch: VectorBatchRequest, store: PgVectorStore = Depends(get_vector_store)
):
    """Add a batch of vectors to the store."""
    try:
        domain_records = []
        for api_record in batch.records:
            metadata = VectorMetadata(
                ingestion_id=api_record.metadata.ingestion_id,
                chunk_id=api_record.metadata.chunk_id,
                chunk_index=api_record.metadata.chunk_index,
                chunk_strategy=api_record.metadata.chunk_strategy,
                chunk_text=api_record.metadata.chunk_text,
                source_metadata=api_record.metadata.source_metadata,
                provider=api_record.metadata.provider,
                document_id=api_record.metadata.document_id,
            )
            domain_records.append(
                VectorRecord(vector=api_record.vector, metadata=metadata)
            )

        # #170 (WP-R7): store.add opens a synchronous psycopg connection;
        # off the event loop so it can't stall unrelated concurrent requests.
        await asyncio.to_thread(store.add, domain_records)
        logger.info(f"Added {len(domain_records)} vectors to store")
        return {"status": "ok", "count": len(domain_records)}
    except Exception as e:
        logger.error(f"Error adding vectors: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/search")
async def similarity_search(
    request: VectorSearchRequest, store: PgVectorStore = Depends(get_vector_store)
):
    """Search for similar vectors - MS6 RAG compatible."""
    try:
        logger.debug("similarity_search: searching vector store")
        # #170 (WP-R7): off the event loop (see add_vectors above).
        results = await asyncio.to_thread(
            store.similarity_search,
            request.query_vector,
            request.k,
            metadata_filter=request.metadata_filter,
        )

        return {
            "results": [
                {
                    "chunk_id": r.metadata.chunk_id,
                    "text": r.metadata.chunk_text,
                    "document_id": r.metadata.document_id,
                    "score": r.metadata.score,          # real cosine similarity score
                    "metadata": {
                        "ingestion_id": r.metadata.ingestion_id,
                        "chunk_index": r.metadata.chunk_index,
                        "chunk_strategy": r.metadata.chunk_strategy,
                        "source_metadata": r.metadata.source_metadata,
                        "provider": r.metadata.provider,
                    },
                }
                for r in results
            ],
            # #176: tells "nothing more matches" apart from "could not check".
            "search_status": getattr(results, "search_status", None),
        }
    except Exception as e:
        logger.error(f"Error searching vectors: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search-stats")
async def search_statistics():
    """#176: fallback frequency, outcomes, rows and latency since start."""
    return search_stats.STATS.snapshot()


@router.delete("/by-ingestion/{ingestion_id}")
async def delete_by_ingestion(
    ingestion_id: str, store: PgVectorStore = Depends(get_vector_store)
):
    """Delete all vectors for a given ingestion_id."""
    try:
        # #170 (WP-R7): off the event loop (see add_vectors above).
        await asyncio.to_thread(store.delete_by_ingestion_id, ingestion_id)
        logger.info(f"Deleted vectors for ingestion_id: {ingestion_id}")
        return {"status": "deleted", "ingestion_id": ingestion_id}
    except Exception as e:
        logger.error(f"Error deleting vectors: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/retag")
async def retag_vectors(
    request: VectorRetagRequest, store: PgVectorStore = Depends(get_vector_store)
):
    """Re-tag reused artifacts' vectors to a new ingestion_id (issue #196)."""
    try:
        extra = {}
        if request.source_ranges_by_document_id is not None:
            extra["source_ranges_by_document_id"] = {
                doc: [p.model_dump() for p in patches]
                for doc, patches in request.source_ranges_by_document_id.items()
            }
        # #170 (WP-R7): off the event loop (see add_vectors above).
        result = await asyncio.to_thread(
            partial(
                store.retag_ingestion_id,
                request.document_ids,
                request.new_ingestion_id,
                request.provenance_by_document_id,
                expected_ingestion_id=request.expected_ingestion_id,
                **extra,
            )
        )
        logger.info(
            f"Retagged {result.rows} vector row(s) of "
            f"{request.expected_ingestion_id} to ingestion_id "
            f"{request.new_ingestion_id}"
        )
        skipped = list(result.ranges_skipped)
        return {
            "status": "ok",
            "count": result.rows,
            "document_ids": result.document_ids,
            "ranges_patched": result.ranges_patched,
            # Bounded in size; the total is always exact.
            "ranges_skipped": skipped[:RANGES_SKIPPED_REPORT_LIMIT],
            "ranges_skipped_total": len(skipped),
        }
    except ValueError as e:
        # A malformed patch or fence is the caller's error, and nothing was
        # written (validation runs before any SQL).
        logger.error(f"Rejected retag request: {e}")
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Error retagging vectors: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/search-by-doc")
async def search_by_document(
    request: VectorSearchByDocRequest,
    store: PgVectorStore = Depends(get_vector_store)
):
    """Return chunks for a specific document_id — used for graph expansion."""
    try:
        # #170 (WP-R7): off the event loop (see add_vectors above).
        results = await asyncio.to_thread(
            store.get_chunks_by_document_id, request.document_id, request.k,
            query_vector=request.query_vector,
            ingestion_id=request.ingestion_id, repo_id=request.repo_id,
        )
        return {
            "results": [
                {
                    "chunk_id": r.metadata.chunk_id,
                    "text": r.metadata.chunk_text,
                    "document_id": r.metadata.document_id,
                    "score": r.metadata.score,
                    "metadata": {
                        "ingestion_id": r.metadata.ingestion_id,
                        "chunk_index": r.metadata.chunk_index,
                        "chunk_strategy": r.metadata.chunk_strategy,
                        "source_metadata": r.metadata.source_metadata,
                        "provider": r.metadata.provider,
                    },
                }
                for r in results
            ]
        }
    except Exception as e:
        logger.error(f"Error fetching chunks by document_id: {e}")
        raise HTTPException(status_code=500, detail=str(e))
