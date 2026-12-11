"""The Anthropic Messages route: the provider request and the provider reply
(spec 022, slice 3).

The same promises as the OpenAI-compatible route, for a different dialect. The
request is built from the pin's claims and the connection snapshot that
``pins.verify_connection`` checked, and nothing else; the fingerprint is compared
again immediately before the request is returned. The provider's reply is read
from its raw JSON and everything it states that the gateway cannot carry faithfully
becomes a controlled error that repeats none of it.

What this adapter adds is translation. The gateway's neutral request is
OpenAI-shaped (``tool_calls``, ``tool`` messages); Anthropic's is blocks. The
translation preserves meaning, tool-call identifiers, the association of each tool
result with its call, and the order of blocks. A sequence that cannot be translated
faithfully is refused before anything is sent: it is never repaired, reordered or
guessed. Thinking and redacted-thinking blocks travel in ``foundry.continuation``
exactly as received and go back first in the assistant message they came from.
Extended thinking is never requested.
"""

from __future__ import annotations

import copy
import hmac
import json
import os
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from src.gateway import body as bodies
from src.gateway import connections, profiles
from src.gateway.completion_request import (
    CompletionRequest,
    copy_objects,
    is_thinking_block,
)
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

PROVIDER = "anthropic"
MESSAGES_PATH = "/v1/messages"
KEY_VARIABLE = profiles.ANTHROPIC_KEY_VARIABLE
VERSION_HEADER = connections.ANTHROPIC_VERSION_HEADER
KEY_HEADER = "x-api-key"
CONTINUATION_KEY = profiles.ANTHROPIC_CONTINUATION_KEY

# Anthropic's documented range for `temperature`; the pin allows up to 2.
MAX_TEMPERATURE = 1

# `stop_reason` -> the gateway's `finish_reason`. Anything not listed (`pause_turn`,
# a reason added later) is null here and kept as it was in `provider_finish_reason`.
FINISH_REASONS = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
}

# A 400 is an overflow only on this signal, Anthropic's own wording.
OVERFLOW_PHRASES = ("prompt is too long",)


# ------------------------------------------------------------------ the request


def _bad(message: str, field: str) -> GatewayError:
    return GatewayError.of("invalid_request", message, field=field)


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


def _key(connection: connections.Connection) -> str:
    key = connection.resolved.api_key or os.environ.get(KEY_VARIABLE)
    if not key:
        raise _not_usable("the route needs an API key and none is configured")
    if not isinstance(key, str) or not _HEADER_VALUE.fullmatch(key):
        raise _not_usable("the connection's key cannot be sent as a header")
    return key


def _headers(
    verified: VerifiedPin, inputs: connections.RoutingInputs
) -> Dict[str, str]:
    # A user and password in the address are never turned into Basic
    # authentication, with or without a key: the connection cannot be represented.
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
    if VERSION_HEADER not in taken:
        # the effective version, which the fingerprint covers; a registry header
        # that names one has just been sent as it is and is that version
        if inputs.api_version is None:
            raise _not_usable("the connection has no API version")
        headers["anthropic-version"] = inputs.api_version
    if not taken & inputs.credential_names:
        headers[KEY_HEADER] = _key(verified.connection)
    return headers


def _url(address: str) -> str:
    parts = urlsplit(address)
    path = parts.path.rstrip("/") + MESSAGES_PATH
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def _applied(settings: Dict[str, Any]) -> Dict[str, Any]:
    fields: Dict[str, Any] = {}
    for name in sorted(settings):
        value = settings[name]
        field = f"settings.{name}"
        if name == "temperature":
            if value > MAX_TEMPERATURE:
                raise GatewayError.of(
                    "unsupported_setting",
                    f"is above Anthropic's range (0 to {MAX_TEMPERATURE})",
                    field=field,
                )
            fields[name] = value
        elif name == "top_p":
            fields[name] = value
        elif name == "reasoning" and value == "default":
            continue  # the provider's default is what sending nothing asks for
        else:
            raise GatewayError.of(
                "unsupported_setting", "is not supported by this route", field=field
            )
    return fields


def _clean(value: Any) -> bool:
    """True if every string in a JSON value (keys included) is valid text."""
    stack = [value]
    while stack:
        item = stack.pop()
        try:
            if isinstance(item, str):
                item.encode("utf-8")
            elif isinstance(item, dict):
                for key, child in item.items():
                    key.encode("utf-8")
                    stack.append(child)
            elif isinstance(item, list):
                stack.extend(item)
        except UnicodeEncodeError:
            return False
    return True


