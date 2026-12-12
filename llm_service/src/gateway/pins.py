"""Signed, self-contained pins (spec 022 FR-003, FR-004, FR-006, FR-007, FR-029,
FR-049, FR-054).

A pin is ``fp1.<payload>.<signature>``: the payload is compact JSON, the signature
an HMAC-SHA256 over ``fp1.<payload>`` with the signing key. It is signed, not
encrypted, so its holder can read it. It holds the connection name, a keyed
fingerprint, the resolved model route, the fixed settings, the per-call bounds, the
identifier of the approval it was issued under, and an expiry. It holds no
credential and no readable address.

``verify`` checks, in order: size and shape, signature, expiry, the routing
fingerprint, then the approval. Each failure is a distinct, machine-readable error
and nothing is sent anywhere.
"""

from __future__ import annotations

import base64
import binascii
import dataclasses
import hashlib
import hmac
import json
import logging
import math
import secrets
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

from src.core import provider_capture
from src.gateway import connections, credentials, limits, prices, settings as store
from src.gateway.errors import GatewayError

logger = logging.getLogger(__name__)

PREFIX = "fp1"
REASONING_VALUES = ("default", "off")


@dataclass(frozen=True)
class PinClaims:
    pin_id: str
    issued_at: int
    expires_at: int
    identity_kind: str
    name: str
    route: str
    provider: str
    kind: str
    fingerprint: str
    approval_id: str
    settings: Dict[str, Any]
    max_output_tokens: int
    timeout_seconds: float
    max_request_bytes: int
    run_seconds: int
    # The administrator's pricing assumption the pin was issued with (slice 5), or
    # None when no money will be enforced. Fixed at issue; never read at a call.
    price: Optional[prices.PinPrice] = None

    @property
    def context_window(self) -> Optional[int]:
        return self.settings.get("context_window")


@dataclass(frozen=True)
class IssuedPin:
    token: str
    claims: PinClaims


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str, key: bytes) -> bytes:
    return hmac.new(key, f"{PREFIX}.{body}".encode("ascii"), hashlib.sha256).digest()


def _key() -> bytes:
    key = credentials.signing_key()
    if key is None:
        raise GatewayError.of(
            "gateway_unavailable", "the gateway's signing key is not available"
        )
    return key


def _current_settings() -> Dict[str, Any]:
    try:
        return store.load()
    except store.SettingsUnreadable as exc:
        raise GatewayError.of(
            "gateway_unavailable", "the gateway settings cannot be read"
        ) from exc


