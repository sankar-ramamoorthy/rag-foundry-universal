"""What the adapter accepts from the product API (spec 027 FR-023).

One strict model per route, written against ``frontend/openapi/product.openapi.json``
(product API 0.13.0). A successful upstream body is parsed through its model and only
the fields the model declares are passed on:

- a field the contract requires but the body lacks, or one of the wrong type, enum
  value or constant, makes the whole answer ``invalid_upstream``;
- a field the contract does not declare is dropped, so nothing upstream can occupy a
  key the adapter owns (``pin``, ``ok``);
- absent optional fields stay absent (``exclude_unset``), nullable ones stay as
  Foundry returned them.

``tests/contract`` checks these models against the artifact, so a change to either one
fails a test.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr
from pydantic import ValidationError

from .errors import ToolFailure, build_failure


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)


class Envelope(_Model):
    repo_id: StrictStr
    commit_sha: StrictStr | None = None
    coverage: Literal["complete", "partial", "unknown"] = "unknown"
    generation_id: StrictStr | None = None
    limitations: list[StrictStr] = []
    schema_version: StrictStr = "1"


class Readiness(_Model):
    repo_id: StrictStr
    status: Literal["ready"]
    generation_id: StrictStr
    commit_sha: StrictStr | None = None
    ingested_at: StrictStr | None = None
    is_incremental: StrictBool = False


class OrientGap(_Model):
    category: StrictStr
    reason: StrictStr
    path: StrictStr | None = None


class OrientManifest(_Model):
    kind: StrictStr
    path: StrictStr


class OrientService(_Model):
    name: StrictStr
    compose_file: StrictStr
    container_name: StrictStr | None = None
    dockerfile: StrictStr | None = None
    entry_point: StrictStr | None = None
    entry_point_source: StrictStr | None = None


class Orient(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    languages: dict[StrictStr, StrictInt]
    file_counts: dict[StrictStr, StrictInt]
    manifests: list[OrientManifest]
    services: list[OrientService]
    test_dirs: list[StrictStr]
    docs_dirs: list[StrictStr]
    heuristic_fields: list[StrictStr]
    gaps: list[OrientGap]
    envelope: Envelope
    commit_sha: StrictStr | None = None


class FileEntry(_Model):
    path: StrictStr
    canonical_id: StrictStr
    document_id: StrictStr
    doc_type: StrictStr
    source_status: Literal["available", "unavailable"]
    total_lines: StrictInt | None = None
    unavailable_reason: StrictStr | None = None


class Files(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    files: list[FileEntry]
    envelope: Envelope
    commit_sha: StrictStr | None = None
    next_cursor: StrictStr | None = None


class DeclarationItem(_Model):
    ordinal: StrictInt
    qualified_name: StrictStr
    kind: StrictStr
    owner_ordinal: StrictInt | None
    start_line: StrictInt | None
    end_line: StrictInt | None


class Declarations(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    commit_sha: StrictStr | None
    path: StrictStr
    coverage: Literal["partial", "verified_empty", "unavailable"]
    scope: StrictStr | None
    reason: StrictStr
    occurrences: list[DeclarationItem]
    next_cursor: StrictStr | None
    envelope: Envelope
    reason_code: StrictStr | None = None


class Source(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    path: StrictStr
    canonical_id: StrictStr
    document_id: StrictStr
    doc_type: StrictStr
    representation: Literal["stored_source"]
    start_line: StrictInt
    end_line: StrictInt
    complete_file: StrictBool
    text: StrictStr
    returned_text_sha256: StrictStr
    envelope: Envelope
    commit_sha: StrictStr | None = None
    next_start_line: StrictInt | None = None
    source_kind: Literal["code", "documentation", "configuration", "unclassified"] = (
        "unclassified"
    )
    text_sha256: StrictStr | None = None
    total_lines: StrictInt | None = None


class SymbolLocation(_Model):
    status: Literal[
        "verified_range", "range_unconfirmed", "multiple_occurrences", "unavailable"
    ]
    declaration_check: Literal[
        "one_occurrence",
        "multiple_occurrences",
        "not_in_inventory",
        "scan_incomplete",
        "not_checked",
        "inventory_unavailable",
        "range_mismatch",
    ]
    start_line: StrictInt | None = None
    end_line: StrictInt | None = None
    basis: Literal["stored_span", "declaration_inventory"] | None = None
    occurrence_count: StrictInt | None = None
    occurrence_count_kind: Literal["exact", "at_least"] | None = None
    inventory_coverage: Literal["partial", "verified_empty", "unavailable"] | None = (
        None
    )


class SymbolCandidate(_Model):
    canonical_id: StrictStr
    path: StrictStr
    symbol_path: StrictStr
    location: SymbolLocation
    kind: StrictStr | None = None
    kind_basis: Literal["declaration_inventory"] | None = None


class Symbols(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    query: StrictStr
    resolution: Literal["none", "unique", "ambiguous"]
    candidate_count: StrictInt
    candidates: list[SymbolCandidate]
    envelope: Envelope
    commit_sha: StrictStr | None = None
    path: StrictStr | None = None
    next_cursor: StrictStr | None = None


class ImportedName(_Model):
    name: StrictStr
    alias: StrictStr | None = None


class EdgeEvidence(_Model):
    """Recorded evidence only; a field the index did not record is absent."""

    call_sites: list[StrictInt] | None = None
    call_site_count: StrictInt | None = None
    call_sites_truncated: StrictBool | None = None
    confidence: float | None = None
    imports: list[ImportedName] | None = None
    import_count: StrictInt | None = None
    imports_truncated: StrictBool | None = None
    bases: list[StrictStr] | None = None
    base_count: StrictInt | None = None
    bases_truncated: StrictBool | None = None
    method_name: StrictStr | None = None


class RelationshipEdge(_Model):
    from_id: StrictStr
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    to_id: StrictStr
    target_resolution: Literal[
        "indexed_target", "unresolved_name", "unresolved_import_root"
    ]
    stored_record_count: StrictInt
    evidence: EdgeEvidence
    from_path: StrictStr | None = None
    to_path: StrictStr | None = None
    symbolic_label: StrictStr | None = None


class RelationshipAnchor(_Model):
    canonical_id: StrictStr
    path: StrictStr
    symbol_path: StrictStr | None = None


class Relationships(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    anchor: RelationshipAnchor
    direction: Literal["outgoing", "incoming"]
    relation_types: list[StrictStr]
    total_edges: StrictInt
    edges: list[RelationshipEdge]
    limited_visibility: StrictBool
    envelope: Envelope
    commit_sha: StrictStr | None = None
    next_cursor: StrictStr | None = None


class TraceLimits(_Model):
    max_depth: StrictInt
    max_nodes: StrictInt
    max_gaps: StrictInt


class TraceEdge(_Model):
    from_id: StrictStr
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    to_id: StrictStr
    evidence: EdgeEvidence


class TraceHop(_Model):
    depth: StrictInt
    parent_id: StrictStr
    node: RelationshipAnchor
    edge: TraceEdge


class TraceGap(_Model):
    parent_id: StrictStr
    relation_type: Literal["CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES"]
    reason: Literal["unresolved_name", "unresolved_import_root"]
    symbolic_label: StrictStr | None = None
    call_sites: list[StrictInt] | None = None
    call_site_count: StrictInt | None = None
    call_sites_truncated: StrictBool | None = None


class Trace(_Model):
    repo_id: StrictStr
    generation_id: StrictStr
    start: RelationshipAnchor
    direction: Literal["outgoing", "incoming"]
    relation_types: list[StrictStr]
    limits: TraceLimits
    hops: list[TraceHop]
    gaps: list[TraceGap]
    depth_limited: StrictBool
    truncated: StrictBool
    gaps_truncated: StrictBool
    limited_visibility: StrictBool
    envelope: Envelope
    commit_sha: StrictStr | None = None


def parse[M: _Model](model: type[M], body: object) -> M:
    """Validate an upstream body, or raise ``invalid_upstream``."""
    try:
        return model.model_validate(body)
    except ValidationError:
        # Never forward the validation detail: it can quote upstream values.
        raise ToolFailure(build_failure("invalid_upstream")) from None


def dump(parsed: _Model) -> dict[str, Any]:
    """The accepted fields only, absent optionals left absent."""
    return parsed.model_dump(mode="json", exclude_unset=True)
