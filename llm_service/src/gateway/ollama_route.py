"""The native Ollama chat route: the provider request and the provider reply
(spec 022, slice 4; owner decisions D1 to D6 of 2026-12-11).

The same promises as the other adapters, for the native ``/api/chat`` dialect. The
request is built from the pin's claims and the connection snapshot that
``pins.verify_connection`` checked, and nothing else; the fingerprint is compared
again immediately before the request is returned. The reply is read from its raw
JSON, and everything it states that the gateway cannot carry faithfully becomes a
controlled error that repeats none of it.

What this adapter decides, in the owner's words:

* **Tool results are name-based** (D1). Native Ollama's documented request carries
  no call identifier, so a result is paired with its call by position and function
  name. The neutral contract's identifiers stay on the gateway's side, where they
  validate the sequence (order, one result per call, no duplicates); they are never
  sent. Nothing is repaired, reordered or guessed.
* **No ambient credentials** (D2). ``OLLAMA_API_KEY`` is never read. A secured
  endpoint uses what the registry entry for that connection configures.
* **Context is the pin's, or nothing** (D4). ``num_ctx`` is sent only when the pin
  sets ``context_window``; no metadata or discovery request is ever made, and no
  truncation control is sent.
* **No overflow claim** (D5). Every error status is the sanitized ``provider_error``.
* **Usage is never authoritative** (D6). The documentation does not say whether
  ``prompt_eval_count`` includes ``prompt_eval_cached_count``, so the stated counts
  are kept and ``source`` is ``unknown``: the caller's own conservative charge applies.
"""

from __future__ import annotations

import copy
import hmac
import json
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from src.gateway import body as bodies
from src.gateway import connections, profiles
from src.gateway.anthropic_route import _arguments, _bad  # noqa: PLC2701
from src.gateway.completion_request import CompletionRequest
from src.gateway.errors import GatewayError
from src.gateway.openai_route import (  # noqa: PLC2701
    _HEADER_VALUE,
    _PLAIN_REASON,
    USER_AGENT,
    Completion,
    _count,
    _header_pairs,
    _model_of,
    _not_usable,
    _stated,
    _status_error_for,
    _userinfo,
)
from src.gateway.pins import VerifiedPin
from src.gateway.transport import Outbound, Reply

PROVIDER = "ollama"
CHAT_PATH = "/api/chat"
CONTINUATION_KEY = profiles.OLLAMA_CONTINUATION_KEY

# `done_reason` -> the gateway's `finish_reason`. The documentation lists no values
# (only `stop` appears in its examples); `stop` and `length` are the two this route
# maps. Anything else (`load`, `unload`, a value added later) is null here and kept
# as it was in `provider_finish_reason`. `stop` with tool calls is `tool_calls`.
FINISH_REASONS = {"stop": "stop", "length": "length"}

# A provider-supplied tool-call identifier the gateway will pass on as it is.
_IDENTIFIER = re.compile(r"[!-~]{1,128}")

# The pin settings that become `options`, by the name Ollama uses.
_OPTION_NAMES = {
    "temperature": "temperature",
    "top_p": "top_p",
    "seed": "seed",
    "context_window": "num_ctx",
}


# ------------------------------------------------------------------ the request


def _check_route(verified: VerifiedPin) -> str:
    claims, connection = verified.claims, verified.connection
    provider = connections._provider_of(claims.route)  # noqa: SLF001
    if (
        provider != PROVIDER
        or claims.provider != PROVIDER
        or connection.provider != PROVIDER
        or "/" not in claims.route
        or not _model_of(claims.route)
    ):
        raise _not_usable("this route is not available through the gateway yet")
    return _model_of(claims.route)


def _check_unchanged(verified: VerifiedPin, inputs: connections.RoutingInputs) -> None:
    if not hmac.compare_digest(
        connections.fingerprint_inputs(inputs), verified.claims.fingerprint
    ):
        raise GatewayError.of(
            "pin_connection_changed", "the connection was reconfigured"
        )


