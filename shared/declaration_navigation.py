"""HTTP representation shared by the ingestion and product navigation APIs."""

from typing import Literal

from pydantic import BaseModel, Field

# Machine-readable reasons for an `unavailable` page. Producer-supplied
# (`partial` / `verified_empty`) pages carry no code: their `reason` is the
# producer's own statement. The set is open: new codes may be added without a
# schema change, so clients must treat an unknown code as opaque.
INVENTORY_NOT_AVAILABLE = "inventory_not_available"
UNSUPPORTED_LANGUAGE = "unsupported_language"


class DeclarationItem(BaseModel):
    ordinal: int
    qualified_name: str
    kind: str
    owner_ordinal: int | None
    start_line: int | None
    end_line: int | None


class DeclarationPage(BaseModel):
    repo_id: str
    generation_id: str
    commit_sha: str | None
    path: str
    coverage: Literal["partial", "verified_empty", "unavailable"]
    scope: str | None
    reason: str
    reason_code: str | None = Field(
        default=None,
        description=(
            "Machine-readable reason when coverage is unavailable: "
            "'inventory_not_available' (a source file has no recorded "
            "inventory in this generation; the cause is not established, and it "
            "is not asserted to be a legacy generation) or "
            "'unsupported_language' (no inventory is produced for this file "
            "type). Null otherwise. Treat unknown codes as opaque."
        ),
    )
    occurrences: list[DeclarationItem]
    next_cursor: str | None