def _arguments(raw: str, field: str) -> Dict[str, Any]:
    """A tool call's arguments as the JSON object Anthropic wants as ``input``."""
    try:
        parsed = bodies.load(raw.encode("utf-8"))
    except (ValueError, UnicodeEncodeError):
        raise _bad("must be a JSON object", field) from None
    if not isinstance(parsed, dict) or not _clean(parsed):
        raise _bad("must be a JSON object of valid text", field)
    return parsed


def _texts(content: Any, field: str) -> List[Dict[str, str]]:
    """Text blocks of a message's content. Anthropic rejects an empty text block, so
    an empty one is refused rather than dropped (dropping it would change meaning)."""
    if content is None:
        return []
    if isinstance(content, str):
        parts = [content]
        names = [field]
    else:
        parts = [part["text"] for part in content]
        names = [f"{field}[{i}].text" for i in range(len(parts))]
    for part, name in zip(parts, names):
        if part == "":
            raise _bad("must not be empty on this route", name)
    return [{"type": "text", "text": part} for part in parts]


class _Turns:
    """The Anthropic message list under construction, with the bookkeeping that
    makes a faithful translation checkable: leading system text, the tool calls
    still waiting for a result, every call identifier ever used."""

    def __init__(self) -> None:
        self.system: List[Dict[str, str]] = []
        self.turns: List[Dict[str, Any]] = []
        self.pending: Dict[str, str] = {}  # tool_use id -> function name, in order
        self.pending_at = 0
        self.seen_ids: set[str] = set()
        self.first_index: Optional[int] = None

    def add(self, role: str, blocks: List[Dict[str, Any]]) -> None:
        if self.turns and self.turns[-1]["role"] == role:
            self.turns[-1]["content"].extend(blocks)
        else:
            self.turns.append({"role": role, "content": blocks})

    # -- one message each

    def system_message(self, index: int, message: Dict[str, Any]) -> None:
        if self.first_index is not None:
            raise _bad(
                "a system message must come before every other message",
                f"messages[{index}].role",
            )
        blocks = _texts(message["content"], f"messages[{index}].content")
        if not blocks:
            raise _bad("must not be empty on this route", f"messages[{index}].content")
        self.system.extend(blocks)

    def user_message(self, index: int, message: Dict[str, Any]) -> None:
        self._begin(index)
        self._no_unresolved_calls()
        blocks = _texts(message["content"], f"messages[{index}].content")
        if not blocks:
            raise _bad("must not be empty on this route", f"messages[{index}].content")
        self.add("user", list(blocks))

    def assistant_message(self, index: int, message: Dict[str, Any]) -> None:
        self._begin(index)
        self._no_unresolved_calls()
        if self.turns and self.turns[-1]["role"] == "assistant":
            raise _bad(
                "cannot follow another assistant message on this route",
                f"messages[{index}].role",
            )
        blocks: List[Dict[str, Any]] = [
            copy.deepcopy(b)
            for b in (message.get("continuation") or {}).get(CONTINUATION_KEY, [])
        ]
        if (
            message["content"] != ""
        ):  # an empty string says nothing; an empty part is refused
            blocks += _texts(message["content"], f"messages[{index}].content")
        for position, tool_call in enumerate(message.get("tool_calls") or []):
            here = f"messages[{index}].tool_calls[{position}]"
            ident = tool_call["id"]
            if ident in self.seen_ids:
                raise _bad("is used by another tool call", f"{here}.id")
            self.seen_ids.add(ident)
            function = tool_call["function"]
            blocks.append(
                {
                    "type": "tool_use",
                    "id": ident,
                    "name": function["name"],
                    "input": _arguments(
                        function["arguments"], f"{here}.function.arguments"
                    ),
                }
            )
            self.pending[ident] = function["name"]
            self.pending_at = index
        if not blocks:
            raise _bad("must not be empty on this route", f"messages[{index}].content")
        self.add("assistant", blocks)

    def tool_message(self, index: int, message: Dict[str, Any]) -> None:
        self._begin(index)
        ident = message["tool_call_id"]
        here = f"messages[{index}]"
        if ident not in self.pending:
            raise _bad(
                "answers no tool call that is still waiting for a result",
                f"{here}.tool_call_id",
            )
        if "name" in message and message["name"] != self.pending[ident]:
            raise _bad("does not name the function that was called", f"{here}.name")
        del self.pending[ident]
        block: Dict[str, Any] = {"type": "tool_result", "tool_use_id": ident}
        content = message["content"]
        if isinstance(content, str):
            if content:
                block["content"] = content
        else:
            texts = _texts(content, f"{here}.content")
            if texts:
                block["content"] = texts
        self.add("user", [block])

    # -- checks

    def _begin(self, index: int) -> None:
        if self.first_index is None:
            self.first_index = index

    def _no_unresolved_calls(self) -> None:
        if self.pending:
            raise _bad(
                "has a tool call with no result before the next turn",
                f"messages[{self.pending_at}].tool_calls",
            )

    def finish(self) -> None:
        self._no_unresolved_calls()
        if not self.turns:
            raise _bad("needs a message that is not a system message", "messages")
        if self.turns[0]["role"] != "user":
            raise _bad(
                "the conversation must start with a user message",
                f"messages[{self.first_index}].role",
            )