def _headers(
    verified: VerifiedPin, inputs: connections.RoutingInputs
) -> Dict[str, str]:
    # A user and password in the address are never turned into Basic
    # authentication: the connection cannot be represented (D2).
    if _userinfo(verified.connection.resolved.api_base) is not None:
        raise _not_usable("the address of this route cannot carry a user or password")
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
    # Only what the registry configures for this connection: its own headers, or its
    # key as a bearer token. The environment is never consulted (D2), and no key is
    # required at any address.
    key = verified.connection.resolved.api_key
    if key and "authorization" not in taken:
        if not isinstance(key, str) or not _HEADER_VALUE.fullmatch(key):
            raise _not_usable("the connection's key cannot be sent as a header")
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _url(address: str) -> str:
    parts = urlsplit(address)
    path = parts.path.rstrip("/")
    if path.endswith("/api") or path.endswith(CHAT_PATH):
        # An address that already names the API would be guessed at; it is refused.
        raise _not_usable("the address of this route must not include /api")
    return urlunsplit((parts.scheme, parts.netloc, path + CHAT_PATH, parts.query, ""))


def _applied(settings: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[bool]]:
    """The pin's settings as ``options`` and ``think``, or the call is refused."""
    options: Dict[str, Any] = {}
    think: Optional[bool] = None
    for name in sorted(settings):
        value = settings[name]
        if name in _OPTION_NAMES:
            options[_OPTION_NAMES[name]] = value
        elif name == "reasoning" and value == "default":
            continue  # sending no `think` is what the default asks for (D3)
        elif name == "reasoning" and value == "off":
            think = False
        else:
            raise GatewayError.of(
                "unsupported_setting",
                "is not supported by this route",
                field=f"settings.{name}",
            )
    return options, think


def _text(content: Any, field: str, *, empty_ok: bool) -> str:
    """A message's content as the one string the native request carries. Several
    text parts are refused, not joined: joining would change what was said."""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list) and len(content) == 1:
        text = content[0]["text"]
    else:
        raise _bad("must be one piece of text on this route", field)
    if text == "" and not empty_ok:
        raise _bad("must not be empty on this route", field)
    return text


def _wire_messages(request: CompletionRequest) -> List[Dict[str, Any]]:
    wired: List[Dict[str, Any]] = []
    pending: List[Tuple[str, str]] = []  # (identifier, function name), in call order
    pending_at = 0
    seen: set[str] = set()
    for index, message in enumerate(request.messages):
        role = message["role"]
        here = f"messages[{index}]"
        if "name" in message and role != "tool":
            raise _bad("is not supported by this route", f"{here}.name")
        if role == "tool":
            wired.append(_tool_result(message, here, pending))
            continue
        if pending:
            raise _bad(
                "has a tool call with no result before the next turn",
                f"messages[{pending_at}].tool_calls",
            )
        if role == "assistant":
            entry, calls = _assistant(message, here, seen)
            wired.append(entry)
            pending = calls
            pending_at = index
        else:  # system and user: one piece of non-empty text
            wired.append(
                {
                    "role": role,
                    "content": _text(
                        message["content"], f"{here}.content", empty_ok=False
                    ),
                }
            )
    if pending:
        raise _bad(
            "has a tool call with no result before the next turn",
            f"messages[{pending_at}].tool_calls",
        )
    return wired


def _tool_result(
    message: Dict[str, Any], here: str, pending: List[Tuple[str, str]]
) -> Dict[str, Any]:
    ident = message["tool_call_id"]
    waiting = [i for i, _ in pending]
    if ident not in waiting:
        raise _bad(
            "answers no tool call that is still waiting for a result",
            f"{here}.tool_call_id",
        )
    expected, name = pending[0]
    if ident != expected:
        # By position is the only pairing the request carries, so a result that is
        # not next in call order is refused rather than reordered.
        raise _bad(
            "must follow the order of the tool calls on this route",
            f"{here}.tool_call_id",
        )
    if "name" in message and message["name"] != name:
        raise _bad("does not name the function that was called", f"{here}.name")
    pending.pop(0)
    return {
        "role": "tool",
        "content": _text(message["content"], f"{here}.content", empty_ok=True),
        "tool_name": name,
    }


