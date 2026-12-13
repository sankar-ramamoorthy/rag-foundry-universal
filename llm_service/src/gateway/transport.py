"""The gateway's own HTTP transport (spec 022 FR-008, FR-009, FR-040, FR-044).

One call makes at most one provider attempt, and this module is why that holds
with the model library out of the path: a fresh client per attempt, no retries, no
redirects, no connection reuse, no proxy or certificate settings read from the
environment, TLS certificate verification always on, and nothing sent except the
one request.

* **One deadline.** The connection, the transmission of the request and the
  reading of the reply all run under a single deadline, so a provider that
  trickles bytes cannot outlast it by staying inside a per-read timeout.
* **Bounded reply.** The body is read in pieces and refused beyond a limit. A gzip
  reply is decoded in pieces too, against the same limit on the decoded size, so a
  small compressed reply cannot expand without bound. Any other encoding is
  refused, since only gzip is asked for.
* **A conservative account of what was sent.** ``not_sent`` needs positive
  evidence: the connection failed, or timed out, before the first byte of the
  request was written. A status line makes it ``response_received``. Anything else
  (a timeout of unknown phase, a dropped connection, an unexpected failure) is
  ``possibly_sent``.
* **Resources always released.** The client closes however the attempt ends,
  including when the calling task is cancelled.

The errors it raises carry fixed messages only: nothing the provider or the
library said, and no address or credential, reaches a reply or a log.
"""

from __future__ import annotations

import asyncio
import logging
import ssl
import zlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx

from src.core.logging_config import describe_error
from src.gateway.errors import GatewayError

logger = logging.getLogger(__name__)

_CONNECT_STEPS = ("connection.connect_tcp", "connection.start_tls")
_SEND_STEPS = ("send_request_headers", "send_request_body")


_context: Optional[ssl.SSLContext] = None


def prepare() -> None:
    """Build the one TLS context every attempt uses, at start-up.

    The bundled certificate authorities (certifi), certificate and host name
    verification on, and nothing read from the environment (``SSL_CERT_FILE`` and
    the like). Building it costs a few hundred milliseconds of blocking work and
    touches no network, so it is done here, before the service takes requests,
    and never inside a call: a deadline cannot interrupt synchronous work. It is
    the gateway's own object; no library setting changes.
    """
    global _context
    _context = httpx.create_ssl_context(verify=True, trust_env=False)


def tls_context() -> ssl.SSLContext:
    """The prepared context. An attempt never builds one itself: if start-up could
    not, the gateway cannot reach a provider and says so, before anything is sent."""
    if _context is None:
        raise GatewayError.of(
            "gateway_unavailable",
            "the gateway's TLS settings were not prepared at start-up",
        )
    return _context


@dataclass(frozen=True)
class Outbound:
    """The one provider request. It holds credentials, so it is never shown."""

    url: str = field(repr=False)
    headers: Dict[str, str] = field(repr=False)
    body: bytes = field(repr=False)
    max_tokens: int = 0


@dataclass(frozen=True)
class Reply:
    """What the provider answered: its status and the decoded, bounded body."""

    status: int
    body: bytes = field(repr=False)


class _Phase:
    """How far the attempt got, learned from the HTTP library's own trace."""

    def __init__(self) -> None:
        self.connecting = False
        self.sending = False
        self.status: Optional[int] = None

    async def trace(self, event: str, info: Dict[str, Any]) -> None:
        if not event.endswith(".started"):
            return
        step = event[: -len(".started")]
        if step in _CONNECT_STEPS:
            self.connecting = True
        elif step.rsplit(".", 1)[-1] in _SEND_STEPS:
            self.sending = True


_MAY_HAVE_LEFT = "the connection to the provider failed after the request may have left"


def _error(
    code: str,
    message: str,
    attempt: str,
    status: Optional[int] = None,
) -> GatewayError:
    return GatewayError.of(
        code, message, provider_attempt=attempt, provider_status=status
    )


def _too_large(status: int) -> GatewayError:
    return _error(
        "provider_error",
        "the provider's reply is larger than the gateway accepts",
        "response_received",
        status,
    )


def _undecodable(status: int, message: str) -> GatewayError:
    return _error("provider_error", message, "response_received", status)


def _decoder(response: httpx.Response) -> Optional[Any]:
    encoding = response.headers.get("content-encoding", "").strip().lower()
    if encoding in ("", "identity"):
        return None
    if encoding == "gzip":
        return zlib.decompressobj(zlib.MAX_WBITS | 16)
    raise _undecodable(
        response.status_code, "the provider's reply uses an encoding not asked for"
    )


