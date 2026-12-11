"""Reading the provider's raw reply (spec 022 FR-011, FR-015, FR-016, FR-031,
FR-033, FR-046, FR-050; slice 2 criteria 12, 14, 15, 16, 17).

Usage and finish reason come from the provider's own JSON, never from a library's
normalised copy. Malformed or unexpected replies become controlled errors that say
nothing the provider said.
"""

import json
from typing import Any

import pytest

from src.gateway import openai_route, profiles
from src.gateway.errors import GatewayError
from src.gateway.transport import Reply
from tests.gateway.mock_provider import completion, tool_call

MARKER = "provider-marker-never-echoed-0123"


def reply(body: Any, status: int = 200) -> Reply:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return Reply(status=status, body=raw)


def read(body: Any, status: int = 200):
    return openai_route.interpret(reply(body, status))


def fails(body: Any, status: int = 200) -> GatewayError:
    with pytest.raises(GatewayError) as caught:
        read(body, status)
    return caught.value


def usage_of(**fields: Any):
    return read(completion(usage=fields)).usage


# ------------------------------------------------------------------ the reply


def test_a_plain_answer():
    result = read(completion("hello there"))

    assert result.message == {"role": "assistant", "content": "hello there"}
    assert result.finish_reason == "stop"
    assert result.provider_finish_reason == "stop"
    assert result.continuation is None
    assert result.usage == {
        "source": "provider",
        "input_tokens": 11,
        "output_tokens": 7,
        "cache_read_tokens": None,
        "cache_write_tokens": None,
        "reasoning_tokens": None,
    }


def test_tool_calls_are_returned_with_their_arguments_unrepaired():
    broken = '{"path":  "a'  # a truncated call, as the provider sent it
    result = read(
        completion(None, tool_calls=[tool_call(arguments=broken)], finish="length")
    )

    assert result.message["content"] is None
    (call,) = result.message["tool_calls"]
    assert call == {
        "id": "call_1",
        "type": "function",
        "function": {"name": "read_file", "arguments": broken},
    }


def test_a_call_without_an_identifier_gets_one():
    bare = {"type": "function", "function": {"name": "f", "arguments": "{}"}}
    result = read(completion(None, tool_calls=[bare, dict(bare)], finish="tool_calls"))

    ids = [c["id"] for c in result.message["tool_calls"]]
    assert all(isinstance(i, str) and i for i in ids)
    assert len(set(ids)) == 2


def test_arguments_given_as_an_object_become_json_text():
    odd = {
        "id": "c",
        "type": "function",
        "function": {"name": "f", "arguments": {"a": 1}},
    }

    call = read(completion(None, tool_calls=[odd], finish="tool_calls")).message[
        "tool_calls"
    ][0]

    assert json.loads(call["function"]["arguments"]) == {"a": 1}
    assert isinstance(call["function"]["arguments"], str)


def test_reasoning_content_is_continuation_data_outside_the_answer():
    result = read(completion("x", message_extra={"reasoning_content": "thought-9"}))

    assert result.continuation == {"reasoning_content": "thought-9"}
    assert "reasoning_content" not in result.message
    assert "thought-9" not in json.dumps(result.message)


TEXT_PROFILES = {
    "openai": (profiles.OPENAI, "reasoning_content"),
    "nvidia_nim": (profiles.NVIDIA_NIM, "reasoning_content"),
    "groq": (profiles.GROQ, "reasoning"),
}


@pytest.mark.parametrize("profile,key", TEXT_PROFILES.values(), ids=list(TEXT_PROFILES))
@pytest.mark.parametrize("value", ["", None])
def test_absent_null_or_empty_reasoning_text_is_no_continuation(profile, key, value):
    for extra in ({key: value}, {}):
        result = openai_route.interpret(
            reply(completion("x", message_extra=extra)), profile
        )

        assert result.continuation is None


@pytest.mark.parametrize("profile,key", TEXT_PROFILES.values(), ids=list(TEXT_PROFILES))
@pytest.mark.parametrize(
    "value", [5, 1.5, True, False, {"a": 1}, {}, ["x"], []], ids=repr
)
def test_reasoning_text_that_is_not_text_is_a_controlled_error(profile, key, value):
    """Finding 3: a present, non-null value of another type used to be dropped, so
    the next turn would have gone back without state the provider may need."""
    body = completion("x", message_extra={key: value})
    body["usage"] = {"prompt_tokens": 4, "completion_tokens": 2}

    with pytest.raises(GatewayError) as caught:
        openai_route.interpret(reply(body), profile)

    error = caught.value
    assert error.code == "provider_error"
    assert error.provider_attempt == "response_received"
    assert error.provider_status == 200
    assert error.usage is not None
    assert error.usage["input_tokens"] == 4 and error.usage["output_tokens"] == 2
    assert repr(value) not in error.message


