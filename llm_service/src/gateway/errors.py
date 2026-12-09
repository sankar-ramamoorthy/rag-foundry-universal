"""Gateway errors: one exception, one reply shape (spec 022 FR-050, FR-051).

Every reply the control plane refuses with is
``{"error": {"code", "message", "field"?, "limit"?}, "foundry": {...}}``.
Nothing is sent to a provider by this slice, so ``provider_attempt`` is always
``not_sent``.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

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
        limit: Optional[int] = None,
    ) -> None:
        self.status = STATUS[code]  # an unknown code is a programming error
        self.code = code
        self.message = message
        self.field = field
        self.limit = limit
        super().__init__(f"{code}: {message}")

    @classmethod
    def of(
        cls,
        code: str,
        message: str,
        *,
        field: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> "GatewayError":
        return cls(code, message, field=field, limit=limit)

    def body(self) -> Dict[str, Any]:
        error: Dict[str, Any] = {"code": self.code, "message": self.message}
        if self.field is not None:
            error["field"] = self.field
        if self.limit is not None:
            error["limit"] = self.limit
        return {
            "error": error,
            "foundry": {"provider_attempt": "not_sent", "provider_status": None},
        }