async def _read(response: httpx.Response, limit: int) -> bytes:
    """The reply body, decoded, and never more than ``limit`` bytes of either the
    wire form or the decoded form."""
    status = response.status_code
    decoder = _decoder(response)
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _too_large(status)  # an early exit; the count below is the guard
    pieces: List[bytes] = []
    received = 0
    produced = 0
    async for chunk in response.aiter_raw():
        received += len(chunk)
        if received > limit:
            raise _too_large(status)
        if decoder is None:
            pieces.append(chunk)
            produced += len(chunk)
            continue
        data = chunk
        while data:
            try:
                out = decoder.decompress(data, limit + 1 - produced)
            except zlib.error as exc:
                raise _undecodable(
                    status, "the provider's reply could not be decoded"
                ) from exc
            produced += len(out)
            pieces.append(out)
            if produced > limit:
                raise _too_large(status)
            if decoder.unused_data:  # bytes after the first member ended
                raise _undecodable(
                    status, "the provider's reply has more than one compressed part"
                )
            data = decoder.unconsumed_tail
    if decoder is not None and not decoder.eof:
        raise _undecodable(status, "the provider's reply was cut off")
    return b"".join(pieces)


async def _attempt(
    outbound: Outbound, timeout: float, limit: int, phase: _Phase
) -> Reply:
    wire = httpx.AsyncHTTPTransport(
        verify=tls_context(),  # certificate verification is never switched off
        trust_env=False,
        retries=0,
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
    )
    async with httpx.AsyncClient(
        transport=wire,
        trust_env=False,  # no proxy, netrc or certificate settings from the environment
        follow_redirects=False,
        timeout=httpx.Timeout(timeout),
    ) as client:
        request = client.build_request(
            "POST",
            outbound.url,
            headers=outbound.headers,
            content=outbound.body,
            extensions={"trace": phase.trace},
        )
        response = await client.send(request, stream=True)
        phase.status = response.status_code
        try:
            body = await _read(response, limit)
        finally:
            await response.aclose()
        return Reply(status=response.status_code, body=body)


def _deadline(phase: _Phase) -> GatewayError:
    message = "the provider did not answer within the deadline"
    if phase.status is not None:
        return _error("provider_timeout", message, "response_received", phase.status)
    if phase.connecting and not phase.sending:
        return _error("provider_timeout", message, "not_sent")
    return _error("provider_timeout", message, "possibly_sent")


class AttemptCancelled(asyncio.CancelledError):
    """The attempt was cancelled (the caller went away, or the task was cancelled).

    Still a ``CancelledError``, so it propagates as one. It carries what the gateway
    knows of the attempt, by the same rule as a deadline: a status means
    ``response_received``; the connection never having started to send means
    ``not_sent``; anything else is ``possibly_sent``. The connection is already closed
    when this is raised.
    """

    def __init__(self, attempt: str, status: Optional[int]) -> None:
        super().__init__()
        self.attempt = attempt
        self.status = status


def _cancelled(phase: _Phase) -> AttemptCancelled:
    if phase.status is not None:
        return AttemptCancelled("response_received", phase.status)
    if phase.connecting and not phase.sending:
        return AttemptCancelled("not_sent", None)
    return AttemptCancelled("possibly_sent", None)


def _failure(exc: BaseException, phase: _Phase) -> GatewayError:
    if phase.status is not None:  # a status came back; the reply failed after it
        if isinstance(exc, httpx.TimeoutException):
            return _deadline(phase)
        return _error(
            "provider_error",
            "the provider's reply was cut off",
            "response_received",
            phase.status,
        )
    never_left = not phase.sending and isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.PoolTimeout,
            httpx.UnsupportedProtocol,
        ),
    )
    attempt = "not_sent" if never_left else "possibly_sent"
    if isinstance(exc, httpx.TimeoutException):
        return _error(
            "provider_timeout",
            "the provider did not answer within the deadline",
            attempt,
        )
    return _error(
        "provider_unreachable",
        "the provider could not be reached" if never_left else _MAY_HAVE_LEFT,
        attempt,
    )


async def exchange(outbound: Outbound, *, timeout: float, limit: int) -> Reply:
    """Send the request once and return the provider's status and bounded body.

    ``timeout`` is the deadline, in seconds, for the whole attempt. Raises
    ``GatewayError`` for every way the exchange can fail; cancellation propagates as
    ``AttemptCancelled`` after the connection has been closed.
    """
    phase = _Phase()
    try:
        return await asyncio.wait_for(
            _attempt(outbound, timeout, limit, phase), timeout=timeout
        )
    except asyncio.TimeoutError:
        raise _deadline(phase) from None
    except asyncio.CancelledError:
        raise _cancelled(phase) from None
    except GatewayError:
        raise
    except httpx.HTTPError as exc:
        raise _failure(exc, phase) from None
    except Exception as exc:  # unknown: assume the request may have left
        logger.warning("gateway transport failed: %s", describe_error(exc))
        raise _error(
            "provider_unreachable",
            _MAY_HAVE_LEFT,
            "possibly_sent" if phase.status is None else "response_received",
            phase.status,
        ) from None