@pytest.mark.parametrize("profile,key", TEXT_PROFILES.values(), ids=list(TEXT_PROFILES))
def test_valid_reasoning_text_is_still_carried(profile, key):
    result = openai_route.interpret(
        reply(completion("x", message_extra={key: "thought-9"})), profile
    )

    assert result.continuation == {key: "thought-9"}


@pytest.mark.parametrize("profile", [p for p, _ in TEXT_PROFILES.values()])
def test_a_200_with_an_error_and_valid_choices_is_refused(profile):
    """Finding 4: success and error in one reply is not a reply to trust."""
    body = completion("a real looking answer")
    body["error"] = {"message": MARKER, "code": 429, "type": MARKER}
    body["usage"] = {"prompt_tokens": 4, "completion_tokens": 2}

    with pytest.raises(GatewayError) as caught:
        openai_route.interpret(reply(body), profile)

    error = caught.value
    assert error.code == "provider_error"
    assert error.provider_attempt == "response_received"
    assert error.provider_status == 200
    assert error.usage is not None
    assert error.usage["source"] == "provider"
    assert error.usage["input_tokens"] == 4
    assert MARKER not in error.message and MARKER not in repr(error.__dict__)


def test_a_null_error_does_not_spoil_a_good_reply():
    body = completion("fine")
    body["error"] = None

    assert read(body).message["content"] == "fine"


def test_other_fields_of_the_message_are_not_passed_on():
    result = read(
        completion("x", message_extra={"refusal": None, "audio": {"id": "a"}, "z": 1})
    )

    assert result.message == {"role": "assistant", "content": "x"}


def test_a_second_choice_is_not_expected():
    body = completion()
    body["choices"].append(body["choices"][0])

    err = fails(body)

    assert err.code == "provider_error"


# ---------------------------------------------------------------- finish reason


@pytest.mark.parametrize(
    "given, mapped",
    [
        ("stop", "stop"),
        ("length", "length"),
        ("tool_calls", "tool_calls"),
        ("function_call", "tool_calls"),
        ("content_filter", "content_filter"),
        ("eos", None),
        ("max_tokens", None),
        ("STOP", None),
        ("", None),
    ],
)
def test_the_finish_reason_table(given, mapped):
    result = read(completion(finish=given))

    assert result.finish_reason == mapped
    assert result.provider_finish_reason == (given or None)


def test_a_missing_finish_reason_is_null_not_stop():
    result = read(completion(drop_finish=True))

    assert result.finish_reason is None
    assert result.provider_finish_reason is None


@pytest.mark.parametrize("value", [None, 5, True, ["stop"], {"a": 1}])
def test_a_finish_reason_that_is_not_text_is_null(value):
    result = read(completion(finish=value))

    assert (result.finish_reason, result.provider_finish_reason) == (None, None)


@pytest.mark.parametrize("value", ["x" * 65, "bad\nreason", "café", "a\x00b"])
def test_an_odd_finish_reason_is_not_repeated(value):
    result = read(completion(finish=value))

    assert (result.finish_reason, result.provider_finish_reason) == (None, None)


def test_truncation_wins_over_tool_calls():
    result = read(completion(None, tool_calls=[tool_call()], finish="length"))

    assert result.finish_reason == "length"
    assert result.provider_finish_reason == "length"
    assert result.message["tool_calls"]  # the cut-off call is still returned


def test_a_tool_call_reply_that_finished_normally_is_tool_calls():
    result = read(completion(None, tool_calls=[tool_call()], finish="tool_calls"))

    assert result.finish_reason == "tool_calls"


# ------------------------------------------------------------------ usage


def test_cache_and_reasoning_counts_are_a_breakdown_not_added_again():
    got = usage_of(
        prompt_tokens=100,
        completion_tokens=50,
        total_tokens=150,
        prompt_tokens_details={"cached_tokens": 40},
        completion_tokens_details={"reasoning_tokens": 20},
    )

    assert got["source"] == "provider"
    assert (got["input_tokens"], got["output_tokens"]) == (100, 50)
    assert got["cache_read_tokens"] == 40
    assert got["reasoning_tokens"] == 20
    assert got["cache_write_tokens"] is None


def test_a_total_that_disagrees_makes_usage_unknown_and_keeps_the_counts():
    got = usage_of(prompt_tokens=100, completion_tokens=50, total_tokens=151)

    assert got["source"] == "unknown"
    assert (got["input_tokens"], got["output_tokens"]) == (100, 50)