def _wire_messages(
    request: CompletionRequest,
) -> Tuple[List[Dict[str, str]], List[Any]]:
    turns = _Turns()
    for index, message in enumerate(request.messages):
        role = message["role"]
        if "name" in message and role != "tool":
            raise _bad("is not supported by this route", f"messages[{index}].name")
        getattr(turns, f"{role}_message")(index, message)
    turns.finish()
    return turns.system, turns.turns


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
        entry["input_schema"] = copy.deepcopy(schema)
        wired.append(entry)
    return wired


def _tool_choice(choice: Any) -> Dict[str, Any]:
    if choice == "auto":
        return {"type": "auto"}
    if choice == "required":
        return {"type": "any"}
    if choice == "none":
        return {"type": "none"}
    return {"type": "tool", "name": choice["function"]["name"]}


def build(verified: VerifiedPin, request: CompletionRequest) -> Outbound:
    """The provider request for a verified pin and a validated request."""
    model = _check_route(verified)
    inputs = connections.routing_inputs(verified.connection)
    _check_unchanged(verified, inputs)
    headers = _headers(verified, inputs)
    fields = _applied(verified.claims.settings)
    if request.response_format is not None:
        raise GatewayError.of(
            "unsupported_setting",
            "is not supported on this route",
            field="response_format",
        )
    system, messages = _wire_messages(request)

    body: Dict[str, Any] = {
        "model": model,
        "max_tokens": request.max_tokens,
        "messages": messages,
    }
    if system:
        body["system"] = system
    if request.tools is not None:
        body["tools"] = _tools(request.tools)
    if request.tool_choice is not None:
        body["tool_choice"] = _tool_choice(request.tool_choice)
    body.update(fields)

    return Outbound(
        url=_url(inputs.address),
        headers=headers,
        body=json.dumps(body, separators=(",", ":"), allow_nan=False).encode("ascii"),
        max_tokens=request.max_tokens,
    )


# -------------------------------------------------------------------- the reply


_BREAKDOWN_PARTS = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")


def _breakdown_sound(breakdown: Any, creation: Optional[int]) -> bool:
    """Whether the ``cache_creation`` breakdown is consistent with the stated total.
    It is not when it is not an object, holds a part that is not a count, shows
    more creation than the total (or any, with no total), or is complete and does
    not add up to the total. No total is ever derived from it."""
    if breakdown is None:
        return True
    if not isinstance(breakdown, dict):
        return False
    parts: List[int] = []
    for key in _BREAKDOWN_PARTS:
        value = breakdown.get(key)
        if value is None:
            continue
        count = _count(value)
        if count is None:
            return False
        parts.append(count)
    shown = sum(parts)
    if creation is None:
        return shown == 0  # evidence of creation, and nothing to say how much
    if shown > creation:
        return False
    return len(parts) < len(_BREAKDOWN_PARTS) or shown == creation


