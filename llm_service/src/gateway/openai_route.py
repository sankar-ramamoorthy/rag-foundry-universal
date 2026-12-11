"""The OpenAI-compatible route: the provider request and the provider reply
(spec 022, slice 2).

Only the ``openai`` provider with a custom address is served here. The request is
built from two things and nothing else: the pin's claims and the connection
snapshot that ``pins.verify_connection`` checked. The registry is never read
again, so what is sent is what was verified:

* the model is the pinned route's model (``claims.route``), never the snapshot's
  own route, which for an endpoint is a probe model, and never the model an alias
  points to now;
* the address, the headers and the account selectors come from the snapshot's
  routing inputs, and their fingerprint is compared with the pin's immediately
  before the request is returned, so a transport cannot add, drop or change one;
* each pinned setting is applied or the call is refused; none is dropped.

Credentials (the API key, header values the registry classes as credentials, a user
and password in the address) are looked up from the snapshot and the environment's
own key variable; they never enter an error message.

The provider's reply is read from its raw JSON (FR-015, FR-016, FR-033): usage and
finish reason are the provider's own words, mapped by fixed tables, and a field
that is missing or unusable is null, never a guess. Whatever the provider sent that
the gateway does not understand becomes a controlled error that repeats none of it
(FR-022, FR-046).
"""

from __future__ import annotations

import base64
import copy
import hmac
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit, urlunsplit

from src.gateway import body as bodies
from src.gateway import connections, profiles
from src.gateway.completion_request import CompletionRequest, copy_objects
from src.gateway.errors import GatewayError
from src.gateway.pins import VerifiedPin
from src.gateway.transport import Outbound, Reply

# The OpenAI route's own facts come from its profile; the other OpenAI-compatible
# routes pass theirs to `build` and `interpret`.
PROVIDER = profiles.OPENAI.provider
COMPLETIONS_PATH = profiles.OPENAI.path
KEY_VARIABLE = profiles.OPENAI.key_variable
USER_AGENT = "foundry-gateway"

