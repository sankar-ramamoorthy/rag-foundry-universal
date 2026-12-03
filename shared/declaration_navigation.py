"""HTTP representation shared by the ingestion and product navigation APIs."""

from typing import Literal

from pydantic import BaseModel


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
    occurrences: list[DeclarationItem]
    next_cursor: str | None
