"""Text a provider escaped as an unpaired surrogate (spec 022, slice 2 correction).

Python's JSON decoder accepts such an escape, but the text cannot be written out
as UTF-8. It is a controlled, sanitized provider error: the status and any usage
the provider stated are kept, nothing is repaired and nothing is repeated.
"""

import json

import pytest

from tests.gateway.mock_provider import completion, tool_call

MARK = "unicode-marker-never-echoed"
LONE_HIGH = "\ud800"
LONE_LOW = "\udc00"
CUT_PAIR = "\ud83d"


def bad_replies():
    yield "content-high", completion(MARK + LONE_HIGH)
    yield "content-low", completion(LONE_LOW + MARK)
    yield "content-cut-pair", completion(MARK + CUT_PAIR + "x")
    yield (
        "tool-arguments-text",
        completion(
            None, tool_calls=[tool_call(arguments='{"a":"' + MARK + '"}' + LONE_HIGH)]
        ),
    )
    yield (
        "tool-arguments-object",
        completion(
            None,
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "f", "arguments": {"a": MARK + LONE_HIGH}},
                }
            ],
        ),
    )
    yield (
        "tool-arguments-object-key",
        completion(
            None,
            tool_calls=[
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "f", "arguments": {MARK + LONE_LOW: 1}},
                }
            ],
        ),
    )
    yield "tool-id", completion(None, tool_calls=[tool_call(ident=MARK + LONE_HIGH)])
    yield "tool-name", completion(None, tool_calls=[tool_call(name=MARK + LONE_HIGH)])
    yield (
        "continuation",
        completion("fine", message_extra={"reasoning_content": MARK + LONE_HIGH}),
    )


CASES = list(bad_replies())


@pytest.mark.parametrize("name,body", CASES, ids=[c[0] for c in CASES])
def test_malformed_unicode_is_a_controlled_provider_error(served, name, body):
    served.provider.reply_with({"json": body})

    response = served.call()

    assert response.status_code == 502, response.text
    reply = response.json()
    assert reply["error"]["code"] == "provider_error"
    assert reply["foundry"]["provider_attempt"] == "response_received"
    assert reply["foundry"]["provider_status"] == 200
    assert reply["foundry"]["usage"]["input_tokens"] == 11  # what it stated
    assert reply["foundry"]["usage"]["output_tokens"] == 7
    assert MARK not in response.text  # nothing repeated
    assert "choices" not in reply  # and no part of the answer passed on
    assert len(served.provider.requests) == 1  # one attempt, no retry


def test_the_error_is_not_a_fault_of_the_gateway(served, caplog):
    served.provider.reply_with({"json": completion(MARK + LONE_HIGH)})

    response = served.call()

    assert response.json()["error"]["code"] != "provider_unreachable"
    assert response.json()["foundry"]["provider_attempt"] != "possibly_sent"
    assert MARK not in caplog.text


def test_missing_usage_stays_unknown_in_the_error(served):
    served.provider.reply_with({"json": completion(LONE_HIGH, drop_usage=True)})

    response = served.call()

    assert response.status_code == 502
    assert "usage" not in response.json()["foundry"]


def test_text_that_is_valid_is_passed_on_unchanged(served):
    text = "naïve café \U0001f600 中文"
    escaped_pair = completion("😀 pair")  # JSON "😀" decodes whole
    served.provider.reply_with({"json": completion(text)}, {"json": escaped_pair})

    first = served.call()
    second = served.call()

    assert first.json()["choices"][0]["message"]["content"] == text
    assert second.json()["choices"][0]["message"]["content"] == "\U0001f600 pair"
    assert json.loads(second.content)["foundry"]["usage"]["source"] == "provider"


def test_a_surrogate_is_never_repaired_or_replaced(served):
    served.provider.reply_with({"json": completion("a" + LONE_HIGH + "b")})

    response = served.call()

    assert response.status_code == 502
    assert "�" not in response.text  # no replacement character
    assert response.json()["error"]["message"] == (
        "the provider's reply contained text that is not valid Unicode"
    )
