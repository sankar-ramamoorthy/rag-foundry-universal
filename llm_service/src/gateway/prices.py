"""Declared prices (spec 022 slice 5; FR-034 to FR-039, FR-056, FR-057).

A declaration is an administrator's pricing assumption for one connection and model
route: two exact decimal rates per 1,000,000 tokens, one currency and a time until
which the assumption holds. It is not a provider quote and not a guaranteed bound.
The gateway only holds it, checks it when a pin is requested and states it in the
pin. It computes no cost, keeps no total and never reads the model library's price
table; the calling runtime owns every budget.

One validator (``check_entry``) serves both entrances, an administrator's input and
the settings file on every read, so the two cannot drift apart. A stored declaration
that breaks a rule makes the settings unreadable and the gateway refuses service; it
never falls back to "no prices". An expired declaration is valid, not malformed.

Times are whole UTC seconds in the form ``YYYY-MM-DDTHH:MM:SSZ``; the stored text,
the epoch in a signed claim and the text in a reply convert exactly into one another.
"""

from __future__ import annotations

import calendar
import hmac
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from src.gateway import connections, limits
from src.gateway.errors import GatewayError

# The recognized currencies: ISO 4217 "List One" from its maintenance agency, SIX
# Financial Information, as published on 2026-09-17 (``list-one.xml``, SHA-256
# 33139b438657d1cee116ba737807ea71d19d6de4b90f799a09c56f0cc6a1b0ff), fetched
# 2026-12-11. It holds 178 distinct codes. 23 are not currencies a rate can be quoted
# in and are excluded: fund and indexed units, precious metals, the test and "no
# currency" codes, and units of account and composite units. 155 remain. There is no
# runtime lookup and no conversion.
SOURCE = "ISO 4217 List One, SIX Financial Information"
EFFECTIVE = "2026-09-17"

CURRENCIES = frozenset(
    """
        AED AFN ALL AMD AOA ARS AUD AWG AZN BAM BBD BDT BHD BIF BMD BND BOB
        BRL BSD BTN BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF
        DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
        HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF
        KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT
        MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN
        PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP
        SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS
        UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR
        ZMW ZWG
    """.split()
)

EXCLUDED = frozenset(
    """
        BOV CHE CHW CLF COU MXV USN UYI UYW XAD XAG XAU XBA XBB XBC XBD XDR
        XPD XPT XSU XTS XUA XXX
    """.split()
)

MAX_DECLARATIONS = 256
MAX_LIFETIME_SECONDS = 400 * 24 * 3600  # a declaration is not a permanent price
OPENROUTER = "openrouter"

_RATE = re.compile(r"(0|[1-9][0-9]{0,8})(\.[0-9]{1,6})?")
_TIME = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z"
)
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_LAST_UTC_SECOND = calendar.timegm(datetime.max.timetuple())

STORED_FIELDS = (
    "kind",
    "name",
    "route",
    "provider",
    "fingerprint",
    "currency",
    "input_per_million",
    "output_per_million",
    "declared_at",
    "valid_until",
)
REQUEST_FIELDS = (
    "model",
    "currency",
    "input_per_million",
    "output_per_million",
    "valid_until",
)
STATUSES = ("unresolvable", "not_approved", "connection_changed", "expired", "in_force")


