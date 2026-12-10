"""Completion request validation (spec 022 FR-006, FR-011, FR-013, FR-041, FR-044,
FR-051; slice 2 criteria 2, 3, 4).

Every refusal is a 422 or 413 that names its field and happens before anything is
sent, so these tests need no provider.
"""

import asyncio
import json
from typing import Any, Dict

import pytest

from src.gateway import body as bodies
from src.gateway import completion_request
from src.gateway.errors import GatewayError
from src.gateway.pins import PinClaims

ROUTE = "openai/mock-model"


def claims(**over: Any) -> PinClaims:
    values: Dict[str, Any] = dict(  # noqa: C408
        pin_id="pin-1",
        issued_at=0,
        expires_at=10**10,
        identity_kind="alias",
        name="mock",
        route=ROUTE,
        provider="openai",
        kind="hosted",
        fingerprint="f" * 64,
        approval_id="a1",
        settings={},
        max_output_tokens=8192,
        timeout_seconds=300,
        max_request_bytes=1048576,
        run_seconds=300,
    )
    values.update(over)
    return PinClaims(**values)


def parse(body: Dict[str, Any], **over: Any):
    return completion_request.parse(body, claims(**over))


def refused(body: Dict[str, Any], code: str, field: str, **over: Any) -> GatewayError:
    with pytest.raises(GatewayError) as caught:
        parse(body, **over)
    assert caught.value.code == code, caught.value.message
    assert caught.value.field == field
    assert caught.value.provider_attempt == "not_sent"
    return caught.value


USER = {"role": "user", "content": "hello"}


def msgs(*messages: Dict[str, Any]) -> Dict[str, Any]:
    return {"messages": list(messages)}


# ------------------------------------------------------------------ the minimum


def test_a_plain_request_takes_the_pinned_bounds():
    request = parse(msgs(USER))

    assert request.messages == [{"role": "user", "content": "hello"}]
    assert request.max_tokens == 8192
    assert request.timeout_seconds == 300
    assert request.tools is None and request.tool_choice is None
    assert request.response_format is None


def test_messages_are_required():
    refused({}, "invalid_request", "messages")
    refused({"messages": []}, "invalid_request", "messages")
    refused({"messages": "hi"}, "invalid_request", "messages")
    refused({"messages": {"role": "user"}}, "invalid_request", "messages")


def test_the_model_field_must_equal_the_pinned_model():
    assert parse({**msgs(USER), "model": ROUTE}).messages
    refused({**msgs(USER), "model": "openai/other"}, "invalid_request", "model")
    refused({**msgs(USER), "model": 5}, "invalid_request", "model")
    refused({**msgs(USER), "model": "mock-model"}, "invalid_request", "model")


def test_unknown_fields_are_refused_by_name():
    refused({**msgs(USER), "frobnicate": 1}, "invalid_request", "frobnicate")


@pytest.mark.parametrize(
    "name",
    ["temperature", "top_p", "seed", "reasoning", "context_window", "stream", "n"],
)
def test_a_fixed_or_unsupported_control_is_refused_by_name(name):
    refused({**msgs(USER), name: 1}, "unsupported_setting", name)


# --------------------------------------------------------------- the bounds


def test_a_lower_max_tokens_and_timeout_take_effect():
    request = parse({**msgs(USER), "max_tokens": 100, "timeout_seconds": 2.5})

    assert request.max_tokens == 100
    assert request.timeout_seconds == 2.5


def test_the_pinned_bounds_themselves_are_allowed():
    request = parse({**msgs(USER), "max_tokens": 8192, "timeout_seconds": 300})

    assert (request.max_tokens, request.timeout_seconds) == (8192, 300)


def test_a_higher_max_tokens_is_over_the_ceiling_not_reduced():
    err = refused({**msgs(USER), "max_tokens": 8193}, "over_ceiling", "max_tokens")
    assert err.limit == 8192