def usage_of(raw: Any) -> Dict[str, Any]:
    """Usage as Anthropic states it. ``input_tokens`` excludes cached tokens, so the
    gateway's input total is that plus cache creation plus cache read, and the two
    cache counts are reported as the breakdown, never added a second time. The
    optional cache fields may be absent (or null); a field that is present but
    malformed, or a ``cache_creation`` breakdown that is malformed, contradicts its
    total, or shows creation the total does not state, makes the usage ``unknown``.
    Counts that are stated and well formed are kept."""
    stated = raw if isinstance(raw, dict) else {}
    given_in = _count(stated.get("input_tokens"))
    given_out = _count(stated.get("output_tokens"))
    sound = True
    cache: Dict[str, Optional[int]] = {}
    for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        value = stated.get(key)
        cache[key] = None if value is None else _count(value)
        if value is not None and cache[key] is None:
            sound = False
    creation = cache["cache_creation_input_tokens"]
    if not _breakdown_sound(stated.get("cache_creation"), creation):
        sound = False  # two statements of the same count disagree, or one is unusable
    known = sound and given_in is not None and given_out is not None
    total: Optional[int] = None
    if known and given_in is not None:
        total = given_in + (creation or 0) + (cache["cache_read_input_tokens"] or 0)
    return {
        "source": "provider" if known else "unknown",
        "input_tokens": total,
        "output_tokens": given_out,
        "cache_read_tokens": cache["cache_read_input_tokens"],
        "cache_write_tokens": creation,
        "reasoning_tokens": None,
    }


def _stated_usage(parsed: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(parsed, dict) or not isinstance(parsed.get("usage"), dict):
        return None
    return _stated(usage_of(parsed["usage"]))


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


def _overflow(parsed: Any) -> bool:
    error = parsed.get("error") if isinstance(parsed, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return isinstance(message, str) and any(
        phrase in message.lower() for phrase in OVERFLOW_PHRASES
    )


def _status_error(status: int, parsed: Any) -> GatewayError:
    return _status_error_for(status, parsed, _overflow(parsed), _fail)


def _tool_use(block: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    ident, name, arguments = block.get("id"), block.get("name"), block.get("input")
    if not (
        isinstance(ident, str)
        and ident
        and isinstance(name, str)
        and name
        and isinstance(arguments, dict)
    ):
        return None
    # Not escaped to ASCII: a surrogate must stay visible to the render check.
    text = json.dumps(
        arguments, separators=(",", ":"), allow_nan=False, ensure_ascii=False
    )
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": text},
    }


def _blocks(content: Any, status: int, parsed: Any) -> Tuple[List, Optional[str], List]:
    """Thinking blocks, then at most one text block, then tool calls, in that order.
    Any other block type or order cannot be represented faithfully."""
    if not isinstance(content, list):
        raise _malformed(status, parsed)
    thinking: List[Dict[str, Any]] = []
    texts: List[str] = []
    calls: List[Dict[str, Any]] = []
    for block in content:
        kind = block.get("type") if isinstance(block, dict) else None
        if is_thinking_block(block) and not texts and not calls:
            thinking.append(block)
        elif kind == "text" and not texts and not calls:
            if not isinstance(block.get("text"), str):
                raise _malformed(status, parsed)
            texts.append(block["text"])
        elif kind == "tool_use":
            call = _tool_use(block)
            if call is None or call["id"] in {c["id"] for c in calls}:
                raise _malformed(status, parsed)
            calls.append(call)
        else:
            raise _malformed(status, parsed)
    return thinking, (texts[0] if texts else None), calls


def _success(status: int, parsed: Any) -> Completion:
    if (
        not isinstance(parsed, dict)
        or parsed.get("type") != "message"
        or parsed.get("role") != "assistant"
    ):
        raise _malformed(status, parsed)
    if parsed.get("error") is not None:
        raise _malformed(status, parsed)  # success and failure in one reply
    thinking, text, calls = _blocks(parsed.get("content"), status, parsed)
    continuation: Optional[Dict[str, Any]] = None
    if thinking:
        try:
            continuation = {CONTINUATION_KEY: copy_objects(thinking)}
        except ValueError:
            # More than the gateway would accept back unchanged: returning part of
            # it, or none, would break the next turn, so this is an error.
            raise _malformed(status, parsed) from None
    message: Dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = calls
    stop = parsed.get("stop_reason")
    original = stop if isinstance(stop, str) and _PLAIN_REASON.fullmatch(stop) else None
    return Completion(
        message=message,
        finish_reason=FINISH_REASONS.get(original) if original else None,
        provider_finish_reason=original,
        usage=usage_of(parsed.get("usage")),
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
