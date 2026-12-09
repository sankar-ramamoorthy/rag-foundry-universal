"""The gateway control-plane routes (spec 022, slice 1).

``POST /v1/gateway/pins``, ``GET /v1/gateway/limits``,
``PUT /v1/gateway/admin/settings`` and ``POST /v1/gateway/admin/revoke``.

Bodies are parsed by hand rather than with request models, so that every refusal
is a gateway error naming its field and Ask's own 422 format is left alone. Every
reply, including an error, passes the credential scrubber.
"""

from __future__ import annotations

import hmac
import json
import logging
import math
import re
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.core import provider_capture
from src.gateway import connections, credentials, limits, pins, settings
from src.gateway.errors import GatewayError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/v1/gateway", tags=["gateway"])

_PIN_FIELDS = (
    "model",
    "run_seconds",
    "settings",
    "max_output_tokens",
    "timeout_seconds",
    "price_currency",
)


def _reply(content: Dict[str, Any], status: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status, content=content)


_FIELD_UNSAFE = re.compile(r"[^A-Za-z0-9_.\[\]-]")
_MESSAGE_UNSAFE = re.compile(r"[^ -~]")
MAX_FIELD_CHARS = 64
MAX_MESSAGE_CHARS = 240


def _safe_field(field: str) -> str:
    """A caller-supplied field name, made safe to send back: credentials removed,
    only plain name characters, bounded."""
    cleaned = _FIELD_UNSAFE.sub("_", provider_capture.scrub_secrets(field))
    return cleaned[:MAX_FIELD_CHARS]


def _safe_message(message: str) -> str:
    cleaned = _MESSAGE_UNSAFE.sub("?", provider_capture.scrub_secrets(message))
    return cleaned[:MAX_MESSAGE_CHARS]


def _error(err: GatewayError) -> JSONResponse:
    body = err.body()
    body["error"]["message"] = _safe_message(err.message)
    if "field" in body["error"]:
        body["error"]["field"] = _safe_field(str(body["error"]["field"]))
    headers = {"WWW-Authenticate": "Bearer"} if err.code == "unauthorized" else None
    return JSONResponse(status_code=err.status, content=body, headers=headers)


def _ready() -> None:
    credentials.register()  # read-only: creation belongs to start-up
    if not credentials.state_usable():  # native Windows with no directory named
        raise GatewayError.of(
            "gateway_unavailable", "the gateway state directory is not configured"
        )
    if not credentials.credentials_distinct():
        logger.warning("gateway routes are refused: the token equals the admin secret")
        raise GatewayError.of(
            "gateway_unavailable", "the gateway credentials are misconfigured"
        )


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _caller(request: Request) -> None:
    _ready()
    expected = credentials.caller_token()
    if expected is None:
        raise GatewayError.of("gateway_unavailable", "the gateway has no caller token")
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not given or not _same(given, expected):
        raise GatewayError.of("unauthorized", "missing or invalid caller token")


def _admin(request: Request) -> None:
    _ready()
    expected = credentials.admin_secret()
    if expected is None:
        raise GatewayError.of("gateway_unavailable", "the gateway has no admin secret")
    given = request.headers.get("x-admin-secret", "")
    if not given or not _same(given, expected):
        raise GatewayError.of("admin_unauthorized", "missing or invalid admin secret")


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not allowed")  # NaN, Infinity, -Infinity


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):  # 1e999 overflows to infinity
        raise ValueError("number out of range")
    return value


async def _json_body(request: Request) -> Dict[str, Any]:
    """The request's JSON object, read in pieces and never more than the limit.

    A declared length over the limit is refused without reading (an early exit
    only: the length can be missing or wrong, so the count below is the guard).
    """
    too_large = GatewayError.of("request_too_large", "the request body is too large")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limits.MAX_CONTROL_BODY_BYTES:
        raise too_large
    received = bytearray()
    async for chunk in request.stream():
        if len(received) + len(chunk) > limits.MAX_CONTROL_BODY_BYTES:
            raise too_large
        received.extend(chunk)
    try:
        body = json.loads(
            bytes(received).decode("utf-8"),
            parse_constant=_no_constant,
            parse_float=_finite_float,
        )
    except (UnicodeDecodeError, ValueError) as exc:
        raise GatewayError.of(
            "invalid_request", "the body is not valid JSON", field="body"
        ) from exc
    if not isinstance(body, dict):
        raise GatewayError.of(
            "invalid_request", "the body must be a JSON object", field="body"
        )
    return body


def _current_settings() -> Dict[str, Any]:
    try:
        return settings.load()
    except settings.SettingsUnreadable as exc:
        raise GatewayError.of(
            "gateway_unavailable", "the gateway settings cannot be read"
        ) from exc


@router.post("/pins")
async def create_pin(request: Request) -> JSONResponse:
    try:
        _caller(request)
        body = await _json_body(request)
        for name in body:
            if name not in _PIN_FIELDS:
                raise GatewayError.of(
                    "invalid_request",
                    "is not a field of a pin request",
                    field=str(name),
                )
        issued = pins.issue(
            body.get("model"),
            run_seconds=body.get("run_seconds"),
            settings=body.get("settings"),
            max_output_tokens=body.get("max_output_tokens"),
            timeout_seconds=body.get("timeout_seconds"),
            price_currency=body.get("price_currency"),
        )
    except GatewayError as err:
        return _error(err)
    claims = issued.claims
    return _reply(
        {
            "pin": issued.token,
            "pin_id": claims.pin_id,
            "expires_at": datetime.fromtimestamp(
                claims.expires_at, tz=timezone.utc
            ).isoformat(),
            "connection": claims.name,
            "model": claims.route,
            "context_window": claims.context_window,
            "max_output_tokens": claims.max_output_tokens,
            "max_request_bytes": claims.max_request_bytes,
            "timeout_seconds": claims.timeout_seconds,
            "price": None,
        }
    )


@router.get("/limits")
async def get_limits(request: Request) -> JSONResponse:
    try:
        _caller(request)
        current = _current_settings()
        return _reply(
            {
                "ceilings": current["ceilings"],
                "pin_margin_seconds": limits.PIN_MARGIN_SECONDS,
                "connections": connections.list_approved(current),
            }
        )
    except GatewayError as err:
        return _error(err)


@router.put("/admin/settings")
async def put_settings(request: Request) -> JSONResponse:
    try:
        _admin(request)
        body = await _json_body(request)
        return _reply(settings.view(settings.apply_update(body)))
    except GatewayError as err:
        return _error(err)


@router.post("/admin/revoke")
async def revoke(request: Request) -> JSONResponse:
    try:
        _admin(request)
        credentials.replace_signing_key()
    except GatewayError as err:
        return _error(err)
    except OSError:
        return _error(
            GatewayError.of(
                "gateway_unavailable", "the signing key could not be replaced"
            )
        )
    logger.warning("gateway: every pin was revoked")
    return _reply({"revoked": True})