def _assistant(
    message: Dict[str, Any], here: str, seen: set[str]
) -> Tuple[Dict[str, Any], List[Tuple[str, str]]]:
    content = message["content"]
    text = "" if content is None else _text(content, f"{here}.content", empty_ok=True)
    if isinstance(content, list) and text == "":
        raise _bad("must not be empty on this route", f"{here}.content")
    entry: Dict[str, Any] = {"role": "assistant", "content": text}
    thinking = (message.get("continuation") or {}).get(CONTINUATION_KEY)
    if thinking:
        entry["thinking"] = thinking  # unchanged, on the message it came with (D3)
    calls: List[Tuple[str, str]] = []
    wired: List[Dict[str, Any]] = []
    for position, tool_call in enumerate(message.get("tool_calls") or []):
        at = f"{here}.tool_calls[{position}]"
        ident = tool_call["id"]
        if ident in seen:
            raise _bad("is used by another tool call", f"{at}.id")
        seen.add(ident)
        function = tool_call["function"]
        wired.append(
            {
                "function": {
                    "name": function["name"],
                    "arguments": _arguments(
                        function["arguments"], f"{at}.function.arguments"
                    ),
                }
            }
        )
        calls.append((ident, function["name"]))
    if wired:
        entry["tool_calls"] = wired
    if text == "" and not wired and not thinking:
        raise _bad("must not be empty on this route", f"{here}.content")
    return entry, calls


def _tools(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    wired: List[Dict[str, Any]] = []
    for index, tool in enumerate(raw):
        here = f"tools[{index}]"
        for key in tool:
            if key not in ("type", "function"):
                raise _bad("cannot be expressed on this route", f"{here}.{key}")
        function = tool["function"]
        for key in function:
            if key not in ("name", "description", "parameters"):
                raise _bad(
                    "cannot be expressed on this route", f"{here}.function.{key}"
                )
        entry: Dict[str, Any] = {"name": function["name"]}
        if "description" in function:
            if not isinstance(function["description"], str):
                raise _bad("must be text", f"{here}.function.description")
            entry["description"] = function["description"]
        schema = function.get("parameters")
        if schema is None:
            schema = {"type": "object", "properties": {}}
        elif not isinstance(schema, dict):
            raise _bad("must be a JSON schema object", f"{here}.function.parameters")
        entry["parameters"] = copy.deepcopy(schema)
        wired.append({"type": "function", "function": entry})
    return wired


def build(verified: VerifiedPin, request: CompletionRequest) -> Outbound:
    """The provider request for a verified pin and a validated request."""
    model = _check_route(verified)
    inputs = connections.routing_inputs(verified.connection)
    _check_unchanged(verified, inputs)
    headers = _headers(verified, inputs)
    url = _url(inputs.address)
    options, think = _applied(verified.claims.settings)
    if request.tool_choice not in (None, "auto"):
        raise GatewayError.of(
            "unsupported_setting",
            "is not supported on this route: it can only leave the choice to the model",
            field="tool_choice",
        )
    messages = _wire_messages(request)

    body: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {**options, "num_predict": request.max_tokens},
    }
    if think is not None:
        body["think"] = think
    if request.tools is not None:
        body["tools"] = _tools(request.tools)
    if request.response_format is not None and (
        request.response_format.get("type") == "json_object"
    ):
        body["format"] = "json"

    return Outbound(
        url=url,
        headers=headers,
        body=json.dumps(body, separators=(",", ":"), allow_nan=False).encode("ascii"),
        max_tokens=request.max_tokens,
    )


# -------------------------------------------------------------------- the reply


def usage_of(raw: Any) -> Dict[str, Any]:
    """The counts a reply states, never labelled as the provider's total (D6).
    ``prompt_eval_cached_count`` is neither reported nor used: the documentation does
    not say whether ``prompt_eval_count`` includes it, so no breakdown is asserted,
    nothing is added or subtracted and no total is derived."""
    stated = raw if isinstance(raw, dict) else {}
    return {
        "source": "unknown",
        "input_tokens": _count(stated.get("prompt_eval_count")),
        "output_tokens": _count(stated.get("eval_count")),
        "cache_read_tokens": None,
        "cache_write_tokens": None,
        "reasoning_tokens": None,
    }


def _fail(code: str, message: str, status: int, parsed: Any = None) -> GatewayError:
    return GatewayError.of(
        code,
        message,
        provider_attempt="response_received",
        provider_status=status,
        usage=_stated(usage_of(parsed)) if isinstance(parsed, dict) else None,
    )


def _malformed(status: int, parsed: Any = None) -> GatewayError:
    return _fail(
        "provider_error",
        "the provider's reply was not in the expected form",
        status,
        parsed,
    )


def _status_error(status: int, parsed: Any) -> GatewayError:
    # No overflow is claimed on any status (D5), so a 400 is never `context_exceeded`.
    return _status_error_for(status, parsed, False, _fail)