def test_a_higher_timeout_is_over_the_ceiling_not_reduced():
    err = refused(
        {**msgs(USER), "timeout_seconds": 300.5}, "over_ceiling", "timeout_seconds"
    )
    assert err.limit == 300


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "5", None, [1]])
def test_max_tokens_must_be_a_positive_whole_number(value):
    body = {**msgs(USER), "max_tokens": value}
    if value is None:
        assert parse(body).max_tokens == 8192  # null means the pinned maximum
        return
    refused(body, "invalid_request", "max_tokens")


@pytest.mark.parametrize("value", [0, -1, True, "5", [1], float("nan"), float("inf")])
def test_the_timeout_must_be_a_positive_finite_number(value):
    refused(
        {**msgs(USER), "timeout_seconds": value}, "invalid_request", "timeout_seconds"
    )


def test_a_huge_integer_timeout_is_over_the_ceiling_not_a_crash():
    refused(
        {**msgs(USER), "timeout_seconds": 10**400}, "over_ceiling", "timeout_seconds"
    )
    refused({**msgs(USER), "max_tokens": 10**400}, "over_ceiling", "max_tokens")


# ---------------------------------------------------------------- messages


@pytest.mark.parametrize("role", ["system", "user", "assistant"])
def test_text_messages_of_each_role_pass(role):
    assert parse(msgs({"role": role, "content": "text"})).messages[0]["role"] == role


def test_an_unknown_role_is_refused():
    refused(
        msgs({"role": "wizard", "content": "x"}), "invalid_request", "messages[0].role"
    )
    refused(msgs({"content": "x"}), "invalid_request", "messages[0].role")
    refused({"messages": ["hello"]}, "invalid_request", "messages[0]")


def test_a_message_may_have_a_name():
    parse(msgs({"role": "user", "content": "x", "name": "bob"}))
    refused(
        msgs({"role": "user", "content": "x", "name": 5}),
        "invalid_request",
        "messages[0].name",
    )


def test_an_unknown_message_key_is_refused_not_dropped():
    refused(
        msgs({"role": "user", "content": "x", "audio": {}}),
        "invalid_request",
        "messages[0].audio",
    )


def test_text_parts_pass_through():
    parts = [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]

    assert (
        parse(msgs({"role": "user", "content": parts})).messages[0]["content"] == parts
    )


@pytest.mark.parametrize(
    "part",
    [
        {"type": "image_url", "image_url": {"url": "https://example.invalid/a.png"}},
        {"type": "input_audio", "input_audio": {"data": "x", "format": "wav"}},
        {"type": "file", "file": {"file_id": "f"}},
        {"type": "video_url", "video_url": {"url": "https://example.invalid/v"}},
    ],
)
def test_non_text_parts_are_unsupported_content(part):
    refused(
        msgs({"role": "user", "content": [{"type": "text", "text": "a"}, part]}),
        "unsupported_content",
        "messages[0].content[1].type",
    )


def test_a_part_without_a_type_or_with_extras_is_refused():
    refused(
        msgs({"role": "user", "content": [{"text": "a"}]}),
        "invalid_request",
        "messages[0].content[0].type",
    )
    refused(
        msgs({"role": "user", "content": [{"type": "text", "text": 5}]}),
        "invalid_request",
        "messages[0].content[0].text",
    )
    refused(
        msgs({"role": "user", "content": [{"type": "text", "text": "a", "url": "x"}]}),
        "invalid_request",
        "messages[0].content[0].url",
    )


def test_content_must_be_text_or_a_list_of_text_parts():
    refused(
        msgs({"role": "user", "content": 5}), "invalid_request", "messages[0].content"
    )
    refused(
        msgs({"role": "user", "content": None}),
        "invalid_request",
        "messages[0].content",
    )
    refused(
        msgs({"role": "user", "content": {"a": 1}}),
        "invalid_request",
        "messages[0].content",
    )
    refused(msgs({"role": "user"}), "invalid_request", "messages[0].content")


def test_a_url_in_text_is_just_text():
    parse(msgs({"role": "user", "content": "see https://example.invalid/x.png"}))


# ------------------------------------------------------------- tool exchange

CALL = {
    "id": "c1",
    "type": "function",
    "function": {"name": "read_file", "arguments": "{}"},
}


