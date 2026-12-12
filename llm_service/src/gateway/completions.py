"""``POST /v1/chat/completions``: one model turn under a pin (spec 022, slice 2).

The order is fixed, and each step sends nothing if it refuses:

1. the caller token;
2. the pin, verified once (signature, expiry, fingerprint, approval) against one
   reading of the registry, which gives the claims and the connection snapshot;
3. the body, read in pieces and never beyond the pin's request ceiling, so an
   unauthenticated or unpinned caller makes the gateway read nothing;
4. the request, validated;
5. the provider request, built from the claims and the snapshot only;
6. the pin authorized again, immediately before dispatch (expiry, revocation,
   approval), because step 3 took time. Step 2 stays first so that the size
   limit is the pin's and only a caller with a valid pin makes the gateway read;
7. the one attempt, under a deadline for the whole of it;
8. the reply, read from the provider's raw JSON, and rendered inside the same
   protection, so that text which cannot be sent is a controlled error.

The pinned provider selects the adapter (`ADAPTERS`). Slice 2 served the OpenAI-
compatible route with a custom address; slice 3 adds the NVIDIA NIM, Groq,
OpenRouter and Anthropic routes; slice 4 adds native Ollama. Slice 6 adds caller-
disconnect cancellation (`disconnect.py`) and bounded capture.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.core import provider_capture
from src.core.logging_config import describe_error
from src.gateway import body as bodies
from src.gateway import (
    anthropic_route,
    capture,
    completion_request,
    disconnect,
    ollama_route,
    openai_route,
    pins,
    profiles,
    transport,
)
from src.gateway.errors import GatewayError
from src.gateway.routes import _caller, _error  # noqa: PLC2701
from src.gateway.transport import Outbound, Reply

logger = logging.getLogger(__name__)

router = APIRouter(tags=["gateway"])

PIN_HEADER = "x-foundry-pin"


@dataclass(frozen=True)
class Adapter:
    """One provider dialect: the request it sends and the reply it reads."""

    build: Callable[[pins.VerifiedPin, completion_request.CompletionRequest], Outbound]
    interpret: Callable[[Reply], openai_route.Completion]


# The pinned provider selects the adapter. A provider without one is refused before
# anything is sent (`unsupported_provider`).
def _compatible(profile: profiles.Profile) -> Adapter:
    """The OpenAI-compatible dialect with one provider's profile."""

    def build(
        verified: pins.VerifiedPin, request: completion_request.CompletionRequest
    ):
        return openai_route.build(verified, request, profile)

    def interpret(reply: Reply) -> openai_route.Completion:
        return openai_route.interpret(reply, profile)

    return Adapter(build=build, interpret=interpret)


ADAPTERS: Dict[str, Adapter] = {
    "openai": Adapter(build=openai_route.build, interpret=openai_route.interpret),
    "anthropic": Adapter(
        build=anthropic_route.build, interpret=anthropic_route.interpret
    ),
    "ollama": Adapter(build=ollama_route.build, interpret=ollama_route.interpret),
    **{
        name: _compatible(profile)
        for name, profile in profiles.PROFILES.items()
        if name != "openai"
    },
}


def adapter_for(provider: str) -> Adapter:
    adapter = ADAPTERS.get(provider)
    if adapter is None:
        raise GatewayError.of(
            "unsupported_provider",
            "this route is not available through the gateway yet",
        )
    return adapter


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


def _render(claims: pins.PinClaims, result: openai_route.Completion) -> JSONResponse:
    """The success reply, serialized now: text that cannot be encoded (an unpaired
    surrogate the provider escaped) fails here, where it is a controlled error with
    what the provider did state, not later as a fault. The text is not repaired."""
    try:
        return JSONResponse(status_code=200, content=_body(claims, result))
    except (UnicodeError, ValueError):
        raise openai_route.unencodable(result.status, result.usage) from None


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


