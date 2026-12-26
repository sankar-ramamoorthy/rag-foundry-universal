from typing import Any, Dict, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


IngestionStatus = Literal[
    "accepted",
    "running",
    "completed",
    "failed",
]


class IngestRequest(BaseModel):
    """
    Contract-only request model for ingestion.

    This model defines WHAT is being ingested,
    not HOW ingestion is performed.
    """

    source_type: Literal["file", "bytes", "uri"] = Field(
        ...,
        description="Type of source being ingested",
        examples=["file"],
    )

    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="User-provided metadata to associate with the ingestion",
    )


class ScreeningRecord(BaseModel):
    """#548 (spec 026 FR-014): versions, status and counts. Never content."""

    policy_version: str
    implementation_version: str
    status: str
    eligible: int
    screened: int
    withheld: Dict[str, int]
    not_eligible: Dict[str, int]
    reused: int


class IngestResponse(BaseModel):
    """
    Response model for ingestion creation and status checks.
    """

    ingestion_id: UUID = Field(
        ...,
        description="Server-generated identifier for this ingestion request",
    )

    status: IngestionStatus = Field(
        ...,
        description="Current ingestion status",
        examples=["accepted", "running", "completed"],
    )

    screening: Optional[ScreeningRecord] = Field(
        default=None, description="Secret screening record; null if not screened"
    )

    reason: Optional[str] = Field(
        default=None,
        description="Why an uploaded document was refused by screening",
    )


class ErrorResponse(BaseModel):
    """
    Standard error envelope for all ingestion service errors.
    """

    error_code: str = Field(
        ...,
        description="Stable, machine-readable error code",
        examples=["INVALID_REQUEST"],
    )

    message: str = Field(
        ...,
        description="Human-readable error message",
    )

    details: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Optional structured error details",
    )