@pytest.mark.parametrize("total", ["150", -150, 150.0, True, [150], {"n": 1}])
def test_a_total_that_is_not_a_count_cannot_be_checked_so_usage_is_unknown(total):
    got = usage_of(prompt_tokens=100, completion_tokens=50, total_tokens=total)

    assert got["source"] == "unknown"
    assert (got["input_tokens"], got["output_tokens"]) == (100, 50)


@pytest.mark.parametrize("absent", [{}, {"total_tokens": None}])
def test_an_absent_total_is_not_a_disagreement(absent):
    got = usage_of(prompt_tokens=100, completion_tokens=50, **absent)

    assert got["source"] == "provider"


def test_one_missing_count_is_unknown_and_keeps_the_other():
    only_input = usage_of(prompt_tokens=100)
    only_output = usage_of(completion_tokens=50)

    assert only_input["source"] == "unknown"
    assert (only_input["input_tokens"], only_input["output_tokens"]) == (100, None)
    assert only_output["source"] == "unknown"
    assert (only_output["input_tokens"], only_output["output_tokens"]) == (None, 50)


def test_no_usage_at_all_is_unknown_with_null_counts_never_zero():
    for body in (completion(drop_usage=True), completion(usage={})):
        got = read(body).usage
        assert got["source"] == "unknown"
        assert all(v is None for k, v in got.items() if k != "source")


@pytest.mark.parametrize("bad", ["many", 11.0, -1, True, None, [1], 10**30])
def test_a_count_that_is_not_a_count_is_null(bad):
    got = usage_of(prompt_tokens=bad, completion_tokens=7)

    assert got["input_tokens"] is None
    assert got["output_tokens"] == 7
    assert got["source"] == "unknown"


def test_zero_is_a_count_when_the_provider_says_so():
    got = usage_of(prompt_tokens=0, completion_tokens=0, total_tokens=0)

    assert got["source"] == "provider"
    assert (got["input_tokens"], got["output_tokens"]) == (0, 0)


@pytest.mark.parametrize("usage", ["lots", 5, [1, 2], True])
def test_usage_that_is_not_an_object_is_unknown(usage):
    got = read(completion(usage=usage)).usage

    assert got["source"] == "unknown"


def test_breakdown_that_is_malformed_is_null_without_failing_the_reply():
    got = usage_of(
        prompt_tokens=1,
        completion_tokens=2,
        prompt_tokens_details="x",
        completion_tokens_details={"reasoning_tokens": "many"},
    )

    assert got["source"] == "provider"
    assert got["cache_read_tokens"] is None and got["reasoning_tokens"] is None


# ---------------------------------------------------- malformed replies (FR-046)


def error_of(raw, status=200):
    err = fails(raw, status)
    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert err.provider_status == status
    text = json.dumps(err.body()) + err.message
    assert MARKER not in text
    return err


MALFORMED = [
    b"",
    b"not json " + MARKER.encode(),
    b"\xff\xfe" + MARKER.encode().ljust(20),
    b'{"choices": [{"finish_reason": "stop"}], "x": NaN}',
    b'{"x": 1e999}',
    b"[" * 50_000 + b"]" * 50_000,
    json.dumps("a string " + MARKER).encode(),
    json.dumps([MARKER]).encode(),
    json.dumps({"id": MARKER}).encode(),
    json.dumps({"choices": MARKER}).encode(),
    json.dumps({"choices": []}).encode(),
    json.dumps({"choices": [MARKER]}).encode(),
    json.dumps({"choices": [{"finish_reason": "stop"}]}).encode(),
    json.dumps({"choices": [{"message": MARKER}]}).encode(),
    json.dumps({"choices": [{"message": {"content": 5}}]}).encode(),
    json.dumps({"choices": [{"message": {"content": {"a": MARKER}}}]}).encode(),
    json.dumps({"choices": [{"message": {"content": [MARKER]}}]}).encode(),
    json.dumps(
        {"choices": [{"message": {"content": "x", "tool_calls": MARKER}}]}
    ).encode(),
    json.dumps(
        {"choices": [{"message": {"content": "x", "tool_calls": [MARKER]}}]}
    ).encode(),
    json.dumps(
        {"choices": [{"message": {"tool_calls": [{"function": MARKER}]}}]}
    ).encode(),
    json.dumps(
        {"choices": [{"message": {"tool_calls": [{"function": {"arguments": "{}"}}]}}]}
    ).encode(),
    json.dumps(
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [{"function": {"name": "f", "arguments": 5}}]
                    }
                }
            ]
        }
    ).encode(),
    json.dumps(
        {
            "choices": [
                {
                    "message": {
                        "tool_calls": [{"function": {"name": 5, "arguments": "{}"}}]
                    }
                }
            ]
        }
    ).encode(),
]