# Headers the transport owns. A registry entry cannot set them: sending two, or one
# the transport must control, would make the request differ from the plan.
RESERVED_HEADERS = frozenset(
    {
        "accept",
        "accept-encoding",
        "connection",
        "content-length",
        "content-type",
        "expect",
        "host",
        "keep-alive",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)

# Environment variable -> header. The first listed variable that is set wins.
ORGANIZATION_VARIABLES = ("OPENAI_ORGANIZATION", "OPENAI_ORG_ID")
PROJECT_VARIABLES = ("OPENAI_PROJECT_ID",)
ORGANIZATION_HEADER = "OpenAI-Organization"
PROJECT_HEADER = "OpenAI-Project"

# Settings the route applies as request fields. `reasoning: default` is applied by
# sending nothing.
APPLIED_SETTINGS = profiles.OPENAI.applied_settings

_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_HEADER_VALUE = re.compile(r"[\t\x20-\x7e]*")

# A reply is bounded by the output bound: room for reasoning text, usage and
# framing, plus a generous allowance per token for JSON escaping.
RESPONSE_BASE_BYTES = 256 * 1024
RESPONSE_BYTES_PER_TOKEN = 32


def response_limit(max_tokens: int) -> int:
    """The most bytes of reply the gateway will read, decoded, for this call."""
    return RESPONSE_BASE_BYTES + RESPONSE_BYTES_PER_TOKEN * max_tokens


def _not_usable(message: str) -> GatewayError:
    return GatewayError.of("unsupported_provider", message)


def _model_of(route: str) -> str:
    return route.split("/", 1)[1]


def _check_route(verified: VerifiedPin, profile: profiles.Profile) -> str:
    claims, connection = verified.claims, verified.connection
    provider = connections._provider_of(claims.route)  # noqa: SLF001
    if (
        provider != profile.provider
        or claims.provider != profile.provider
        or connection.provider != profile.provider
        or "/" not in claims.route
        or not _model_of(claims.route)
    ):
        raise _not_usable("this route is not available through the gateway yet")
    return _model_of(claims.route)


def _check_unchanged(verified: VerifiedPin, inputs: connections.RoutingInputs) -> None:
    """What will be sent must be what was verified."""
    if not hmac.compare_digest(
        connections.fingerprint_inputs(inputs), verified.claims.fingerprint
    ):
        raise GatewayError.of(
            "pin_connection_changed", "the connection was reconfigured"
        )


def _header_pairs(inputs: connections.RoutingInputs) -> List[Tuple[str, str]]:
    seen: set[str] = set()
    pairs: List[Tuple[str, str]] = []
    for name, value in inputs.headers.items():
        lower = name.lower()
        if (
            not isinstance(name, str)
            or not isinstance(value, str)
            or not _HEADER_NAME.fullmatch(name)
            or not _HEADER_VALUE.fullmatch(value)
            or lower in RESERVED_HEADERS
            or lower in seen
        ):
            raise _not_usable("a header of the connection cannot be sent faithfully")
        seen.add(lower)
        pairs.append((name, value))
    return pairs


def _selector(inputs: connections.RoutingInputs, variables: Tuple[str, ...]):
    for variable in variables:
        if inputs.selectors.get(variable):
            return inputs.selectors[variable]
    return None


def _userinfo(api_base: Optional[str]) -> Optional[Tuple[str, str]]:
    if not api_base:
        return None
    try:
        parts = urlsplit(api_base.strip())
        user, password = parts.username, parts.password
    except ValueError:
        return None
    if user is None and password is None:
        return None
    return unquote(user or ""), unquote(password or "")


def _authorization(
    connection: connections.Connection, profile: profiles.Profile
) -> Optional[str]:
    key = connection.resolved.api_key or os.environ.get(profile.key_variable)
    if key:
        if not isinstance(key, str) or not _HEADER_VALUE.fullmatch(key):
            raise _not_usable("the connection's key cannot be sent as a header")
        return f"Bearer {key}"
    userinfo = _userinfo(connection.resolved.api_base)
    if userinfo is not None:
        pair = f"{userinfo[0]}:{userinfo[1]}".encode("utf-8")
        return "Basic " + base64.b64encode(pair).decode("ascii")
    return None


def _headers(
    verified: VerifiedPin, inputs: connections.RoutingInputs, profile: profiles.Profile
) -> Dict[str, str]:
    headers: Dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "User-Agent": USER_AGENT,
    }
    registry = _header_pairs(inputs)
    taken = {name.lower() for name, _ in registry}
    for name in [n for n in headers if n.lower() in taken]:
        del headers[name]  # the registry's own value for a header it sets
    for name, value in registry:
        headers[name] = value
    for header, variables in (
        (ORGANIZATION_HEADER, ORGANIZATION_VARIABLES),
        (PROJECT_HEADER, PROJECT_VARIABLES),
    ):
        value = _selector(inputs, variables)
        if value is None:
            continue
        if header.lower() in taken or not _HEADER_VALUE.fullmatch(value):
            raise _not_usable("a header of the connection cannot be sent faithfully")
        headers[header] = value
    if "authorization" not in taken:
        authorization = _authorization(verified.connection, profile)
        if authorization is not None:
            headers["Authorization"] = authorization
        elif _hosted(inputs, profile) and profile.key_required_at_default:
            # No key at the provider's own address: it would answer 401 for a
            # configuration the gateway can see is incomplete, so refuse first.
            raise _not_usable("the route needs an API key and none is configured")
    return headers


def _hosted(inputs: connections.RoutingInputs, profile: profiles.Profile) -> bool:
    """True at the provider's own hosted address (a self-hosted one may have no key)."""
    return inputs.address == connections.DEFAULT_ADDRESS.get(profile.provider)