def test_an_assistant_tool_call_and_its_result_pass():
    request = parse(
        msgs(
            USER,
            {"role": "assistant", "content": None, "tool_calls": [CALL]},
            {"role": "tool", "tool_call_id": "c1", "content": "result"},
        )
    )

    assert request.messages[1]["tool_calls"] == [CALL]
    assert request.messages[2] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "result",
    }


def test_null_content_is_for_an_assistant_with_tool_calls_only():
    refused(
        msgs({"role": "assistant", "content": None}),
        "invalid_request",
        "messages[0].content",
    )


def test_tool_calls_belong_to_assistant_messages():
    refused(
        msgs({"role": "user", "content": "x", "tool_calls": [CALL]}),
        "invalid_request",
        "messages[0].tool_calls",
    )


@pytest.mark.parametrize(
    "call, field",
    [
        ("x", "messages[0].tool_calls[0]"),
        ({**CALL, "type": "code"}, "messages[0].tool_calls[0].type"),
        ({**CALL, "id": 5}, "messages[0].tool_calls[0].id"),
        (
            {**CALL, "function": {"name": "f", "arguments": {"a": 1}}},
            "messages[0].tool_calls[0].function.arguments",
        ),
        (
            {**CALL, "function": {"arguments": "{}"}},
            "messages[0].tool_calls[0].function.name",
        ),
        ({**CALL, "extra": 1}, "messages[0].tool_calls[0].extra"),
    ],
)
def test_malformed_tool_calls_are_refused(call, field):
    refused(
        msgs({"role": "assistant", "content": None, "tool_calls": [call]}),
        "invalid_request",
        field,
    )


def test_a_tool_result_needs_its_call_id():
    refused(
        msgs({"role": "tool", "content": "r"}),
        "invalid_request",
        "messages[0].tool_call_id",
    )
    refused(
        msgs({"role": "user", "content": "r", "tool_call_id": "c"}),
        "invalid_request",
        "messages[0].tool_call_id",
    )


TOOL = {
    "type": "function",
    "function": {"name": "read_file", "parameters": {"type": "object"}},
}


def test_tools_and_tool_choice_pass_through_unrepaired():
    request = parse({**msgs(USER), "tools": [TOOL], "tool_choice": "auto"})
    assert request.tools == [TOOL]
    assert request.tool_choice == "auto"

    named = {"type": "function", "function": {"name": "read_file"}}
    assert (
        parse({**msgs(USER), "tools": [TOOL], "tool_choice": named}).tool_choice
        == named
    )


@pytest.mark.parametrize(
    "tools, field",
    [
        ("x", "tools"),
        ([], "tools"),
        (["x"], "tools[0]"),
        ([{"type": "retrieval"}], "tools[0].type"),
        ([{"type": "function"}], "tools[0].function"),
        (
            [{"type": "function", "function": {"description": "d"}}],
            "tools[0].function.name",
        ),
        ([{"type": "function", "function": {"name": 5}}], "tools[0].function.name"),
    ],
)
def test_malformed_tools_are_refused(tools, field):
    refused({**msgs(USER), "tools": tools}, "invalid_request", field)


@pytest.mark.parametrize(
    "choice",
    ["sometimes", 5, {"type": "function"}, {"type": "x", "function": {"name": "f"}}],
)
def test_malformed_tool_choice_is_refused(choice):
    refused(
        {**msgs(USER), "tools": [TOOL], "tool_choice": choice},
        "invalid_request",
        "tool_choice",
    )


def test_tool_choice_needs_tools():
    refused({**msgs(USER), "tool_choice": "auto"}, "invalid_request", "tool_choice")


def test_a_named_tool_choice_must_be_one_of_the_tools():
    named = {"type": "function", "function": {"name": "other"}}
    refused(
        {**msgs(USER), "tools": [TOOL], "tool_choice": named},
        "invalid_request",
        "tool_choice",
    )


# --------------------------------------------------------- response format


def test_json_object_mode_is_supported():
    request = parse({**msgs(USER), "response_format": {"type": "json_object"}})

    assert request.response_format == {"type": "json_object"}


def test_json_schema_mode_is_unsupported():
    refused(
        {
            **msgs(USER),
            "response_format": {"type": "json_schema", "json_schema": {"name": "x"}},
        },
        "unsupported_setting",
        "response_format.type",
    )


