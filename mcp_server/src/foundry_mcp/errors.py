"""Failures the adapter reports (spec 027 FR-026, FR-029; data-model ToolFailure).

A failure is *built* from fields the adapter has chosen to permit. Nothing an
upstream error carries is forwarded unless it is on an allow-list: not its message,
not a path, and above all not a generation identifier, because Foundry's own stale
errors carry the unapproved current generation under more than one key (research R9).
The product error code Foundry returned is kept as ``upstream_code`` next to the
adapter's own ``code`` and recovery guidance.
"""

from __future__ import annotations

import json
import shlex
from typing import Any

from mcp.types import CallToolResult, TextContent

PRODUCT_CODES = frozenset(
    {
        "unavailable",
        "stale",
        "invalid_range",
        "resource_limit",
        "not_found",
        "invalid_request",
    }
)

# Foundry's closed set of reasons a file is withheld (ADR-055 and the source
# navigation contract). Anything else is dropped rather than echoed.
WITHHELD_REASONS = frozenset(
    {
        "credential_detected",
        "secret_file_name",
        "type_not_readable",
        "too_large",
        "not_text",
        "unreadable",
        "symbolic_link",
        "screening_failed",
    }
)

_LIMIT_FIELDS = (
    "max_lines",
    "max_text_bytes",
    "max_response_bytes",
    "max_queries",
    "max_scan_bytes",
    "max_seconds",
    "requested_lines",
    "requested_bytes",
    # Spec 028: what a graph or a result exceeded, as numbers only.
    "measured",
    "allowed",
)

_MESSAGES = {
    "denied": "This repository and generation are not approved for this adapter.",
    "approval_superseded": (
        "Foundry has moved on from the approved generation. "
        "No data from any other generation is returned."
    ),
    "invalid_upstream": "Foundry returned data that failed the adapter's checks.",
    "budget_exceeded": "The result is larger than the adapter's size budget.",
    "timeout": "Foundry did not answer within the time limit.",
    "cancelled": "The call was cancelled.",
    "invalid_request": "The request is not valid.",
    "transport_error": "Foundry could not be reached.",
    "upstream": "Foundry could not complete the request.",
    # Spec 031: the approval store.
    "approval_revoked": (
        "The approval for this repository was revoked. No data is returned."
    ),
    "approvals_invalid": (
        "The approval store is missing or cannot be used, so every request is "
        "refused."
    ),
}


def approve_command(alias: str | None = None) -> str:
    """The command the user runs, naming an alias only if the caller has one in
    scope or already served (FR-054). Never an identifier."""
    return f"`foundry-mcp approve {shlex.quote(alias) if alias else '<name>'}`"


def revoke_command(alias: str) -> str:
    return f"`foundry-mcp revoke {shlex.quote(alias)}`"


def _revoked_recovery(alias: str | None) -> str:
    return (
        f"The user can approve it again with {approve_command(alias)}. Do not look "
        "for its content elsewhere through this tool."
    )

_RECOVERY = {
    "denied": "Use the repository id and generation id returned by open_repository.",
    "approval_superseded": (
        "Stop. The operator must review and renew the approval for the new "
        "generation, then restart the adapter and call open_repository again."
    ),
    "invalid_upstream": (
        "Do not use this result. Report it to the operator; do not retry with "
        "different inputs."
    ),
    "budget_exceeded": "Ask for less: a smaller limit or a shorter line range.",
    "timeout": "Try again once the service is responsive; the adapter does not retry.",
    "cancelled": "Ask again if the result is still needed.",
    "invalid_request": "Correct the input named in the message and call again.",
    "transport_error": "Ask the operator to check that Foundry is running.",
    "approval_revoked": _revoked_recovery(None),
    "approvals_invalid": (
        "Ask the user to run `foundry-mcp doctor`; if nothing has been approved "
        f"yet, {approve_command()}. Do not retry automatically."
    ),
}

_UPSTREAM_RECOVERY = {
    "unavailable": (
        "The content is not available from Foundry. If a reason is given, it is "
        "the reason it is withheld; do not look for it elsewhere through this tool."
    ),
    "invalid_range": "Choose a line range inside the file; see total_lines.",
    "resource_limit": "Ask for less; the limit that applied is in details.",
    "not_found": "The path is not in this generation; use find_files to see paths.",
    "invalid_request": "Correct the request parameters and call again.",
}


def _resource_limit_details(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ("limit_type", "limit"):
        value = raw.get(name)
        if isinstance(value, str) and value.isidentifier():
            out[name] = value[:64]
    for key in _LIMIT_FIELDS:
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = value
    return out


def _upstream_details(upstream_code: str | None, raw: object) -> dict[str, Any]:
    """Details built from the allow-list only (data-model.md)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    if upstream_code == "resource_limit":
        out.update(_resource_limit_details(raw))
    elif upstream_code in ("not_found", "unavailable"):
        reason = raw.get("reason")
        if isinstance(reason, str) and reason in WITHHELD_REASONS:
            out["reason"] = reason
    if upstream_code == "unavailable":
        retry = raw.get("retry_after_seconds")
        if type(retry) is int and 1 <= retry <= 300:
            out["retry_after_seconds"] = retry
    return out


def build_failure(
    code: str,
    *,
    upstream_code: str | None = None,
    upstream_details: object = None,
    message: str | None = None,
    recovery: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The structured failure body.

    ``message`` and ``recovery`` override the fixed sentences only when the adapter
    itself supplies them (for example naming an input it rejected); they are never
    upstream text.
    """
    if upstream_code is not None and upstream_code not in PRODUCT_CODES:
        upstream_code = None  # an unknown upstream code is not forwarded
    merged: dict[str, Any] = {}
    if upstream_code is not None:
        merged.update(_upstream_details(upstream_code, upstream_details))
    if details:
        merged.update(details)
    default_recovery = _RECOVERY.get(code) or _UPSTREAM_RECOVERY.get(
        upstream_code or "", "Do not retry automatically; report this to the operator."
    )
    return {
        "ok": False,
        "code": code,
        "upstream_code": upstream_code,
        "message": message or _MESSAGES.get(code, _MESSAGES["upstream"]),
        "recovery": recovery or default_recovery,
        "details": merged,
    }


def approval_revoked(alias: str | None) -> dict[str, Any]:
    return build_failure("approval_revoked", recovery=_revoked_recovery(alias))


def from_product_error(status: int, body: object) -> dict[str, Any]:
    """Map a product error response (``{"error": {...}}``) to a failure."""
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return build_failure("invalid_upstream")
    upstream_code = error.get("code")
    if upstream_code not in PRODUCT_CODES:
        return build_failure("invalid_upstream")
    if upstream_code == "stale":
        # Both generation identifiers are dropped by construction: the allow-list
        # for `stale` is empty, so nothing from error["details"] is read.
        return build_failure("approval_superseded", upstream_code="stale")
    return build_failure(
        "upstream", upstream_code=upstream_code, upstream_details=error.get("details")
    )


def to_result(payload: dict[str, Any]) -> CallToolResult:
    """Structured content plus an equivalent text block (spec FR-012)."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return CallToolResult(
        is_error=payload.get("ok") is False,
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
    )


class ToolFailure(Exception):
    """Raised inside the adapter; always converted to an error result."""

    def __init__(self, payload: dict[str, Any]):
        super().__init__(payload.get("code", "failure"))
        self.payload = payload
