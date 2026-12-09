"""``POST /v1/chat/completions``: one model turn under a pin (spec 022, slice 2).

The order is fixed, and each step sends nothing if it refuses:

1. the caller token;
2. the pin, verified once (signature, expiry, fingerprint, approval) against one
   reading of the registry, which gives the claims and the connection snapshot;
3. the body, read in pieces and never beyond the pin's request ceiling, so an
   unauthenticated or unpinned caller makes the gateway read nothing;
4. the request, validated;
5. the provider request, built from the claims and the snapshot only;
6. the one attempt, under a deadline for the whole of it;
7. the reply, read from the provider's raw JSON.

Slice 2 serves the OpenAI-compatible route with a custom address. Cancellation,
capture and the other routes belong to later slices.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.core import provider_capture
from src.core.logging_config import describe_error
from src.gateway import body as bodies
from src.gateway import completion_request, openai_route, pins, transport
from src.gateway.errors import GatewayError
from src.gateway.routes import _caller, _error  # noqa: PLC2701

logger = logging.getLogger(__name__)

router = APIRouter(tags=["gateway"])

PIN_HEADER = "x-foundry-pin"


def _body(claims: pins.PinClaims, result: openai_route.Completion) -> Dict[str, Any]:
    return {
        "object": "chat.completion",
        "model": claims.route,
        "choices": [
            {
                "index": 0,
                "message": result.message,
                "finish_reason": result.finish_reason,
            }
        ],
        "foundry": {
            "provider_attempt": "response_received",
            "provider_status": result.status,
            "provider_finish_reason": result.provider_finish_reason,
            "usage": result.usage,
            "connection": claims.name,
            "model": claims.route,
            "continuation": result.continuation,
        },
    }


def _log(
    claims: Optional[pins.PinClaims],
    outcome: str,
    attempt: str,
    status: Optional[int],
    sizes: str,
) -> None:
    """FR-021: the model, a pin identifier, a status and sizes. Nothing else."""
    logger.info(
        "gateway call pin_id=%s model=%s outcome=%s attempt=%s provider_status=%s %s",
        claims.pin_id if claims else "-",
        provider_capture.scrub_secrets(claims.route) if claims else "-",
        outcome,
        attempt,
        status,
        sizes,
    )


@router.post("/v1/chat/completions")
async def create_completion(request: Request) -> JSONResponse:
    claims: Optional[pins.PinClaims] = None
    sent = False
    sizes = ""
    try:
        _caller(request)
        verified = pins.verify_connection(request.headers.get(PIN_HEADER))
        claims = verified.claims
        raw = await bodies.json_object(request, claims.max_request_bytes)
        asked = completion_request.parse(raw, claims)
        outbound = openai_route.build(verified, asked)
        sizes = f"request_bytes={len(outbound.body)}"
        sent = True  # from here on a request may have left the gateway
        reply = await transport.exchange(
            outbound,
            timeout=asked.timeout_seconds,
            limit=openai_route.response_limit(asked.max_tokens),
        )
        sizes += f" response_bytes={len(reply.body)}"
        result = openai_route.interpret(reply)
    except GatewayError as err:
        _log(claims, err.code, err.provider_attempt, err.provider_status, sizes)
        return _error(err)
    except Exception as exc:  # a fault in the gateway itself: say so, say nothing more
        logger.warning("gateway call failed: %s", describe_error(exc))
        fault = GatewayError.of(
            "provider_unreachable" if sent else "gateway_unavailable",
            "the gateway could not complete the call",
            provider_attempt="possibly_sent" if sent else "not_sent",
        )
        _log(claims, fault.code, fault.provider_attempt, None, sizes)
        return _error(fault)
    _log(claims, "ok", "response_received", result.status, sizes)
    return JSONResponse(status_code=200, content=_body(claims, result))
