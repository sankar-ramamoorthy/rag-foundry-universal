"""Gateway errors: one exception, one reply shape (spec 022 FR-050, FR-051).

Every refusal is
``{"error": {"code", "message", "field"?, "limit"?}, "foundry": {...}}``.
``foundry`` states what became of the provider attempt (FR-009): ``not_sent`` unless
the call reached the transport, ``provider_status`` when a status came back, and
``usage`` when the provider's reply stated it (FR-050).
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Union

ATTEMPT_STATES = ("not_sent", "response_received", "possibly_sent")

STATUS: Dict[str, int] = {
    "unauthorized": 401,
    "connection_not_approved": 403,
    "admin_unauthorized": 403,
    "pin_invalid": 409,
    "pin_expired": 409,
    "pin_connection_changed": 409,
    "request_too_large": 413,
    "invalid_request": 422,
    "unsupported_setting": 422,
    "unsupported_content": 422,
    "unsupported_provider": 422,
    "over_ceiling": 422,
    "price_not_declared": 422,
    "price_currency_mismatch": 422,
    "price_expires_too_soon": 422,
    "provider_error": 502,
    "context_exceeded": 502,
    "provider_unreachable": 502,
    "gateway_unavailable": 503,
    "provider_timeout": 504,
}


class GatewayError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        field: Optional[str] = None,
        limit: Optional[Union[int, float]] = None,
        provider_attempt: str = "not_sent",
        provider_status: Optional[int] = None,
        usage: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.status = STATUS[code]  # an unknown code is a programming error
        if provider_attempt not in ATTEMPT_STATES:
            raise ValueError(f"unknown provider attempt state: {provider_attempt}")
        self.code = code
        self.message = message
        self.field = field
        self.limit = limit
        self.provider_attempt = provider_attempt
        self.provider_status = provider_status
        self.usage = usage
        super().__init__(f"{code}: {message}")

    @classmethod
    def of(
        cls,
        code: str,
        message: str,
        *,
        field: Optional[str] = None,
        limit: Optional[Union[int, float]] = None,
        provider_attempt: str = "not_sent",
        provider_status: Optional[int] = None,
        usage: Optional[Dict[str, Any]] = None,
    ) -> "GatewayError":
        return cls(
            code,
            message,
            field=field,
            limit=limit,
            provider_attempt=provider_attempt,
            provider_status=provider_status,
            usage=usage,
        )

    def body(self) -> Dict[str, Any]:
        error: Dict[str, Any] = {"code": self.code, "message": self.message}
        if self.field is not None:
            error["field"] = self.field
        if self.limit is not None:
            error["limit"] = self.limit
        foundry: Dict[str, Any] = {
            "provider_attempt": self.provider_attempt,
            "provider_status": self.provider_status,
        }
        if self.usage is not None:
            foundry["usage"] = self.usage
        return {"error": error, "foundry": foundry}
