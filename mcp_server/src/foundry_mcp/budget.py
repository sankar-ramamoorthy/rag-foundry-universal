"""Size budgets (spec 027 FR-024, FR-025; research R2).

Both budgets are measured in UTF-8 bytes. The *evidence* size is that of the
evidence-bearing payload serialized as JSON (the source text for a read, the rows for
a listing). The *total* size is that of the **complete JSON-RPC response as written to
the client**: the structured content and the text block, each escaped as they are
nested on the wire, plus the framing. Nothing is clipped: a result is returned whole or
refused with the measured size.

The total is measured by building the same message the SDK's stdio transport writes
(``JSONRPCResponse`` dumped with ``by_alias`` and ``exclude_unset``, then a newline),
with the id of the request being answered, so the measure is never below the real size
(it sits a constant few bytes above it: the dump also counts default-valued fields the
transport omits). The
text block carries the structured content a second time as a JSON string, so every
quote, backslash and newline in it is escaped again; measuring each form separately
(the first version of this module did) undercounts escape-heavy content badly.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from mcp.types import CallToolResult, TextContent
from mcp_types import JSONRPCResponse

from .errors import ToolFailure, build_failure

EVIDENCE_BUDGET = 24 * 1024
TOTAL_BUDGET = 64 * 1024

# Used only when the request id is not known (never over MCP, where the SDK supplies
# it). JSON-RPC lets a client choose any integer or *string* id of any length, so a
# fixed assumption can undercount: the real id is measured whenever it is available.
_FALLBACK_REQUEST_ID = 2**63 - 1


def serialized_size(value: Any) -> int:
    """Bytes of the compact JSON form, characters left unescaped."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def wire_size(
    result: CallToolResult, request_id: int | str = _FALLBACK_REQUEST_ID
) -> int:
    """Bytes of the complete response message for this result, as sent, including
    the id of the request it answers (an integer or a string of any length)."""
    message = JSONRPCResponse(
        jsonrpc="2.0",
        id=request_id,
        result=result.model_dump(mode="json", by_alias=True, exclude_none=True),
    )
    line = message.model_dump_json(by_alias=True, exclude_unset=True) + "\n"
    return len(line.encode("utf-8"))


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


def _result(structured: dict[str, Any]) -> CallToolResult:
    text = json.dumps(structured, ensure_ascii=False, separators=(",", ":"))
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=structured,
        is_error=False,
    )


# What a paged tool may be asked to return for fewer records: the structured body
# and the evidence-bearing part, as they would be for the first `count` records.
Fewer = Callable[[int], tuple[dict[str, Any], Any]]

SINGLE_RECORD_TOO_LARGE = (
    "A single record is larger than the size budget, so no smaller limit helps."
)


def fitting_advice(
    fewer: Fewer,
    records: int,
    request_id: int | str = _FALLBACK_REQUEST_ID,
    knob: str = "limit",
    floor: str = SINGLE_RECORD_TOO_LARGE,
) -> str:
    """The largest limit below `records` whose page fits BOTH budgets, measured
    the way the real answer is (evidence size, and the complete response as
    written, with this request's id). None fits, or the page already holds one
    record: say so, and never advise shrinking a page of one (FR-090)."""
    for count in range(records - 1, 0, -1):
        structured, evidence = fewer(count)
        if serialized_size(evidence) > EVIDENCE_BUDGET:
            continue
        if wire_size(_result(structured), request_id) <= TOTAL_BUDGET:
            return f"Use {knob} {count} or smaller."
    return floor


def enforce(
    structured: dict[str, Any],
    evidence: Any,
    how_to_ask_for_less: str,
    request_id: int | str = _FALLBACK_REQUEST_ID,
    fewer: Fewer | None = None,
    records: int = 0,
    knob: str = "limit",
    floor: str = SINGLE_RECORD_TOO_LARGE,
) -> CallToolResult:
    """Check both budgets and return the result exactly as it will be sent.

    A paged tool passes `fewer` and `records`; a refusal then names a limit that
    fits both budgets instead of the generic advice."""
    evidence_size = serialized_size(evidence)
    result = _result(structured)
    total = wire_size(result, request_id)
    if evidence_size <= EVIDENCE_BUDGET and total <= TOTAL_BUDGET:
        return result
    if fewer is not None:
        how_to_ask_for_less = fitting_advice(fewer, records, request_id, knob, floor)
    if evidence_size > EVIDENCE_BUDGET:
        raise refuse("evidence", EVIDENCE_BUDGET, evidence_size, how_to_ask_for_less)
    raise refuse("total", TOTAL_BUDGET, total, how_to_ask_for_less)