def _url(address: str, profile: profiles.Profile) -> str:
    parts = urlsplit(address)
    path = parts.path.rstrip("/") + profile.path
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def _applied(settings: Dict[str, Any], profile: profiles.Profile) -> Dict[str, Any]:
    """Each pinned setting becomes a request field, or the call is refused."""
    fields: Dict[str, Any] = {}
    for name in sorted(settings):
        value = settings[name]
        if name in profile.applied_settings:
            fields[name] = value
        elif name == "reasoning" and value == "default":
            continue  # the provider's default is what sending nothing asks for
        else:
            raise GatewayError.of(
                "unsupported_setting",
                "is not supported by this route",
                field=f"settings.{name}",
            )
    return fields


def _wire_message(message: Dict[str, Any], profile: profiles.Profile) -> Dict[str, Any]:
    wire = {k: v for k, v in message.items() if k != "continuation"}
    continuation = message.get("continuation") or {}
    if profile.continuation_key in continuation:
        wire[profile.continuation_key] = continuation[profile.continuation_key]
    return wire


def build(
    verified: VerifiedPin,
    request: CompletionRequest,
    profile: profiles.Profile = profiles.OPENAI,
) -> Outbound:
    """The provider request for a verified pin and a validated request."""
    model = _check_route(verified, profile)
    inputs = connections.routing_inputs(verified.connection)
    _check_unchanged(verified, inputs)
    headers = _headers(verified, inputs, profile)
    fields = _applied(verified.claims.settings, profile)

    body: Dict[str, Any] = {
        "model": model,
        "messages": [_wire_message(m, profile) for m in request.messages],
        "max_tokens": request.max_tokens,
        "stream": False,
        **fields,
    }
    if request.tools is not None:
        body["tools"] = request.tools
    if request.tool_choice is not None:
        body["tool_choice"] = request.tool_choice
    if request.response_format is not None:
        body["response_format"] = request.response_format
    for name, fixed in profile.fixed_body.items():
        body[name] = copy.deepcopy(fixed)  # the gateway's own, never the caller's

    return Outbound(
        url=_url(inputs.address, profile),
        headers=headers,
        body=json.dumps(body, separators=(",", ":"), allow_nan=False).encode("ascii"),
        max_tokens=request.max_tokens,
    )


# ------------------------------------------------------------------ the reply

# `finish_reason` as the OpenAI-compatible providers send it (FR-016). Anything not
# listed is unmapped: null here, and kept as it was in `provider_finish_reason`.
FINISH_REASONS = {
    "stop": "stop",
    "length": "length",
    "tool_calls": "tool_calls",
    "function_call": "tool_calls",
    "content_filter": "content_filter",
}

# A count is a whole number the provider could plausibly have billed.
MAX_COUNT = 10**12

_PLAIN_REASON = re.compile(r"[ -~]{1,64}")

# A 400 is an overflow only on these signals (FR-050): the documented error code,
# or the message every compatible server shares ("maximum context length").
OVERFLOW_CODES = profiles.OPENAI.overflow_codes
OVERFLOW_PHRASES = profiles.OPENAI.overflow_phrases


@dataclass(frozen=True)
class Completion:
    """A parsed success reply, before it is put in the gateway's envelope."""

    message: Dict[str, Any]
    finish_reason: Optional[str]
    provider_finish_reason: Optional[str]
    usage: Dict[str, Any]
    continuation: Optional[Dict[str, Any]]
    status: int


