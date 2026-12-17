# rag_orchestrator/src/core/config.py
from __future__ import annotations

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # -------------------------------------------------
    # Embedding configuration
    # -------------------------------------------------
    EMBEDDING_PROVIDER: str = "ollama"
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"
    # OLLAMA_EMBED_MODEL: str = "nomic-embed-text:v1.5"
    OLLAMA_EMBED_MODEL: str = "mxbai-embed-large:latest"

    OLLAMA_BATCH_SIZE: int = 50

    # -------------------------------------------------
    # Retrieval expansion limits (issue #30 Part 3)
    # -------------------------------------------------
    # Cap on graph-expanded documents fetched per query; ranked expanded
    # docs beyond this are reported as considered-but-unused.
    MAX_EXPANDED_DOCS: int = 20
    # Chunks fetched per expanded doc — expansion is context, not the
    # primary hit, so this stays well below the seed top_k.
    EXPANDED_DOC_CHUNKS: int = 3
    # Overall chunk cap handed to the agent adapter (was 9999).
    MAX_TOTAL_CHUNKS: int = 50
    # Context allowance excludes conservative prompt/query and output reserves.
    COMPACT_EVIDENCE_BYTES: int = Field(default=2048, gt=0, le=4096)
    MAX_EVIDENCE_BYTES: int = Field(default=32768, gt=0)
    CONTEXT_WINDOW_TOKENS: int = 8192
    PROMPT_RESERVE_TOKENS: int = 1024
    OUTPUT_RESERVE_TOKENS: int = 2048
    # Concurrency of search-by-doc fetches for expanded docs.
    MAX_CONCURRENT_DOC_FETCHES: int = 8

    # -------------------------------------------------
    # Doc-type-aware seed tie-break (issue #142, fix for #141)
    # -------------------------------------------------
    # Off by default (Stage A, mirrors WP-L5's rollout-flag precedent):
    # this changes retrieval ranking, which this repo's Constitution
    # gates on measured evaluation evidence before becoming the default
    # (see DOCS/audit/09-Retrieval-Technique-Decision-Gates.md and the
    # DOCS/test_results/ entry for issue #141). When False, hybrid_retrieve
    # behaves exactly as before this feature existed -- k=top_k, no
    # reordering.
    DOC_TYPE_TIE_BREAK_ENABLED: bool = False
    # When enabled, the seed vector search over-fetches to this many
    # candidates (instead of just top_k) before doc-type-aware selection
    # narrows back down to top_k. This is load-bearing, not cosmetic:
    # confirmed live against issue #141's exact reproduction query that
    # the real base.py answer chunk is excluded from the DB's own
    # similarity-ordered LIMIT at k=20, and only enters the result set at
    # k=100 -- a client-side reorder of an already-narrow top-20 cannot
    # recover a candidate that was never fetched. 100 is an empirically
    # validated floor for that one case, not a tuned optimum; revisit
    # with the evaluation evidence in DOCS/test_results/.
    DOC_TYPE_TIE_BREAK_SEED_POOL_SIZE: int = 100
    # Cosine-similarity score band (vector_store_service returns
    # 1 - cosine_distance, range 0-1, higher = more similar) within which
    # two candidates are treated as a near-tie for tie-break purposes.
    # Conservative starting value -- needs empirical tuning against real
    # score distributions, not derived from a live measurement the way
    # SEED_POOL_SIZE above was.
    DOC_TYPE_TIE_BREAK_EPSILON: float = 0.03
    # document_nodes.doc_type values considered "implementation" for
    # tie-break purposes -- preferred over everything else (markdown_
    # section, markdown_module, etc.) within an epsilon-band near-tie.
    # Keep in sync with the doc_type strings each extractor actually
    # writes (ingestion_service/src/core/extractors/*).
    IMPLEMENTATION_DOC_TYPES: frozenset[str] = frozenset(
        {
            "python source",
            "rust source",
            "java source",
            "typescript source",
            "javascript source",
        }
    )

    # -------------------------------------------------
    # Optional cross-encoder reranker (WP-S8 stub, DOCS/audit/
    # 04-Scalability-Plan.md; gate discussion: DOCS/audit/
    # 08-RAG-Quality-Evaluation-Methodology.md #4)
    # -------------------------------------------------
    # Off by default -- this is a ranking/generation-input change, which
    # this repo's Constitution gates on measured evaluation evidence
    # before becoming the default (same precedent as
    # DOC_TYPE_TIE_BREAK_ENABLED). Overridable per-request via
    # RAGQuery.rerank / SimpleRAGQuery.rerank for A/B comparison without
    # a redeploy.
    RERANK_ENABLED: bool = False
    # sentence-transformers CrossEncoder model ID. ms-marco-MiniLM-L-6-v2
    # is small (~80MB), CPU-fast, and a standard general-purpose
    # baseline -- not the "local bge-reranker" the scalability plan
    # names, which is larger; swap via env var once/if a real evaluation
    # says model choice matters here.
    RERANK_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # Chunks kept after reranking (WP-S8: "top-50 -> top-10"). The
    # candidate pool reranked is whatever `agent_chunks` already is at
    # that point in the pipeline (already bounded by MAX_TOTAL_CHUNKS
    # above) -- this setting only controls the post-rerank cut, not a
    # separate wider fetch.
    RERANK_TOP_K: int = 10

    # Issue #240 measured experiment. Off by default until the frozen
    # repository-overview quality set establishes a benefit without regressions.
    REPOSITORY_OVERVIEW_CANONICAL_SELECTION_ENABLED: bool = False
    REPOSITORY_OVERVIEW_CLAIM_SELECTION_ENABLED: bool = False
    # Issue #240: one read-only, claim-family experiment at a time.
    # Values: service_table, package_markers, architecture_edges.
    REPOSITORY_OVERVIEW_TYPED_FACT_EXPERIMENT: str = ""
    REPOSITORY_OVERVIEW_STRUCTURED_ANSWERS_ENABLED: bool = False

    # -------------------------------------------------
    # Service URLs (Docker service names)
    # -------------------------------------------------
    VECTOR_STORE_URL: str = "http://vector_store_service:8002"
    LLM_SERVICE_URL: str = "http://llm_service:8000"
    INGESTION_SERVICE_URL: str = "http://ingestion_service:8000"

    # -------------------------------------------------
    # Graph cache (issue #168, WP-R5)
    # -------------------------------------------------
    # Max distinct repo_ids kept in the in-memory graph cache at once
    # (LRU-evicted beyond this). Bounds total memory under repeated
    # querying across many repositories -- unrelated to how many
    # generations of one repo can be cached (always at most one: a
    # generation change replaces that repo_id's entry outright).
    GRAPH_CACHE_MAX_REPOS: int = 32

    # -------------------------------------------------
    # TRACE / IMPACT bounds (issue #198)
    # -------------------------------------------------
    # Explicit caps so a request either completes within them or reports
    # truncation, never hangs or silently returns a partial answer
    # indistinguishable from "complete." A request's own max_depth query
    # param is validated against the corresponding _MAX_DEPTH cap at the
    # route level (over-cap is a 400, not a silently-clamped value).
    TRACE_MAX_DEPTH: int = 6
    TRACE_MAX_NODES: int = 300
    IMPACT_MAX_DEPTH: int = 4
    IMPACT_MAX_CANDIDATES: int = 300

    # -------------------------------------------------
    # Product Investigate mode (issue #439, ADR-057)
    # -------------------------------------------------
    # Off unless an operator chooses a backend. "fixture" serves clearly
    # labeled synthetic runs for integration testing; "http" is the adapter to
    # the separate investigation service (needs its URL, token and model alias).
    # No address, token or secret has a default here, and none is ever sent to
    # the browser.
    INVESTIGATE_BACKEND: str = "disabled"
    # HMAC key that binds a run ID to its repository and generation.
    INVESTIGATE_RUN_SECRET: str = ""
    INVESTIGATE_DEADLINE_SECONDS: int = Field(default=120, gt=0, le=900)
    INVESTIGATION_SERVICE_URL: str = ""
    INVESTIGATION_SERVICE_TOKEN: str = ""
    # The name of the approved gateway connection every run uses (spec 023). It
    # is not a model alias of the service's own. The operator chooses it; there is
    # deliberately no default (model profile is an owner decision).
    INVESTIGATION_MODEL_ALIAS: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


@lru_cache
def get_settings() -> Settings:
    """Returns cached application settings."""
    return Settings()


def reset_settings_cache():
    """Clear cached settings for testing or reload."""
    get_settings.cache_clear()
