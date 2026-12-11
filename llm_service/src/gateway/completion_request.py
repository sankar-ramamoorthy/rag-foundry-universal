"""Completion request validation (spec 022 FR-006, FR-011, FR-013, FR-041, FR-044,
FR-051).

Everything is checked before any provider request is built, so every refusal is a
``not_sent`` error that names the offending field. Nothing is repaired or dropped:
a field the gateway does not apply is refused, never ignored (FR-014).

The result is a neutral form. ``messages`` holds only the keys the gateway knows,
with the caller's ``foundry.continuation`` lifted to ``continuation``. A route's
adapter turns it into that provider's wire format.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

from src.gateway import profiles
from src.gateway.errors import GatewayError
from src.gateway.pins import PinClaims
from src.gateway.pins import _number as is_number  # noqa: PLC2701
from src.gateway.pins import _whole as is_whole  # noqa: PLC2701

ROLES = ("system", "user", "assistant", "tool")
TOOL_CHOICES = ("none", "auto", "required")

# Fields of a completion request. A `model`, if sent, must equal the pinned one.
FIELDS = (
    "model",
    "messages",
    "tools",
    "tool_choice",
    "response_format",
    "max_tokens",
    "timeout_seconds",
)

# Controls the pin fixes or the gateway does not offer. Refused by name rather than
# ignored: a caller that sends one believes it has an effect.
UNSUPPORTED_CONTROLS = (
    "temperature",
    "top_p",
    "seed",
    "reasoning",
    "context_window",
    "stream",
    "n",
)

# What `foundry.continuation` may hold is the one key of the pinned route, in that
# route's shape (`profiles.continuation_of`): text, or a list of opaque JSON objects.
# The gateway never reads a value; it checks the shape, the size and the text.
MAX_CONTINUATION_ITEMS = 256
MAX_CONTINUATION_DEPTH = 8  # containers, the list itself counting as one
MAX_CONTINUATION_BYTES = 512 * 1024  # of compact UTF-8 JSON, per message

_MESSAGE_KEYS = {
    "role",
    "content",
    "name",
    "tool_calls",
    "tool_call_id",
    "foundry",
}


@dataclass(frozen=True)
class CompletionRequest:
    messages: List[Dict[str, Any]]
    tools: Optional[List[Dict[str, Any]]]
    tool_choice: Optional[Union[str, Dict[str, Any]]]
    response_format: Optional[Dict[str, Any]]
    max_tokens: int
    timeout_seconds: Union[int, float]


def _bad(message: str, field: str) -> GatewayError:
    return GatewayError.of("invalid_request", message, field=field)


def _over(field: str, limit: Union[int, float]) -> GatewayError:
    return GatewayError.of(
        "over_ceiling", "is above the pin's maximum", field=field, limit=limit
    )


def _text_parts(parts: List[Any], path: str) -> List[Dict[str, Any]]:
    checked: List[Dict[str, Any]] = []
    for index, part in enumerate(parts):
        at = f"{path}[{index}]"
        if not isinstance(part, dict):
            raise _bad("must be an object", at)
        if "type" not in part or not isinstance(part["type"], str):
            raise _bad("must name its type", f"{at}.type")
        if part["type"] != "text":
            raise GatewayError.of(
                "unsupported_content",
                "only text content is supported",
                field=f"{at}.type",
            )
        if not isinstance(part.get("text"), str):
            raise _bad("must be text", f"{at}.text")
        for key in part:
            if key not in ("type", "text"):
                raise _bad("is not part of a text part", f"{at}.{key}")
        checked.append({"type": "text", "text": part["text"]})
    return checked


def _content(message: Dict[str, Any], role: str, path: str) -> Any:
    at = f"{path}.content"
    if "content" not in message:
        raise _bad("is required", at)
    content = message["content"]
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return _text_parts(content, at)
    if content is None and role == "assistant" and message.get("tool_calls"):
        return None
    raise _bad("must be text or a list of text parts", at)


def _only(obj: Dict[str, Any], allowed: Tuple[str, ...], here: str) -> None:
    for key in obj:
        if key not in allowed:
            raise _bad("is not an accepted field", f"{here}.{key}")


def _tool_call(call: Any, here: str) -> Dict[str, Any]:
    if not isinstance(call, dict):
        raise _bad("must be an object", here)
    if not isinstance(call.get("id"), str) or not call["id"]:
        raise _bad("must be a non-empty identifier", f"{here}.id")
    if call.get("type") != "function":
        raise _bad("must be 'function'", f"{here}.type")
    function = call.get("function")
    if not isinstance(function, dict):
        raise _bad("must be an object", f"{here}.function")
    if not isinstance(function.get("name"), str) or not function["name"]:
        raise _bad("must be a function name", f"{here}.function.name")
    if not isinstance(function.get("arguments"), str):
        raise _bad("must be JSON text", f"{here}.function.arguments")
    _only(call, ("id", "type", "function"), here)
    _only(function, ("name", "arguments"), f"{here}.function")
    return {
        "id": call["id"],
        "type": "function",
        "function": {"name": function["name"], "arguments": function["arguments"]},
    }


def _tool_calls(calls: Any, path: str) -> List[Dict[str, Any]]:
    at = f"{path}.tool_calls"
    if not isinstance(calls, list) or not calls:
        raise _bad("must be a list of tool calls", at)
    return [_tool_call(call, f"{at}[{i}]") for i, call in enumerate(calls)]


def _valid_text(text: str) -> bool:
    """Text that can be sent on as UTF-8: no unpaired surrogate."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _copy_scalar(value: Any) -> Any:
    if isinstance(value, str):
        if not _valid_text(value):
            raise ValueError("malformed text")
        return value
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("not a JSON number")
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise ValueError("not JSON")