@pytest.mark.parametrize(
    "raw", MALFORMED, ids=[f"malformed-{i}" for i in range(len(MALFORMED))]
)
def test_a_malformed_success_reply_is_a_controlled_error(raw):
    error_of(raw)


def test_a_malformed_reply_still_carries_the_usage_it_stated():
    raw = json.dumps(
        {
            "choices": MARKER,
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
        }
    ).encode()

    err = error_of(raw)

    assert err.usage is not None
    assert err.usage["source"] == "provider"
    assert (err.usage["input_tokens"], err.usage["output_tokens"]) == (3, 4)
    assert err.body()["foundry"]["usage"] == err.usage


def test_a_malformed_reply_without_usage_carries_none():
    err = error_of(json.dumps({"choices": MARKER}).encode())

    assert err.usage is None
    assert "usage" not in err.body()["foundry"]


def test_a_success_status_other_than_200_is_read_the_same_way():
    assert read(completion(), status=201).message["content"] == "synthetic answer"
    error_of(b"", status=204)


# ---------------------------------------------------------------- error statuses


@pytest.mark.parametrize("status", [401, 403, 404, 408, 413, 422, 429, 500, 502, 503])
def test_an_error_status_is_a_provider_error_with_its_status(status):
    body = {"error": {"message": MARKER, "code": "synthetic", "type": "x"}}

    err = error_of(json.dumps(body).encode(), status)

    assert err.status == 502


@pytest.mark.parametrize("raw", [b"", b"<html>" + MARKER.encode(), b"[1]", b"\xff"])
def test_an_error_body_that_is_not_json_is_still_a_provider_error(raw):
    error_of(raw, 500)


def test_a_redirect_is_a_provider_error_that_does_not_name_where_to():
    err = error_of(b"", 307)

    assert "redirect" in err.message


def test_an_error_reply_carries_the_usage_it_stated():
    body = {
        "error": {"message": "x"},
        "usage": {"prompt_tokens": 9, "completion_tokens": 0},
    }

    err = error_of(json.dumps(body).encode(), 500)

    assert err.usage is not None and err.usage["input_tokens"] == 9


# -------------------------------------------------------------- context overflow


def overflow(status: int, body: Any) -> GatewayError:
    err = fails(body, status)
    assert err.provider_attempt == "response_received"
    assert err.provider_status == status
    assert MARKER not in json.dumps(err.body())
    return err


@pytest.mark.parametrize(
    "body",
    [
        {"error": {"code": "context_length_exceeded", "message": "x"}},
        {"error": {"message": "This model's maximum context length is 8192 tokens."}},
        {"error": {"message": "Maximum Context Length exceeded"}},
        {"object": "error", "message": "maximum context length is 4096", "code": 400},
        {"error": "This model's maximum context length is 100 tokens"},
        {"error": {"code": "other", "message": "...context_length_exceeded..."}},
    ],
)
def test_a_400_with_a_recognised_overflow_signal_is_context_exceeded(body):
    err = overflow(400, body)

    assert err.code == "context_exceeded"
    assert err.status == 502


@pytest.mark.parametrize(
    "body",
    [
        {"error": {"message": "invalid context parameter " + MARKER}},
        {"error": {"code": "invalid_api_key", "message": "bad key"}},
        {"error": {"code": "rate_limit"}},
        {"error": {"message": "the context window of your tools is odd"}},
        {"error": {"message": 5}},
        {"error": {"code": ["context_length_exceeded"]}},
        {"error": None},
        {},
        [],
    ],
)
def test_any_other_400_is_a_provider_error_with_status_400(body):
    err = overflow(400, body)

    assert err.code == "provider_error"


@pytest.mark.parametrize("status", [401, 404, 413, 422, 429, 500, 503])
def test_only_a_400_can_be_an_overflow(status):
    err = overflow(status, {"error": {"code": "context_length_exceeded"}})

    assert err.code == "provider_error"


def test_a_400_that_is_not_json_is_a_provider_error():
    assert overflow(400, b"maximum context length").code == "provider_error"


def test_the_overflow_error_carries_usage_when_stated():
    body = {
        "error": {"code": "context_length_exceeded"},
        "usage": {"prompt_tokens": 9000, "completion_tokens": 0},
    }

    err = overflow(400, body)

    assert err.code == "context_exceeded"
    assert err.usage is not None and err.usage["input_tokens"] == 9000