@pytest.mark.parametrize(
    "value", ["json_object", {"type": "xml"}, {}, {"type": "json_object", "x": 1}]
)
def test_malformed_response_format_is_refused(value):
    refused(
        {**msgs(USER), "response_format": value}, "invalid_request", "response_format"
    )


# ------------------------------------------------------------ continuation


def assistant(**foundry: Any) -> Dict[str, Any]:
    return {
        "role": "assistant",
        "content": "x",
        "foundry": foundry,
    }


def test_continuation_data_is_carried_unchanged():
    data = {"reasoning_content": "synthetic-continuation"}

    request = parse(msgs(USER, assistant(continuation=data)))

    assert request.messages[1]["continuation"] == data
    assert "foundry" not in request.messages[1]


@pytest.mark.parametrize(
    "foundry, field",
    [
        ({"other": 1}, "messages[1].foundry.other"),
        ({"continuation": "text"}, "messages[1].foundry.continuation"),
        (
            {"continuation": {"unknown": "x"}},
            "messages[1].foundry.continuation.unknown",
        ),
        (
            {"continuation": {"reasoning_content": 5}},
            "messages[1].foundry.continuation.reasoning_content",
        ),
    ],
)
def test_malformed_continuation_is_refused(foundry, field):
    refused(msgs(USER, assistant(**foundry)), "invalid_request", field)


def test_continuation_belongs_to_assistant_messages():
    refused(
        msgs({"role": "user", "content": "x", "foundry": {"continuation": {}}}),
        "invalid_request",
        "messages[0].foundry",
    )


def test_foundry_must_be_an_object():
    refused(
        msgs(USER, {"role": "assistant", "content": "x", "foundry": []}),
        "invalid_request",
        "messages[1].foundry",
    )


# -------------------------------------------------- bounded body reading


class FakeRequest:
    def __init__(self, chunks, declared=None):
        self.headers = {} if declared is None else {"content-length": str(declared)}
        self._chunks = chunks
        self.consumed = 0

    async def stream(self):
        for chunk in self._chunks:
            self.consumed += 1
            yield chunk


def read(request, limit):
    return asyncio.run(bodies.json_object(request, limit))


def test_the_reader_stops_at_the_pinned_limit_not_the_control_limit():
    chunk = b" " * 1000
    request = FakeRequest([chunk] * 100_000)

    with pytest.raises(GatewayError) as caught:
        read(request, 5000)

    assert caught.value.code == "request_too_large"
    assert caught.value.limit == 5000
    assert request.consumed <= 5000 // len(chunk) + 2


def test_a_body_at_the_limit_is_accepted_and_one_byte_over_is_not():
    document = json.dumps({"a": "x" * 100}).encode()
    assert read(FakeRequest([document]), len(document))["a"].startswith("x")
    with pytest.raises(GatewayError) as caught:
        read(FakeRequest([document]), len(document) - 1)
    assert caught.value.code == "request_too_large"


def test_a_declared_length_over_the_limit_is_refused_unread():
    request = FakeRequest([b"{}"], declared=100)

    with pytest.raises(GatewayError):
        read(request, 99)

    assert request.consumed == 0


def test_a_length_that_understates_the_body_does_not_help():
    request = FakeRequest([b" " * 100] * 1000, declared=3)

    with pytest.raises(GatewayError):
        read(request, 500)

    assert request.consumed <= 6


@pytest.mark.parametrize(
    "raw", [b"[1]", b"5", b"not json", b'{"a": NaN}', b'{"a": 1e999}', b"\xff\xfe"]
)
def test_a_body_that_is_not_a_json_object_is_refused(raw):
    with pytest.raises(GatewayError) as caught:
        read(FakeRequest([raw]), 1000)

    assert caught.value.code == "invalid_request"
    assert caught.value.field == "body"


def test_deeply_nested_json_is_refused_not_a_crash():
    raw = b"[" * 100_000 + b"]" * 100_000

    with pytest.raises(GatewayError) as caught:
        read(FakeRequest([raw]), 10**6)

    assert caught.value.code == "invalid_request"
