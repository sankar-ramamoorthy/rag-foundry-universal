"""Reading a JSON request body in pieces, never beyond a limit (spec 022 FR-051).

The limit is enforced on the bytes actually received. A declared length over the
limit is refused without reading, as an early exit only: the length can be missing
or wrong, so the running count is the guard. The same strict parser reads the
control-plane bodies and the completion bodies.
"""

from __future__ import annotations

import json
import math
from typing import Any, Dict

from fastapi import Request

from src.gateway.errors import GatewayError


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not allowed")  # NaN, Infinity, -Infinity


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):  # 1e999 overflows to infinity
        raise ValueError("number out of range")
    return value


def load(raw: bytes) -> Any:
    """Strict JSON: UTF-8 only, no NaN or infinity, no overflowing numbers. Raises
    ``ValueError`` (which covers decoding errors) for anything else, including
    nesting too deep to read and integers too long to convert."""
    try:
        return json.loads(
            raw.decode("utf-8"),
            parse_constant=_no_constant,
            parse_float=_finite_float,
        )
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc


async def json_object(request: Request, limit: int) -> Dict[str, Any]:
    """The request's JSON object, read in pieces and never more than ``limit``."""
    too_large = GatewayError.of(
        "request_too_large", "the request body is too large", limit=limit
    )
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    received = bytearray()
    async for chunk in request.stream():
        if len(received) + len(chunk) > limit:
            raise too_large
        received.extend(chunk)
    try:
        body = load(bytes(received))
    except ValueError as exc:
        raise GatewayError.of(
            "invalid_request", "the body is not valid JSON", field="body"
        ) from exc
    if not isinstance(body, dict):
        raise GatewayError.of(
            "invalid_request", "the body must be a JSON object", field="body"
        )
    return body
