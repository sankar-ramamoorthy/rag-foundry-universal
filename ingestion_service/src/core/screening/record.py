"""Spec 026 FR-014: what was screened, by which versions. Counts only: no path,
value or content. No record means not screened.
"""

from __future__ import annotations

from typing import Any

from src.core.screening import versions

# Only these mean every eligible input was decided on.
COMPLETED = ("completed_with_exclusions", "completed_without_detections")


def _record(status: str, **counts: Any) -> dict:
    return {
        "policy_version": versions.POLICY_VERSION,
        "implementation_version": versions.IMPLEMENTATION_VERSION,
        "status": status,
        "eligible": 0,
        "screened": 0,
        "withheld": {},
        "not_eligible": {},
        "reused": 0,
        **counts,
    }


def started() -> dict:
    return _record("incomplete")


def failed() -> dict:
    return _record("failed")


def document(withheld_reason: str | None = None) -> dict:
    """One uploaded document: the single eligible input."""
    return _record(
        "completed_with_exclusions" if withheld_reason
        else "completed_without_detections",
        eligible=1,
        screened=1,
        withheld={withheld_reason: 1} if withheld_reason else {},
    )


def completed(tree, *, reused: int) -> dict:
    withheld = tree.withheld_counts()
    return _record(
        "completed_with_exclusions" if withheld else "completed_without_detections",
        eligible=tree.eligible,
        screened=tree.screened,
        withheld=withheld,
        not_eligible=dict(sorted(tree.not_eligible.items())),
        reused=reused,
    )


def refusal_reason(source_type: str, status: str, record: Any) -> str | None:
    """Why screening refused an uploaded document, from the server-written
    record only."""
    if source_type != "file" or status != "failed" or not isinstance(record, dict):
        return None
    if record.get("status") == "failed":
        return "screening_failed"
    if record.get("withheld", {}).get("credential_detected"):
        return "credential_detected"
    return None


def is_completed(record: Any) -> bool:
    return isinstance(record, dict) and record.get("status") in COMPLETED