def _copy_json(value: Any, depth: int) -> Any:
    """A copy of a JSON value, or ValueError if it is not one the gateway will
    carry: wrong type, non-finite number, malformed text, or nested too deeply."""
    if not isinstance(value, (list, dict)):
        return _copy_scalar(value)
    if depth > MAX_CONTINUATION_DEPTH:
        raise ValueError("nested too deeply")
    if isinstance(value, list):
        return [_copy_json(item, depth + 1) for item in value]
    copied: Dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not _valid_text(key):
            raise ValueError("malformed key")
        copied[key] = _copy_json(item, depth + 1)
    return copied


def copy_objects(part: Any) -> List[Dict[str, Any]]:
    """A copy of an opaque list of JSON objects, or ``ValueError`` with a fixed
    reason. The same rule checks what a caller sends back and what a provider's
    reply would put in ``foundry.continuation``, so a value the gateway returns is
    always one it will accept again."""
    if (
        not isinstance(part, list)
        or not part
        or not all(isinstance(item, dict) for item in part)
    ):
        raise ValueError("must be a non-empty list of objects")
    if len(part) > MAX_CONTINUATION_ITEMS:
        raise ValueError(f"may hold at most {MAX_CONTINUATION_ITEMS} objects")
    try:
        copied = _copy_json(part, 1)
        size = len(
            json.dumps(
                copied, separators=(",", ":"), ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        )
    except (ValueError, TypeError):
        raise ValueError("must be plain JSON of bounded depth and valid text") from None
    if size > MAX_CONTINUATION_BYTES:
        raise ValueError(f"is over {MAX_CONTINUATION_BYTES} bytes")
    return copied


# The Anthropic blocks a continuation may hold, and the field that carries each
# one's content. Nothing else may travel as "thinking", because the blocks go
# back to the provider inside the assistant message and would otherwise bypass
# the checks every other part of that message gets.
THINKING_FIELDS = {"thinking": "thinking", "redacted_thinking": "data"}


def is_thinking_block(block: Any) -> bool:
    """The minimum structure of a thinking block: an object of a thinking type
    whose content field is text. Everything else in it is opaque and unchecked.
    One rule for what a reply may carry out and what a caller may send back."""
    if not isinstance(block, dict):
        return False
    kind = block.get("type")
    if not isinstance(kind, str) or kind not in THINKING_FIELDS:
        return False  # membership first: no lookup may stand in for an unsupported type
    return isinstance(block.get(THINKING_FIELDS[kind]), str)


def _check_thinking_blocks(blocks: List[Dict[str, Any]], at: str) -> None:
    for position, block in enumerate(blocks):
        if not is_thinking_block(block):
            raise _bad(
                "must be a thinking or redacted_thinking block with its text",
                f"{at}[{position}]",
            )


def _continuation_value(part: Any, shape: str, at: str) -> Any:
    if shape == profiles.TEXT:
        if not isinstance(part, str):
            raise _bad("must be text", at)
        if not _valid_text(part):
            raise _bad("must be valid Unicode text", at)
        return part
    try:
        return copy_objects(part)
    except ValueError as reason:
        raise _bad(str(reason), at) from None


def _continuation(value: Any, path: str, provider: str) -> Dict[str, Any]:
    at = f"{path}.foundry"
    if not isinstance(value, dict):
        raise _bad("must be an object", at)
    for key in value:
        if key != "continuation":
            raise _bad("is not a field the gateway reads", f"{at}.{key}")
    data = value.get("continuation")
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise _bad("must be an object", f"{at}.continuation")
    allowed, shape = profiles.continuation_of(provider)
    checked: Dict[str, Any] = {}
    for key, part in data.items():
        here = f"{at}.continuation.{key}"
        if key != allowed:
            raise _bad("is not continuation data of this route", here)
        checked[key] = _continuation_value(part, shape, here)
        if provider == "anthropic":
            _check_thinking_blocks(checked[key], here)
    return checked


def _check_placement(raw: Dict[str, Any], role: str, path: str) -> None:
    """Which keys belong to which role, and no key the gateway does not know."""
    for key in raw:
        if key not in _MESSAGE_KEYS:
            raise _bad("is not part of a message", f"{path}.{key}")
    for key, owner in (
        ("tool_calls", "assistant"),
        ("foundry", "assistant"),
        ("tool_call_id", "tool"),
    ):
        if key in raw and role != owner:
            raise _bad(f"belongs to {owner} messages", f"{path}.{key}")


def _message(raw: Any, index: int, provider: str) -> Dict[str, Any]:
    path = f"messages[{index}]"
    if not isinstance(raw, dict):
        raise _bad("must be an object", path)
    role = raw.get("role")
    if role not in ROLES:
        raise _bad("must be system, user, assistant or tool", f"{path}.role")
    _check_placement(raw, role, path)
    message: Dict[str, Any] = {"role": role}
    if role == "tool":
        if not isinstance(raw.get("tool_call_id"), str) or not raw["tool_call_id"]:
            raise _bad("is required", f"{path}.tool_call_id")
        message["tool_call_id"] = raw["tool_call_id"]
    if "tool_calls" in raw:
        message["tool_calls"] = _tool_calls(raw["tool_calls"], path)
    message["content"] = _content(raw, role, path)
    if "name" in raw:
        if not isinstance(raw["name"], str) or not raw["name"]:
            raise _bad("must be text", f"{path}.name")
        message["name"] = raw["name"]
    if "foundry" in raw:
        data = _continuation(raw["foundry"], path, provider)
        if data:
            message["continuation"] = data
    return message


def _messages(raw: Any, provider: str) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise _bad("must be a non-empty list of messages", "messages")
    return [_message(item, index, provider) for index, item in enumerate(raw)]


def _tools(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise _bad("must be a non-empty list of tools", "tools")
    for index, tool in enumerate(raw):
        at = f"tools[{index}]"
        if not isinstance(tool, dict):
            raise _bad("must be an object", at)
        if tool.get("type") != "function":
            raise _bad("must be 'function'", f"{at}.type")
        function = tool.get("function")
        if not isinstance(function, dict):
            raise _bad("must be an object", f"{at}.function")
        if not isinstance(function.get("name"), str) or not function["name"]:
            raise _bad("must be a function name", f"{at}.function.name")
    return raw


def _tool_choice(raw: Any, tools: List[Dict[str, Any]]) -> Union[str, Dict[str, Any]]:
    if isinstance(raw, str) and raw in TOOL_CHOICES:
        return raw
    if isinstance(raw, dict) and raw.get("type") == "function":
        function = raw.get("function")
        if (
            set(raw) == {"type", "function"}
            and isinstance(function, dict)
            and set(function) == {"name"}
            and isinstance(function["name"], str)
            and function["name"] in {t["function"]["name"] for t in tools}
        ):
            return raw
    raise _bad("must be none, auto, required or one of the tools", "tool_choice")


def _response_format(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict) and raw.get("type") == "json_schema":
        raise GatewayError.of(
            "unsupported_setting",
            "JSON schema mode is not supported",
            field="response_format.type",
        )
    if not isinstance(raw, dict) or set(raw) != {"type"}:
        raise _bad("must be an object with a type", "response_format")
    kind = raw["type"]
    if kind not in ("json_object", "text"):
        raise _bad("must be json_object or text", "response_format")
    return {"type": kind}


def _bounds(body: Dict[str, Any], claims: PinClaims) -> Tuple[int, Union[int, float]]:
    """The call's output and time bounds: the pin's, or lower."""
    max_tokens = body.get("max_tokens")
    if max_tokens is None:
        max_tokens = claims.max_output_tokens
    if not is_whole(max_tokens) or max_tokens <= 0:
        raise _bad("must be a positive whole number", "max_tokens")
    if max_tokens > claims.max_output_tokens:
        raise _over("max_tokens", claims.max_output_tokens)

    timeout = body.get("timeout_seconds")
    if timeout is None:
        timeout = claims.timeout_seconds
    if not is_number(timeout) or timeout <= 0:
        raise _bad("must be a positive number", "timeout_seconds")
    if timeout > claims.timeout_seconds:
        raise _over("timeout_seconds", claims.timeout_seconds)
    return max_tokens, timeout


def _check_fields(body: Dict[str, Any], claims: PinClaims) -> None:
    for name in body:
        if name in FIELDS:
            continue
        if name in UNSUPPORTED_CONTROLS:
            raise GatewayError.of(
                "unsupported_setting",
                "is fixed by the pin or not supported on this route",
                field=str(name),
            )
        raise _bad("is not a field of a completion request", str(name))
    if "model" in body and body["model"] != claims.route:
        raise _bad("must equal the pinned model", "model")


def parse(body: Dict[str, Any], claims: PinClaims) -> CompletionRequest:
    """A validated completion request, or the ``GatewayError`` that refuses it."""
    _check_fields(body, claims)
    messages = _messages(body.get("messages"), claims.provider)
    tools = _tools(body["tools"]) if body.get("tools") is not None else None
    choice = None
    if body.get("tool_choice") is not None:
        if tools is None:
            raise _bad("needs tools", "tool_choice")
        choice = _tool_choice(body["tool_choice"], tools)
    fmt = None
    if body.get("response_format") is not None:
        fmt = _response_format(body["response_format"])
    max_tokens, timeout = _bounds(body, claims)
    return CompletionRequest(
        messages=messages,
        tools=tools,
        tool_choice=choice,
        response_format=fmt,
        max_tokens=max_tokens,
        timeout_seconds=timeout,
    )