def _response_token() -> str:
    """The part of a synthetic identifier that belongs to one response alone.

    A tool call may only be identified by its position in the reply, and the next
    reply numbers from zero again, so a position by itself repeats from one turn to
    the next while the request that carries both turns needs every identifier
    distinct. The gateway keeps no conversation state to count across turns, so each
    response draws its own random token (64 bits, never reused on purpose, opaque to
    the caller, never sent to Ollama)."""
    return secrets.token_hex(8)


def _identifiers(raw: List[Any], status: int, parsed: Any) -> List[str]:
    """One identifier per call: a valid supplied one is kept; a missing or empty one
    is assigned ``ollama_call_<response token>_<position>``, made unique within the
    response if a supplied identifier already has that name."""
    supplied: List[Optional[str]] = []
    for call in raw:
        ident = call.get("id")
        if ident is None or ident == "":
            supplied.append(None)
        elif isinstance(ident, str) and _IDENTIFIER.fullmatch(ident):
            supplied.append(ident)
        else:
            raise _malformed(status, parsed)
    taken = [i for i in supplied if i is not None]
    if len(set(taken)) != len(taken):
        raise _malformed(status, parsed)  # never repaired
    used = set(taken)
    token = _response_token()
    final: List[str] = []
    for position, ident in enumerate(supplied):
        if ident is None:
            base = candidate = f"ollama_call_{token}_{position}"
            suffix = 0
            while candidate in used:
                suffix += 1
                candidate = f"{base}_{suffix}"
            used.add(candidate)
            ident = candidate
        final.append(ident)
    return final


def _tool_calls(raw: Any, status: int, parsed: Any) -> List[Dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(
        isinstance(c, dict) and isinstance(c.get("function"), dict) for c in raw
    ):
        raise _malformed(status, parsed)
    idents = _identifiers(raw, status, parsed)
    calls: List[Dict[str, Any]] = []
    for ident, call in zip(idents, raw):
        function = call["function"]
        name, arguments = function.get("name"), function.get("arguments")
        if not isinstance(name, str) or not name or not isinstance(arguments, dict):
            raise _malformed(status, parsed)
        # Not escaped to ASCII: a surrogate must stay visible to the render check.
        text = json.dumps(
            arguments, separators=(",", ":"), allow_nan=False, ensure_ascii=False
        )
        calls.append(
            {
                "id": ident,
                "type": "function",
                "function": {"name": name, "arguments": text},
            }
        )
    return calls


def _success(status: int, parsed: Any) -> Completion:
    if not isinstance(parsed, dict) or parsed.get("error") is not None:
        raise _malformed(status, parsed)  # success and failure in one reply
    if parsed.get("done") is not True:
        raise _malformed(status, parsed)  # one reply, never a streamed part
    raw = parsed.get("message")
    if (
        not isinstance(raw, dict)
        or raw.get("role") != "assistant"
        or not isinstance(raw.get("content"), str)
    ):
        raise _malformed(status, parsed)
    calls = _tool_calls(raw.get("tool_calls"), status, parsed)
    thinking = raw.get("thinking")
    continuation: Optional[Dict[str, Any]] = None
    if thinking is not None and thinking != "":
        if not isinstance(thinking, str):
            raise _malformed(status, parsed)  # present, but not what this route carries
        continuation = {CONTINUATION_KEY: thinking}
    message: Dict[str, Any] = {"role": "assistant", "content": raw["content"]}
    if calls:
        message["tool_calls"] = calls
    reason = parsed.get("done_reason")
    original = (
        reason if isinstance(reason, str) and _PLAIN_REASON.fullmatch(reason) else None
    )
    finish = FINISH_REASONS.get(original) if original else None
    if finish == "stop" and calls:
        finish = "tool_calls"  # truncation (`length`) is never overridden
    return Completion(
        message=message,
        finish_reason=finish,
        provider_finish_reason=original,
        usage=usage_of(parsed),
        continuation=continuation,
        status=status,
    )


def interpret(reply: Reply) -> Completion:
    """The completion in a provider's reply, or the controlled error it amounts to.
    Nothing the provider wrote is repeated."""
    try:
        parsed: Any = bodies.load(reply.body)
    except ValueError:
        parsed = None
        unreadable = True
    else:
        unreadable = False
    if not 200 <= reply.status < 300:
        raise _status_error(reply.status, parsed)
    if unreadable:
        raise _malformed(reply.status)
    try:
        return _success(reply.status, parsed)
    except GatewayError:
        raise
    except Exception:  # a reply shape this code did not foresee is still just a reply
        raise _malformed(reply.status, parsed) from None
