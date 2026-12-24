"""What every tool shares: the approval guard and the pin."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NamedTuple

from ..budget import SINGLE_RECORD_TOO_LARGE, Fewer

from ..client import ProductClient
from ..config import ApprovalRecord
from ..errors import ToolFailure, build_failure
from ..validation import require_uuid


class Outcome(NamedTuple):
    """A tool's answer: the structured body, the evidence-bearing part of it (for
    the evidence budget) and how to ask for less if a budget is exceeded."""

    body: dict[str, Any]
    evidence: Any
    ask_less: str
    # A paged tool also says how its answer would look with fewer records, so a
    # refusal can name a limit that fits both budgets (FR-090).
    fewer: Fewer | None = None
    records: int = 0
    # The parameter a refusal tells the caller to lower, and what to say when
    # even one record does not fit.
    knob: str = "limit"
    floor: str = SINGLE_RECORD_TOO_LARGE


@dataclass(frozen=True)
class Deps:
    approval: ApprovalRecord
    client: ProductClient


def authorize(deps: Deps, repo_id: object, generation_id: object) -> tuple[str, str]:
    """Validate the pin and refuse anything but the approved repository and
    generation, before any request is made (FR-018). The refusal is the same for
    every mismatch so it reveals nothing about what exists."""
    repo = require_uuid(repo_id, "repo_id")
    gen = require_uuid(generation_id, "generation_id")
    if repo != deps.approval.repo_id or gen != deps.approval.generation_id:
        raise ToolFailure(build_failure("denied"))
    return repo, gen


def pin(deps: Deps) -> dict[str, Any]:
    a = deps.approval
    return {
        "repo_id": a.repo_id,
        "generation_id": a.generation_id,
        "commit_sha": a.commit_sha,
    }