def _number(value: Any) -> bool:
    """A real, finite number. NaN and the infinities are not numbers here: they
    pass every ordered comparison the wrong way. An integer of any size is finite,
    and ``math.isfinite`` would overflow on a huge one, so integers are decided
    first; the bounds checks then refuse the ones that are out of range."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _bad(message: str, field: str) -> GatewayError:
    return GatewayError.of("invalid_request", message, field=field)


def _over(field: str, limit: int) -> GatewayError:
    return GatewayError.of(
        "over_ceiling", "is above the gateway's ceiling", field=field, limit=limit
    )


def _check_bounds(
    ceilings: Dict[str, int],
    run_seconds: Any,
    max_output_tokens: Any,
    timeout_seconds: Any,
) -> tuple[int, int, float]:
    if not _whole(run_seconds) or run_seconds <= 0:
        raise _bad("must be a positive whole number", "run_seconds")
    if run_seconds > ceilings["run_seconds"]:
        raise _over("run_seconds", ceilings["run_seconds"])

    output = (
        ceilings["max_output_tokens"]
        if max_output_tokens is None
        else max_output_tokens
    )
    if not _whole(output) or output <= 0:
        raise _bad("must be a positive whole number", "max_output_tokens")
    if output > ceilings["max_output_tokens"]:
        raise _over("max_output_tokens", ceilings["max_output_tokens"])

    timeout = (
        ceilings["timeout_seconds"] if timeout_seconds is None else timeout_seconds
    )
    if not _number(timeout) or timeout <= 0:
        raise _bad("must be a positive number", "timeout_seconds")
    if timeout > ceilings["timeout_seconds"]:
        raise _over("timeout_seconds", ceilings["timeout_seconds"])
    return run_seconds, output, timeout


def _check_temperature(value: Any, field: str, kind: str, ceilings: Dict[str, int]):
    if not _number(value) or not 0 <= value <= 2:
        raise _bad("must be a number from 0 to 2", field)


def _check_top_p(value: Any, field: str, kind: str, ceilings: Dict[str, int]):
    if not _number(value) or not 0 < value <= 1:
        raise _bad("must be a number above 0 and at most 1", field)


def _check_seed(value: Any, field: str, kind: str, ceilings: Dict[str, int]):
    if not _whole(value) or abs(value) >= 2**63:
        raise _bad("must be a whole number", field)


def _check_reasoning(value: Any, field: str, kind: str, ceilings: Dict[str, int]):
    if not isinstance(value, str):
        raise _bad("must be text", field)
    if value not in REASONING_VALUES:
        raise GatewayError.of(
            "unsupported_setting",
            "only 'default' and 'off' are supported",
            field=field,
        )
    if value == "off" and kind != "ollama":
        raise GatewayError.of(
            "unsupported_setting", "'off' is only supported for Ollama", field=field
        )


def _check_context_window(value: Any, field: str, kind: str, ceilings: Dict[str, int]):
    if not _whole(value) or value <= 0:
        raise _bad("must be a positive whole number", field)
    if kind != "ollama":
        raise GatewayError.of(
            "unsupported_setting", "is only supported for Ollama", field=field
        )
    if value > ceilings["context_window"]:
        raise _over(field, ceilings["context_window"])


_SETTING_CHECKS = {
    "temperature": _check_temperature,
    "top_p": _check_top_p,
    "seed": _check_seed,
    "reasoning": _check_reasoning,
    "context_window": _check_context_window,
}


# Settings a route cannot apply. Accepting one would drop it silently, which
# FR-014 forbids. Anthropic's Messages API has no seed parameter.
NOT_SUPPORTED_BY_PROVIDER = {"anthropic": ("seed",)}


def _check_settings(
    given: Any, kind: str, provider: str, ceilings: Dict[str, int]
) -> Dict[str, Any]:
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise _bad("must be an object", "settings")
    checked: Dict[str, Any] = {}
    for name in sorted(given):
        field = f"settings.{name}"
        if name not in _SETTING_CHECKS:
            raise _bad("is not a setting the gateway accepts", field)
        if name in NOT_SUPPORTED_BY_PROVIDER.get(provider, ()):
            raise GatewayError.of(
                "unsupported_setting",
                f"is not supported for {provider}",
                field=field,
            )
        _SETTING_CHECKS[name](given[name], field, kind, ceilings)
        checked[name] = given[name]
    return checked


def _check_names(connection: connections.Connection) -> None:
    for text, longest in (
        (connection.name, limits.MAX_NAME_LENGTH),
        (connection.route, limits.MAX_ROUTE_LENGTH),
    ):
        if len(text) > longest or not text.isascii() or not text.isprintable():
            raise _bad(
                "the connection or model name is too long or not plain text", "model"
            )


def issue(
    model: object,
    *,
    run_seconds: object,
    settings: object = None,
    max_output_tokens: object = None,
    timeout_seconds: object = None,
    price_currency: object = None,
    now: Optional[float] = None,
) -> IssuedPin:
    """Resolve a model once and return a signed pin for it."""
    if not isinstance(model, str) or not model:
        raise _bad("must be the name of a model", "model")
    data = _current_settings()
    connection = connections.resolve(model)
    _check_names(connection)
    approval = connections.approval_for(connection, data)
    if approval is None:
        raise GatewayError.of(
            "connection_not_approved", "this connection is not approved for the gateway"
        )
    ceilings = data["ceilings"]
    run, output, timeout = _check_bounds(
        ceilings, run_seconds, max_output_tokens, timeout_seconds
    )
    fixed = _check_settings(settings, connection.kind, connection.provider, ceilings)

    issued_at = int(time.time() if now is None else now)
    expires_at = issued_at + run + limits.PIN_MARGIN_SECONDS
    fingerprint = connections.fingerprint_of(connection)
    price = None
    if price_currency is not None:
        price = prices.price_for_pin(
            data, connection, fingerprint, price_currency, expires_at
        )
    claims = PinClaims(
        pin_id=secrets.token_urlsafe(12),
        issued_at=issued_at,
        expires_at=expires_at,
        identity_kind=connection.identity_kind,
        name=connection.name,
        route=connection.route,
        provider=connection.provider,
        kind=connection.kind,
        fingerprint=fingerprint,
        approval_id=approval,
        settings=fixed,
        max_output_tokens=output,
        timeout_seconds=timeout,
        max_request_bytes=ceilings["max_request_bytes"],
        run_seconds=run,
        price=price,
    )
    payload = {
        "v": 1,
        "id": claims.pin_id,
        "iat": claims.issued_at,
        "exp": claims.expires_at,
        "ik": claims.identity_kind,
        "n": claims.name,
        "r": claims.route,
        "pv": claims.provider,
        "k": claims.kind,
        "fp": claims.fingerprint,
        "ap": claims.approval_id,
        "st": claims.settings,
        "mo": claims.max_output_tokens,
        "to": claims.timeout_seconds,
        "mr": claims.max_request_bytes,
        "rs": claims.run_seconds,
    }
    if price is not None:
        payload["pr"] = price.to_claim()
    body = _b64(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    token = f"{PREFIX}.{body}.{_b64(_sign(body, _key()))}"
    if len(token) > limits.MAX_PIN_BYTES:
        raise _bad("the pin would be too large", "model")
    logger.info(
        "gateway pin issued pin_id=%s model=%s",
        claims.pin_id,
        provider_capture.scrub_secrets(claims.route),
    )
    return IssuedPin(token=token, claims=claims)


def _invalid() -> GatewayError:
    return GatewayError.of("pin_invalid", "the pin is not valid")


def _decode(token: object) -> PinClaims:
    if (
        not isinstance(token, str)
        or len(token) > limits.MAX_PIN_BYTES
        or not token.isascii()
    ):
        raise _invalid()
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise _invalid()
    try:
        signature = _unb64(parts[2])
    except (binascii.Error, ValueError) as exc:
        raise _invalid() from exc
    if not hmac.compare_digest(signature, _sign(parts[1], _key())):
        raise _invalid()
    try:
        payload = json.loads(_unb64(parts[1]))
        if payload["v"] != 1:
            raise ValueError("version")
        claims = PinClaims(
            pin_id=str(payload["id"]),
            issued_at=int(payload["iat"]),
            expires_at=int(payload["exp"]),
            identity_kind=str(payload["ik"]),
            name=str(payload["n"]),
            route=str(payload["r"]),
            provider=str(payload["pv"]),
            kind=str(payload["k"]),
            fingerprint=str(payload["fp"]),
            approval_id=str(payload["ap"]),
            settings=dict(payload["st"]),
            max_output_tokens=int(payload["mo"]),
            timeout_seconds=payload["to"],
            max_request_bytes=int(payload["mr"]),
            run_seconds=int(payload["rs"]),
        )
        if "pr" in payload:
            # The claim is held to its invariants, not only its types: validity
            # that covers the pin's own expiry, and the provider's rules.
            claims = dataclasses.replace(
                claims,
                price=prices.claim_from(
                    payload["pr"],
                    claims.provider,
                    claims.route,
                    claims.issued_at,
                    claims.expires_at,
                ),
            )
    except (KeyError, TypeError, ValueError, binascii.Error) as exc:
        raise _invalid() from exc
    if claims.identity_kind not in connections.IDENTITY_KINDS:
        raise _invalid()
    return claims


@dataclass(frozen=True)
class VerifiedPin:
    claims: PinClaims
    # The connection snapshot the checks were made against. A transport must send
    # to this object's address with this object's credentials and headers, and must
    # not resolve the connection again after verification (slice 2 requirement).
    connection: connections.Connection


def verify_connection(token: object, *, now: Optional[float] = None) -> VerifiedPin:
    """Check a pin and return its claims with the connection snapshot it was
    checked against, or raise the error that says why it cannot be used. The
    registry is read once."""
    claims = _decode(token)
    if (time.time() if now is None else now) >= claims.expires_at:
        raise GatewayError.of("pin_expired", "the pin has expired")
    connection: Optional[connections.Connection] = None
    try:
        connection = connections.current(claims.identity_kind, claims.name)
        unchanged = hmac.compare_digest(
            claims.fingerprint, connections.fingerprint_of(connection)
        )
    except GatewayError as exc:
        if exc.code == "gateway_unavailable":
            raise
        unchanged = False  # the connection no longer exists or is unusable
    if connection is None or not unchanged:
        raise GatewayError.of(
            "pin_connection_changed", "the connection was reconfigured"
        )
    approval = connections.approval_for(connection, _current_settings(), claims.route)
    if approval is None or approval != claims.approval_id:
        raise GatewayError.of(
            "connection_not_approved", "this connection is no longer approved"
        )
    return VerifiedPin(claims=claims, connection=connection)


def authorize_dispatch(
    token: object, verified: VerifiedPin, *, now: Optional[float] = None
) -> None:
    """The last check before a request leaves for the provider, or the error that
    says why it must not.

    ``verify_connection`` ran first, so that an authenticated caller's body size
    could be enforced; the body then took time to arrive. This repeats what can
    change in that time: the signature against the signing key as it is now (an
    administrator's revocation replaces it), the expiry, and the approval as it
    stands in the settings now (a withdrawal or a lowered ceiling).

    It does not read the registry or resolve the model again. The routing the
    request is built from is the snapshot that was fingerprinted and checked, and
    stays so: re-reading could only make the request and its authorization
    describe different connections. Approval is judged against that same snapshot.
    Synchronous, so nothing can change between this check and the hand-over to the
    transport.
    """
    claims = _decode(token)  # signature, against the current key
    if claims != verified.claims:
        raise _invalid()
    if (time.time() if now is None else now) >= claims.expires_at:
        raise GatewayError.of("pin_expired", "the pin has expired")
    approval = connections.approval_for(
        verified.connection, _current_settings(), claims.route
    )
    if approval is None or approval != claims.approval_id:
        raise GatewayError.of(
            "connection_not_approved", "this connection is no longer approved"
        )


def verify(token: object, *, now: Optional[float] = None) -> PinClaims:
    """Return the pin's claims, or raise the error that says why it cannot be used."""
    return verify_connection(token, now=now).claims
