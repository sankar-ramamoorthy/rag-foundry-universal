# rag_orchestrator/src/api/v1/models.py (UPDATED)
from typing import List, Literal, Optional, Dict, Any

from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    model_validator,
)

from src.core.citations import Citation
from src.core.envelope import EvidenceEnvelope


class GenerationSettings(BaseModel):
    """Issue #489 (spec 021): allowlisted per-request generation settings.

    The product edge checks shape and range only. Which settings an endpoint
    supports, and the administrative ceilings, are enforced by llm_service,
    which owns the registry; its 422 is relayed with the field named."""

    model_config = ConfigDict(extra="forbid")

    temperature: Optional[float] = Field(default=None, ge=0, le=2)
    top_p: Optional[float] = Field(default=None, gt=0, le=1)
    max_tokens: Optional[int] = Field(default=None, ge=1)
    seed: Optional[int] = None
    stop: Optional[
        Annotated[
            List[Annotated[str, StringConstraints(min_length=1, max_length=64)]],
            Field(max_length=4),
        ]
    ] = None
    timeout_seconds: Optional[float] = Field(default=None, gt=0)
    num_ctx: Optional[int] = Field(default=None, ge=1)
    reasoning: Optional[
        Literal["default", "off", "on", "low", "medium", "high"]
    ] = None
    allow_fallback: bool = True


class RAGQuery(BaseModel):
    execution_mode: Literal["auto", "rag"] = "auto"
    context_mode: Literal["auto", "compact", "custom"] = "auto"
    max_evidence_bytes: int | None = Field(None, gt=0, strict=True)

    @model_validator(mode="after")
    def validate_budget(self):
        if (self.context_mode == "custom") != (self.max_evidence_bytes is not None):
            raise ValueError("custom mode requires max_evidence_bytes exclusively")
        return self

    query: str
    repo_id: Optional[str] = None  # NEW: Repo selection
    top_k: int = 5
    provider: Optional[str] = None
    model: Optional[str] = None
    # WP-L6a (#85): optional language scope (python/typescript/javascript).
    # Omitted = today's unfiltered, all-languages behavior, unchanged.
    language: Optional[str] = None
    # WP-S8: optional cross-encoder reranker. None = use the deployment's
    # RERANK_ENABLED default; explicit True/False overrides per-request,
    # so the same deployment can serve an A/B comparison without a
    # redeploy.
    rerank: Optional[bool] = None
    # Issue #199 (ADR-053, Stage B3): optional shadow provenance
    # diagnostics. None (default) -> no diagnostics computed, response
    # shape and retrieval behavior are byte-identical to before this
    # field existed. When set, retrieval_plan.provenance_diagnostics
    # carries one informational finding per final-context-manifest
    # entry -- it never changes which chunks are selected or what the
    # LLM sees (see provenance_diagnostics.py).
    claim_type: Optional[
        Literal[
            "implemented_behavior",
            "design_rationale",
            "test_contract",
            "repository_overview",
        ]
    ] = None
    # Issue #240: independent request-local overrides. None preserves the
    # deployment default; explicit False can disable an enabled default.
    repository_overview_claim_selection_enabled: Optional[StrictBool] = None
    repository_overview_structured_answers_enabled: Optional[StrictBool] = None
    repository_overview_canonical_selection_enabled: Optional[StrictBool] = None
    # Issue #240: opt-in canonical targets for live evidence-survival
    # diagnostics. Omitted -> retrieval behavior and response shape unchanged.
    trace_canonical_ids: Optional[List[str]] = None
    # Issue #489: optional per-request generation settings.
    settings: Optional[GenerationSettings] = None
    # Issue #492: record the provider-bound request for this request only.
    capture: Optional[bool] = None


class RAGResponse(BaseModel):  # Updated name
    answer: str
    sources: List[str]
    repo_id: str  # NEW
    retrieval_plan: Dict[str, Any]  # NEW: Graph expansion details
    # WP-M5: which model actually answered (incl. WP-M2 fallbacks)
    model_used: Optional[str] = None
    model_alias: Optional[str] = None
    fallback_from: Optional[str] = None
    # WP-T1b: one ID connecting every retrieval-pipeline stage-event log
    # line for this request.
    trace_id: Optional[str] = None
    # WP-S8: whether the reranker actually ran for this response.
    reranked: bool = False
    # Issue #406: additive evidence envelope (generation, commit, coverage).
    envelope: Optional[EvidenceEnvelope] = None
    # Issue #407: one citation per passage in the final context.
    citations: List[Citation] = Field(default_factory=list)
    # Issue #489: what actually ran (model, kind, applied settings, fallback).
    effective: Optional[Dict[str, Any]] = None


class SearchQuery(BaseModel):
    question: str
    top_k: int = 5


class SimpleRAGQuery(BaseModel):
    query: str
    repo_id: Optional[str] = None  # NEW: Repo selection
    top_k: int = 5
    provider: Optional[str] = None
    model: Optional[str] = None
    # WP-S8: see RAGQuery.rerank -- same override semantics.
    rerank: Optional[bool] = None