def _capture(
    directory: Optional[Path],
    claims: Optional[pins.PinClaims],
    outbound: Optional[Outbound],
    reply: Optional[Reply],
    result: Optional[openai_route.Completion],
    started: float,
    outcome: str,
    attempt: str,
    status: Optional[int],
) -> None:
    """One diagnostic record for a call that reached dispatch, handed off without
    waiting. Never raises, never changes what the caller gets (FR-059)."""
    if directory is None or claims is None or outbound is None:
        return
    try:
        usage = result.usage if result else None
        capture.submit(
            directory,
            capture.Observation(
                model=claims.route,
                provider=claims.provider,
                connection=claims.name,
                pin_id=claims.pin_id,
                outcome=outcome,
                attempt=attempt,
                status=status,
                latency_ms=(time.monotonic() - started) * 1000,
                request_body=outbound.body,
                reply_body=reply.body if reply else None,
                reply_status=reply.status if reply else None,
                finish_reason=result.provider_finish_reason if result else None,
                usage_source=(usage or {}).get("source") if result else None,
                usage=usage,
                tool_calls=(result.message.get("tool_calls") if result else None),
            ),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("gateway capture not recorded: %s", type(exc).__name__)


@router.post("/v1/chat/completions")
async def create_completion(request: Request) -> JSONResponse:
    claims: Optional[pins.PinClaims] = None
    sent = False
    sizes = ""
    watch = disconnect.Watch(request)
    directory: Optional[Path] = None
    outbound: Optional[Outbound] = None
    reply: Optional[Reply] = None
    result: Optional[openai_route.Completion] = None
    started = time.monotonic()
    try:
        _caller(request)
        directory = capture.directory_for(request.headers)  # after authentication
        pin_token = request.headers.get(PIN_HEADER)
        verified = pins.verify_connection(pin_token)
        claims = verified.claims
        raw = await bodies.json_object(request, claims.max_request_bytes)
        asked = completion_request.parse(raw, claims)
        adapter = adapter_for(claims.provider)
        outbound = adapter.build(verified, asked)
        sizes = f"request_bytes={len(outbound.body)}"
        if await watch.gone_before_send():  # a suspension, but before the last check
            raise GatewayError.of(
                "provider_unreachable",
                "the caller disconnected before the call was sent",
                provider_attempt="not_sent",
            )
        # From here to the first step of the exchange there is no suspension: the
        # watcher is a task, which only starts when this one next yields.
        watch.start()
        pins.authorize_dispatch(pin_token, verified)  # synchronous: nothing between
        sent = True  # from here on a request may have left the gateway
        started = time.monotonic()
        watch.arm()
        try:
            reply = await transport.exchange(
                outbound,
                timeout=asked.timeout_seconds,
                limit=openai_route.response_limit(asked.max_tokens),
            )
        finally:
            watch.disarm()
        sizes += f" response_bytes={len(reply.body)}"
        result = adapter.interpret(reply)
        response = _render(claims, result)
    except transport.AttemptCancelled as cancelled:
        if not watch.ours():
            # Not the caller's disconnect alone (a shutdown, say): finalize the
            # dispatched call once, then let the cancellation propagate.
            _log(claims, "cancelled", cancelled.attempt, cancelled.status, sizes)
            _capture(
                directory, claims, outbound, None, None, started,
                "cancelled", cancelled.attempt, cancelled.status,
            )  # fmt: skip
            raise
        gone = GatewayError.of(
            "provider_unreachable",
            "the caller disconnected during the call",
            provider_attempt=cancelled.attempt,
            provider_status=cancelled.status,
        )
        _log(claims, gone.code, gone.provider_attempt, gone.provider_status, sizes)
        _capture(
            directory, claims, outbound, None, None, started,
            "cancelled", cancelled.attempt, cancelled.status,
        )  # fmt: skip
        return _error(gone)  # nobody is left to read it; the evidence is the log
    except GatewayError as err:
        _log(claims, err.code, err.provider_attempt, err.provider_status, sizes)
        if sent:
            _capture(
                directory, claims, outbound, reply, None, started,
                err.code, err.provider_attempt, err.provider_status,
            )  # fmt: skip
        return _error(err)
    except Exception as exc:  # a fault in the gateway itself: say so, say nothing more
        logger.warning("gateway call failed: %s", describe_error(exc))
        fault = GatewayError.of(
            "provider_unreachable" if sent else "gateway_unavailable",
            "the gateway could not complete the call",
            provider_attempt="possibly_sent" if sent else "not_sent",
        )
        _log(claims, fault.code, fault.provider_attempt, None, sizes)
        if sent:
            _capture(
                directory, claims, outbound, reply, None, started,
                fault.code, fault.provider_attempt, None,
            )  # fmt: skip
        return _error(fault)
    else:
        # Every path finalizes before the watcher is awaited below: a cancellation
        # arriving at that suspension must not lose a dispatched call's record.
        _log(claims, "ok", "response_received", result.status, sizes)
        _capture(
            directory, claims, outbound, reply, result, started,
            "ok", "response_received", result.status,
        )  # fmt: skip
        return response
    finally:
        await watch.stop()
