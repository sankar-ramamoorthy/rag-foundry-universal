"""Size budgets (spec 027 FR-024, FR-025; research R2).

Both budgets are measured in UTF-8 bytes of the serialized result as it will be
sent. Nothing is clipped: a result is returned whole or refused with the numbers.
"""

from __future__ import annotations

import json
from typing import Any

from .errors import ToolFailure, build_failure

EVIDENCE_BUDGET = 24 * 1024
TOTAL_BUDGET = 64 * 1024


def serialized_size(value: Any) -> int:
    """Bytes of the compact JSON form, characters left unescaped (as sent)."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def text_blocks_size(blocks: list[str]) -> int:
    return sum(len(b.encode("utf-8")) for b in blocks)


def refuse(budget: str, limit: int, measured: int, how: str) -> ToolFailure:
    return ToolFailure(
        build_failure(
            "budget_exceeded",
            message=(
                f"The result would be {measured} bytes, over the {budget} budget "
                f"of {limit} bytes. Nothing was clipped or skipped."
            ),
            recovery=how,
            details={
                "budget": budget,
                "limit_bytes": limit,
                "measured_bytes": measured,
            },
        )
    )


def enforce(structured: dict[str, Any], evidence: Any, how_to_ask_for_less: str) -> str:
    """Check both budgets; return the text block that will accompany the result.

    ``evidence`` is the evidence-bearing payload (the source text for a read, the
    rows for a listing). The total counts the structured content and every text
    block together, so the duplicated text form counts in full.
    """
    evidence_size = serialized_size(evidence)
    if evidence_size > EVIDENCE_BUDGET:
        raise refuse("evidence", EVIDENCE_BUDGET, evidence_size, how_to_ask_for_less)
    text = json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
    total = serialized_size(structured) + text_blocks_size([text])
    if total > TOTAL_BUDGET:
        raise refuse("total", TOTAL_BUDGET, total, how_to_ask_for_less)
    return text