class SimpleRAGResponse(BaseModel):  # Updated name
    final_context_manifest: List[Dict[str, Any]] = []
    answer: str
    sources: List[str]
    # WP-M5: which model actually answered (incl. WP-M2 fallbacks)
    model_used: Optional[str] = None
    model_alias: Optional[str] = None
    fallback_from: Optional[str] = None
    # WP-S8: whether the reranker actually ran for this response.
    reranked: bool = False
    # #176: search_incomplete=True means the exact check of the seed search
    # did not finish, so an empty or short result does not show that nothing
    # else matches. False is not a claim that retrieval was complete.
    search_status: Optional[str] = None
    search_incomplete: bool = False


# --- TRACE / IMPACT (issue #198) ---


class ResolvedStartModel(BaseModel):
    canonical_id: str
    file_path: str


class HopModel(BaseModel):
    canonical_id: str
    file_path: str
    hop_index: int
    relation_type: str
    parent_canonical_id: str
    # Issue #220: confidence/call_sites/bases/etc when the underlying
    # edge carried relationship_metadata; {} otherwise.
    metadata: Dict[str, Any] = {}


class GapNoteModel(BaseModel):
    canonical_id: str
    reason: str


class TraceResponse(BaseModel):
    repo_id: str
    ingestion_id: str
    resolved_start: ResolvedStartModel
    relation_types: List[str]
    direction: str
    max_depth: int
    hops: List[HopModel]
    truncated: bool
    depth_limited: bool
    gaps: List[GapNoteModel]
    envelope: Optional[EvidenceEnvelope] = None


class ImpactBasisModel(BaseModel):
    relation_type: str
    hop_distance: int
    path: List[str]
    # Issue #220: see HopModel.metadata.
    metadata: Dict[str, Any] = {}


class ImpactCandidateModel(BaseModel):
    canonical_id: str
    file_path: str
    basis: List[ImpactBasisModel]


class ImpactResponse(BaseModel):
    repo_id: str
    ingestion_id: str
    resolved_start: ResolvedStartModel
    relation_types_considered: List[str]
    max_depth: int
    candidates: List[ImpactCandidateModel]
    truncated: bool
    envelope: Optional[EvidenceEnvelope] = None


# --- Issue #200, Stage A3: bounded evidence-sufficiency workflow ---


class EvidenceRequest(BaseModel):
    mode: Literal["orient", "trace", "impact"]
    # TRACE/IMPACT: a canonical_id or bare symbol name (see
    # resolve_start_symbol). Required for those modes, rejected for ORIENT.
    start: Optional[str] = None
    # TRACE only. None -> {"CALL"}, matching the existing GET /trace default.
    relation_types: Optional[List[str]] = None
    # TRACE only.
    direction: str = "forward"
    # TRACE/IMPACT only. None -> the mode's server ceiling
    # (settings.TRACE_MAX_DEPTH / IMPACT_MAX_DEPTH).
    max_depth: Optional[int] = None
    # ORIENT only: which structural-inventory facets are required for
    # this request to be sufficient (e.g. ["services", "manifests"]).
    required_facets: Optional[List[str]] = None
    # TRACE only: a canonical_id the traversal must reach for the
    # request to be sufficient. Without it, TRACE only obligates a
    # resolved start (see evidence_sufficiency.assess_trace).
    required_target: Optional[str] = None
    # Stage A4, all modes: when set, one /generate call explains the
    # finalized evidence (see evidence_service._generate_evidence_
    # explanation). Omitted -> no generation, structured evidence only.
    explanation_query: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    # Issue #200 (Stage C, follow-up to #199): TRACE/IMPACT only, rejected
    # for ORIENT. Omitted (default) -> no authority assessment computed,
    # response identical to before this field existed. See
    # evidence_authority.py; never gates or replaces the mechanical
    # `assessment`.
    claim_type: Optional[
        Literal[
            "implemented_behavior",
            "design_rationale",
            "test_contract",
            "repository_overview",
        ]
    ] = None


class EvidenceItemModel(BaseModel):
    identity: str
    kind: str
    supporting: Optional[str] = None


class ExplanationModel(BaseModel):
    answer: Optional[str] = None
    model_used: Optional[str] = None
    model_alias: Optional[str] = None
    fallback_from: Optional[str] = None
    skipped_reason: Optional[str] = None


class EvidenceAssessmentModel(BaseModel):
    policy_version: str
    status: Literal["satisfied", "partial", "needs_clarification"]
    obligations: Dict[str, str]
    reason_codes: List[str]
    evidence: List[EvidenceItemModel]
    missing_obligations: List[str]


class EvidenceStepModel(BaseModel):
    action: str
    reason: str
    outcome: str


class AuthorityFindingModel(BaseModel):
    canonical_id: Optional[str] = None
    chunk_id: Optional[str] = None
    concerns: List[str]


class AuthorityAssessmentModel(BaseModel):
    policy_version: str
    claim_type: Optional[str] = None
    status: Literal[
        "authority_qualified",
        "authority_unqualified",
        "authority_unknown",
        "not_evaluated",
    ]
    findings: List[AuthorityFindingModel]


class EvidenceResponse(BaseModel):
    repo_id: str
    mode: str
    assessment: EvidenceAssessmentModel
    steps: List[EvidenceStepModel]
    stop_reason: str
    explanation: Optional[ExplanationModel] = None
    authority: Optional[AuthorityAssessmentModel] = None
    envelope: Optional[EvidenceEnvelope] = None