class PriceError(ValueError):
    """A rule a declaration breaks, with the field it concerns (relative to the
    entry; empty for the entry as a whole)."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field
        self.message = message


# ------------------------------------------------------------------- times


def parse_time(text: Any) -> int:
    """Whole UTC seconds since the epoch from ``YYYY-MM-DDTHH:MM:SSZ``, exactly
    that form: no offset, no fraction, no date-only, no impossible date."""
    match = _TIME.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise ValueError("not a UTC time in the form YYYY-MM-DDTHH:MM:SSZ")
    try:
        moment = datetime(*(int(part) for part in match.groups()), tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("not a real date and time") from exc
    epoch = calendar.timegm(moment.utctimetuple())
    if epoch <= 0:
        raise ValueError("before the year 1970")
    return epoch


def format_time(epoch: int) -> str:
    return (_EPOCH + timedelta(seconds=epoch)).strftime("%Y-%m-%dT%H:%M:%SZ")


# -------------------------------------------------------------- the rules


def zero_allowed(provider: str, route: str) -> bool:
    """A zero rate is the administrator saying there is no per-token charge. It is
    accepted for native Ollama only (local or remote, whatever the identity kind)
    and not for an Ollama cloud model, which stays deferred."""
    return provider == "ollama" and not connections.has_cloud_tag(route)


def check_currency(value: Any) -> str:
    if not isinstance(value, str) or value not in CURRENCIES:
        raise PriceError("currency", "must be a recognized uppercase ISO 4217 code")
    return value


def check_rate(value: Any, field: str, provider: str, route: str) -> str:
    if not isinstance(value, str) or _RATE.fullmatch(value) is None:
        raise PriceError(
            field,
            "must be a decimal string of plain digits, at most nine before and six "
            "after the point",
        )
    if Decimal(value) == 0 and not zero_allowed(provider, route):
        raise PriceError(field, "a zero rate is only accepted for native Ollama")
    return value


def _printable(value: Any, longest: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= longest
        and value.isascii()
        and value.isprintable()
    )


def key_of(entry: Dict[str, Any]) -> Tuple[str, str, str]:
    return (entry["kind"], entry["name"], entry["route"])


def check_entry(entry: Any) -> None:
    """Every rule a stored declaration obeys, structural and semantic. Time-dependent
    rules (``valid_until`` still ahead) belong to the administrator's input alone: a
    stored declaration that has expired is valid."""
    if not isinstance(entry, dict) or set(entry) != set(STORED_FIELDS):
        raise PriceError("", "must have exactly the fields of a declaration")
    if entry["kind"] not in connections.IDENTITY_KINDS:
        raise PriceError("kind", "must be alias, endpoint or provider")
    if not _printable(entry["name"], limits.MAX_NAME_LENGTH):
        raise PriceError("name", "must be plain printable text")
    if not _printable(entry["route"], limits.MAX_ROUTE_LENGTH):
        raise PriceError("route", "must be plain printable text")
    provider = entry["provider"]
    if provider not in connections.SUPPORTED_PROVIDERS:
        raise PriceError("provider", "is not a supported provider")
    if provider == OPENROUTER:
        raise PriceError(
            "provider",
            "price declarations are not supported for this provider in this version",
        )
    fingerprint = entry["fingerprint"]
    if not isinstance(fingerprint, str) or _FINGERPRINT.fullmatch(fingerprint) is None:
        raise PriceError("fingerprint", "must be a keyed fingerprint")
    check_currency(entry["currency"])
    for field in ("input_per_million", "output_per_million"):
        check_rate(entry[field], field, provider, entry["route"])
    _check_lifetime(entry)


def _stored_time(entry: Dict[str, Any], field: str) -> int:
    try:
        return parse_time(entry[field])
    except ValueError as exc:
        raise PriceError(field, str(exc)) from exc


def _check_lifetime(entry: Dict[str, Any]) -> None:
    declared = _stored_time(entry, "declared_at")
    until = _stored_time(entry, "valid_until")
    if not declared < until:
        raise PriceError("valid_until", "must be later than the time declared")
    if until - declared > MAX_LIFETIME_SECONDS:
        raise PriceError("valid_until", "is more than 400 days after the declaration")


def check_list(items: Any) -> List[Dict[str, Any]]:
    """The stored list as a whole: a list, within its bound, each entry valid, keys
    unique. Raises ``PriceError`` naming the entry."""
    if not isinstance(items, list):
        raise PriceError("", "must be a list")
    if len(items) > MAX_DECLARATIONS:
        raise PriceError("", "holds more declarations than the limit")
    seen = set()
    for index, entry in enumerate(items):
        try:
            check_entry(entry)
        except PriceError as exc:
            raise PriceError(f"[{index}].{exc.field}".rstrip("."), exc.message) from exc
        key = key_of(entry)
        if key in seen:
            raise PriceError(f"[{index}]", "repeats another declaration's key")
        seen.add(key)
    return [dict(entry) for entry in items]


# ----------------------------------------------- the administrator's update


def _bad(message: str, field: str) -> GatewayError:
    return GatewayError.of("invalid_request", message, field=field)


def _as_list(value: Any, field: str) -> List[Any]:
    if not isinstance(value, list):
        raise _bad("must be a list", field)
    return value


def _resolve(model: Any, field: str, registry: Any) -> connections.Connection:
    if not isinstance(model, str) or not model:
        raise _bad("must be the name of a model", field)
    try:
        return connections.resolve(model, registry)
    except GatewayError as exc:
        if exc.code == "gateway_unavailable":
            raise
        raise _bad("is not a model this service can price", field) from exc


def _withdrawal_key(item: Any, field: str, registry: Any) -> Tuple[str, str, str]:
    if isinstance(item, dict) and set(item) == {"model"}:
        connection = _resolve(item["model"], f"{field}.model", registry)
        return (connection.identity_kind, connection.name, connection.route)
    if isinstance(item, dict) and set(item) == {"kind", "name", "route"}:
        if (
            item["kind"] not in connections.IDENTITY_KINDS
            or not isinstance(item["name"], str)
            or not isinstance(item["route"], str)
        ):
            raise _bad("is not the identity of a declaration", field)
        return (item["kind"], item["name"], item["route"])
    raise _bad("needs a model, or a kind, a name and a route", field)


def _declaration(
    item: Any, field: str, data: Dict[str, Any], registry: Any, now: int
) -> Dict[str, Any]:
    if not isinstance(item, dict):
        raise _bad("must be an object", field)
    for name in item:
        if name not in REQUEST_FIELDS:
            raise _bad("is not a field of a price declaration", f"{field}.{name}")
    for name in REQUEST_FIELDS:
        if name not in item:
            raise _bad("is required", f"{field}.{name}")
    connection = _resolve(item["model"], f"{field}.model", registry)
    # Against the settings the whole update would produce, so an approval made
    # (or withdrawn) in the same update decides it.
    if connections.approval_for(connection, data) is None:
        raise _bad("is not approved for the gateway", f"{field}.model")
    entry = {
        "kind": connection.identity_kind,
        "name": connection.name,
        "route": connection.route,
        "provider": connection.provider,
        "fingerprint": connections.fingerprint_of(connection),
        "currency": item["currency"],
        "input_per_million": item["input_per_million"],
        "output_per_million": item["output_per_million"],
        "declared_at": format_time(now),
        "valid_until": item["valid_until"],
    }
    try:
        until = parse_time(item["valid_until"])
    except ValueError as exc:
        raise _bad(str(exc), f"{field}.valid_until") from exc
    if until <= now:
        raise _bad("must be later than now", f"{field}.valid_until")
    try:
        check_entry(entry)
    except PriceError as exc:
        where = {
            "provider": "model",
            "route": "model",
            "name": "model",
            "kind": "model",
        }
        name = where.get(exc.field, exc.field)
        raise _bad(exc.message, f"{field}.{name}" if name else field) from exc
    return entry


def _withdraw_all(
    items: List[Any], held: Dict[Tuple[str, str, str], Dict[str, Any]], registry: Any
) -> set:
    withdrawn: set = set()
    for position, item in enumerate(items):
        field = f"prices.withdraw[{position}]"
        key = _withdrawal_key(item, field, registry)
        if key in withdrawn:
            raise _bad("names a declaration already withdrawn in this update", field)
        if key not in held:
            raise _bad("is not a declared price", field)
        withdrawn.add(key)
        del held[key]
    return withdrawn


def _declare_all(
    items: List[Any],
    held: Dict[Tuple[str, str, str], Dict[str, Any]],
    withdrawn: set,
    data: Dict[str, Any],
    registry: Any,
    now: int,
) -> None:
    declared: set = set()
    for position, item in enumerate(items):
        field = f"prices.declare[{position}]"
        entry = _declaration(item, field, data, registry, now)
        key = key_of(entry)
        if key in declared:
            raise _bad("is declared twice in this update", field)
        if key in withdrawn:
            raise _bad("is also withdrawn in this update", field)
        declared.add(key)
        held[key] = entry


def apply_update(data: Dict[str, Any], body: Any, registry: Any, now: int) -> None:
    """Withdraw, then declare, against ``data`` (the settings the whole update is
    producing). Raises before anything is stored."""
    if not isinstance(body, dict):
        raise _bad("must be an object", "prices")
    for name in body:
        if name not in ("declare", "withdraw"):
            raise _bad("is not a price setting", f"prices.{name}")
    withdraw = _as_list(body.get("withdraw", []), "prices.withdraw")
    declare = _as_list(body.get("declare", []), "prices.declare")
    held: Dict[Tuple[str, str, str], Dict[str, Any]] = {
        key_of(e): e for e in data["prices"]
    }
    withdrawn = _withdraw_all(withdraw, held, registry)
    _declare_all(declare, held, withdrawn, data, registry, now)
    if len(held) > MAX_DECLARATIONS:
        raise _bad("would hold more declarations than the limit", "prices.declare")
    data["prices"] = list(held.values())


# ---------------------------------------------------------------- the view


def status_of(
    entry: Dict[str, Any], data: Dict[str, Any], registry: Any, now: int
) -> str:
    """The first of ``STATUSES`` that applies."""
    try:
        connection = connections.current(entry["kind"], entry["name"], registry)
    except GatewayError as exc:
        if exc.code == "gateway_unavailable":
            raise
        return "unresolvable"
    if connections.approval_for(connection, data, entry["route"]) is None:
        return "not_approved"
    repointed = entry["kind"] == "alias" and connection.route != entry["route"]
    if repointed or not hmac.compare_digest(
        entry["fingerprint"], connections.fingerprint_of(connection)
    ):
        return "connection_changed"
    if now >= parse_time(entry["valid_until"]):
        return "expired"
    return "in_force"


def view(data: Dict[str, Any], registry: Any, now: int) -> List[Dict[str, Any]]:
    shown = []
    for entry in data["prices"]:
        item = {k: entry[k] for k in STORED_FIELDS if k not in ("fingerprint",)}
        item["status"] = status_of(entry, data, registry, now)
        shown.append(item)
    return shown


# ----------------------------------------------------------------- the pin


@dataclass(frozen=True)
class PinPrice:
    """The assumption a pin was issued with, fixed in it."""

    currency: str
    input_per_million: str
    output_per_million: str
    valid_until: int  # UTC epoch seconds

    def to_claim(self) -> Dict[str, Any]:
        return {
            "c": self.currency,
            "i": self.input_per_million,
            "o": self.output_per_million,
            "u": self.valid_until,
        }

    def reply(self) -> Dict[str, str]:
        return {
            "currency": self.currency,
            "input_per_million": self.input_per_million,
            "output_per_million": self.output_per_million,
            "valid_until": format_time(self.valid_until),
        }


def claim_from(
    raw: Any, provider: str, route: str, issued_at: int, expires_at: int
) -> PinPrice:
    """A signed claim's price, held to its invariants and not only its types.
    Raises ``ValueError`` when any is broken."""
    try:
        if not isinstance(raw, dict) or set(raw) != {"c", "i", "o", "u"}:
            raise PriceError("", "has the wrong members")
        if provider == OPENROUTER or provider not in connections.SUPPORTED_PROVIDERS:
            raise PriceError("", "is not allowed for this provider")
        until = raw["u"]
        if isinstance(until, bool) or not isinstance(until, int):
            raise PriceError("u", "must be a whole number of seconds")
        if until < expires_at:
            raise PriceError("u", "does not cover the pin")
        if until > issued_at + MAX_LIFETIME_SECONDS:
            raise PriceError("u", "exceeds the maximum price lifetime")
        if not 0 < until <= _LAST_UTC_SECOND:
            raise PriceError("u", "is outside the supported UTC range")
        return PinPrice(
            currency=check_currency(raw["c"]),
            input_per_million=check_rate(raw["i"], "i", provider, route),
            output_per_million=check_rate(raw["o"], "o", provider, route),
            valid_until=until,
        )
    except PriceError as exc:
        raise ValueError(exc.message) from exc


def price_for_pin(
    data: Dict[str, Any],
    connection: connections.Connection,
    fingerprint: str,
    currency: Any,
    expires_at: int,
) -> PinPrice:
    """The price a pin for this connection may carry, or the 422 that says why not.
    Checked in order: the code, the declaration (bound to the connection's current
    routing fingerprint), the currency, then that the declaration outlasts the pin.
    A missing declaration is never a zero price."""
    if not isinstance(currency, str) or currency not in CURRENCIES:
        raise GatewayError.of(
            "invalid_request",
            "must be a recognized uppercase ISO 4217 code",
            field="price_currency",
        )
    entry = next(
        (
            e
            for e in data["prices"]
            if key_of(e)
            == (connection.identity_kind, connection.name, connection.route)
            and e["provider"] == connection.provider
            and connection.provider != OPENROUTER
            and hmac.compare_digest(e["fingerprint"], fingerprint)
        ),
        None,
    )
    if entry is None:
        raise GatewayError.of(
            "price_not_declared",
            "no price is declared for this connection and model",
            field="price_currency",
        )
    if entry["currency"] != currency:
        raise GatewayError.of(
            "price_currency_mismatch",
            "the declared price is in another currency",
            field="price_currency",
        )
    until = parse_time(entry["valid_until"])
    if until < expires_at:
        raise GatewayError.of(
            "price_expires_too_soon",
            "the declared price ends before this pin would",
            field="price_currency",
        )
    return PinPrice(
        currency=entry["currency"],
        input_per_million=entry["input_per_million"],
        output_per_million=entry["output_per_million"],
        valid_until=until,
    )