def _count(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= MAX_COUNT else None


def _detail(raw: Any, key: str) -> Optional[int]:
    return _count(raw.get(key)) if isinstance(raw, dict) else None


def usage_of(raw: Any) -> Dict[str, Any]:
    """Usage as stated by the provider (FR-015, FR-033). The totals are
    ``prompt_tokens`` (which includes cached tokens) and ``completion_tokens``
    (which includes reasoning tokens); the cache and reasoning counts are a
    breakdown and are never added to them. ``provider`` only when both totals are
    known and any ``total_tokens`` agrees; otherwise ``unknown``, with the counts
    that were stated kept."""
    stated = raw if isinstance(raw, dict) else {}
    given_in = _count(stated.get("prompt_tokens"))
    given_out = _count(stated.get("completion_tokens"))
    known = False
    if given_in is not None and given_out is not None:
        known = True
        if stated.get("total_tokens") is not None:
            known = _count(stated["total_tokens"]) == given_in + given_out
    return {
        "source": "provider" if known else "unknown",
        "input_tokens": given_in,
        "output_tokens": given_out,
        "cache_read_tokens": _detail(
            stated.get("prompt_tokens_details"), "cached_tokens"
        ),
        "cache_write_tokens": None,
        "reasoning_tokens": _detail(
            stated.get("completion_tokens_details"), "reasoning_tokens"
        ),
    }


def _stated_usage(parsed: Any) -> Optional[Dict[str, Any]]:
    """The usage a reply stated, for an error to carry; None if it stated none."""
    if not isinstance(parsed, dict) or not isinstance(parsed.get("usage"), dict):
        return None
    return _stated(usage_of(parsed["usage"]))


def _stated(usage: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    counts = [v for k, v in usage.items() if k != "source"]
    return usage if any(c is not None for c in counts) else None


def unencodable(status: int, usage: Dict[str, Any]) -> GatewayError:
    """A reply whose text cannot be sent on as UTF-8 JSON, such as an unpaired
    surrogate the provider escaped. The text is neither repaired nor repeated; the
    status and any usage the provider stated are kept."""
    return GatewayError.of(
        "provider_error",
        "the provider's reply contained text that is not valid Unicode",
        provider_attempt="response_received",
        provider_status=status,
        usage=_stated(usage),
    )


def _fail(code: str, message: str, status: int, parsed: Any = None) -> GatewayError:
    return GatewayError.of(
        code,
        message,
        provider_attempt="response_received",
        provider_status=status,
        usage=_stated_usage(parsed),
    )


def _malformed(status: int, parsed: Any = None) -> GatewayError:
    return _fail(
        "provider_error",
        "the provider's reply was not in the expected form",
        status,
        parsed,
    )


def _texts(parsed: Any) -> Tuple[List[str], List[str]]:
    """The error codes and messages a reply states, wherever the common servers
    put them: an ``error`` object, an ``error`` string or the top level."""
    codes: List[str] = []
    messages: List[str] = []
    if not isinstance(parsed, dict):
        return codes, messages
    holders: List[Any] = [parsed]
    if isinstance(parsed.get("error"), dict):
        holders.append(parsed["error"])
    elif isinstance(parsed.get("error"), str):
        messages.append(parsed["error"])
    for holder in holders:
        if isinstance(holder.get("code"), str):
            codes.append(holder["code"])
        if isinstance(holder.get("message"), str):
            messages.append(holder["message"])
    return codes, messages


def _overflow(parsed: Any, profile: profiles.Profile) -> bool:
    codes, messages = _texts(parsed)
    return any(code in profile.overflow_codes for code in codes) or any(
        phrase in message.lower()
        for message in messages
        for phrase in profile.overflow_phrases
    )


def _status_error_for(status: int, parsed: Any, overflow: bool, fail) -> GatewayError:
    """The controlled error for a non-success status. ``overflow`` is the route's
    own judgment of whether a 400 is a context overflow; ``fail`` builds the error
    with the route's own reading of the usage a reply states."""
    if 300 <= status < 400:
        return fail(
            "provider_error",
            "the provider answered with a redirect, which the gateway does not follow",
            status,
        )
    if status == 400 and overflow:
        return fail(
            "context_exceeded",
            "the request does not fit the model's context window",
            status,
            parsed,
        )
    return fail(
        "provider_error", "the provider answered with an error status", status, parsed
    )


def _status_error(status: int, parsed: Any, profile: profiles.Profile) -> GatewayError:
    return _status_error_for(status, parsed, _overflow(parsed, profile), _fail)


def _tool_call(call: Any, index: int) -> Optional[Dict[str, Any]]:
    """One provider tool call in the gateway's form, or None if it is malformed."""
    if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
        return None
    function = call["function"]
    name, arguments = function.get("name"), function.get("arguments")
    if isinstance(arguments, dict):
        # Not escaped to ASCII: a surrogate must stay visible to the render check.
        arguments = json.dumps(
            arguments, separators=(",", ":"), allow_nan=False, ensure_ascii=False
        )
    ident = call.get("id")
    if ident is None or ident == "":
        ident = f"call_{index}"  # the provider gave none; opaque to the caller
    valid = (
        isinstance(name, str)
        and name
        and isinstance(arguments, str)
        and isinstance(ident, str)
        and call.get("type", "function") == "function"
    )
    if not valid:
        return None
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def _tool_calls(raw: Any, status: int, parsed: Any) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise _malformed(status, parsed)
    calls = [_tool_call(call, index) for index, call in enumerate(raw)]
    if any(call is None for call in calls):
        raise _malformed(status, parsed)
    return [call for call in calls if call is not None]


def _finish(raw: Any) -> Tuple[Optional[str], Optional[str]]:
    if not isinstance(raw, str) or not _PLAIN_REASON.fullmatch(raw):
        return None, None
    return FINISH_REASONS.get(raw), raw


def _continuation_of(
    raw_message: Dict[str, Any], profile: profiles.Profile, status: int, parsed: Any
) -> Optional[Dict[str, Any]]:
    """The reasoning state the provider returned, on the route's own key. Text is
    carried if there is any. A list of objects is carried only if the gateway would
    accept it back unchanged; one it could not return faithfully is an error rather
    than a silent loss, because the provider may need it on the next turn."""
    value = raw_message.get(profile.continuation_key)
    if profile.continuation_shape == profiles.TEXT:
        if value is None or value == "":
            return None  # absent, null and empty are no continuation
        if not isinstance(value, str):
            raise _malformed(status, parsed)  # present, but not what this route carries
        return {profile.continuation_key: value}
    if value is None or value == []:
        return None
    try:
        return {profile.continuation_key: copy_objects(value)}
    except ValueError:
        raise _malformed(status, parsed) from None


def _success(status: int, parsed: Any, profile: profiles.Profile) -> Completion:
    if not isinstance(parsed, dict) or parsed.get("error") is not None:
        raise _malformed(status, parsed)  # an error beside choices is not a success
    choices = parsed.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise _malformed(status, parsed)
    choice = choices[0]
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise _malformed(status, parsed)
    raw_message = choice["message"]
    content = raw_message.get("content")
    if content is not None and not isinstance(content, str):
        raise _malformed(status, parsed)
    calls = _tool_calls(raw_message.get("tool_calls"), status, parsed)
    message: Dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    continuation = _continuation_of(raw_message, profile, status, parsed)
    mapped, original = _finish(choice.get("finish_reason"))
    return Completion(
        message=message,
        finish_reason=mapped,
        provider_finish_reason=original,
        usage=usage_of(parsed.get("usage")),
        continuation=continuation,
        status=status,
    )


def interpret(reply: Reply, profile: profiles.Profile = profiles.OPENAI) -> Completion:
    """The completion in a provider's reply, or the controlled error it amounts to.

    Nothing the provider wrote is repeated: error replies carry fixed messages, the
    provider's status and the usage it stated.
    """
    try:
        parsed: Any = bodies.load(reply.body)
    except ValueError:
        parsed = None
        unreadable = True
    else:
        unreadable = False
    if not 200 <= reply.status < 300:
        raise _status_error(reply.status, parsed, profile)
    if unreadable:
        raise _malformed(reply.status)
    try:
        return _success(reply.status, parsed, profile)
    except GatewayError:
        raise
    except Exception:  # a reply shape this code did not foresee is still just a reply
        raise _malformed(reply.status, parsed) from None
