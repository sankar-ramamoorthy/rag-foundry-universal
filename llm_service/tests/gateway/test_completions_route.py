"""POST /v1/chat/completions end to end, against the mock provider (spec 022;
slice 2 criteria 1 to 4, 8, 9, 14 to 17).

Every refusal sends nothing, and every call reaches the provider at most once.
"""

import time

import pytest

from src.gateway import completion_request, completions, connections, pins
from tests.gateway.conftest import (
    ADMIN,
    CALLER,
    ENDPOINT_KEY,
    provider_config,
    use_registry,
)
from tests.gateway.mock_provider import completion, tool_call

URL = "/v1/chat/completions"
SETTINGS = "/v1/gateway/admin/settings"
HELLO = {"messages": [{"role": "user", "content": "hello"}]}


def error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    return body


def never_sent(response, served, status, code):
    body = error(response, status, code)
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert body["foundry"]["provider_status"] is None
    assert served.provider.requests == []
    return body


def approve(served, **entry):
    response = served.client.put(SETTINGS, json={"approve": [entry]}, headers=ADMIN)
    assert response.status_code == 200, response.text


# ------------------------------------------------------------ access and pins


def test_the_caller_token_is_required(served):
    pin = served.pin()
    for headers in (
        {"X-Foundry-Pin": pin},
        {"Authorization": "Bearer wrong", "X-Foundry-Pin": pin},
        {"Authorization": "Basic abc", "X-Foundry-Pin": pin},
        {
            "Authorization": "Bearer " + "admin-secret-synthetic-0123456789abcdef",
            "X-Foundry-Pin": pin,
        },
    ):
        response = served.client.post(URL, json=HELLO, headers=headers)
        never_sent(response, served, 401, "unauthorized")


def test_a_missing_or_damaged_pin_is_refused(served):
    good = served.pin()
    for header in (None, "", "nonsense", good[:-3] + "AAA", good + "x", "fp1.a.b"):
        headers = dict(CALLER)
        if header is not None:
            headers["X-Foundry-Pin"] = header
        response = served.client.post(URL, json=HELLO, headers=headers)
        never_sent(response, served, 409, "pin_invalid")


def test_an_expired_pin_is_refused(served):
    old = pins.issue("mock", run_seconds=1, now=time.time() - 3600).token

    never_sent(served.call(token=old), served, 409, "pin_expired")


def test_a_revoked_pin_is_refused(served):
    token = served.pin()
    served.client.post("/v1/gateway/admin/revoke", headers=ADMIN)

    never_sent(served.call(token=token), served, 409, "pin_invalid")


def test_a_reconfigured_connection_refuses_its_pins(served, monkeypatch):
    token = served.pin()
    config = provider_config(served.provider.url)
    config["models"]["mock"]["extra_headers"]["X-Tenant"] = "team-b"
    use_registry(monkeypatch, config)

    never_sent(served.call(token=token), served, 409, "pin_connection_changed")


def test_a_withdrawn_approval_refuses_its_pins(served):
    token = served.pin()
    served.client.put(
        SETTINGS, json={"withdraw": [{"kind": "alias", "name": "mock"}]}, headers=ADMIN
    )

    never_sent(served.call(token=token), served, 403, "connection_not_approved")


def test_the_pin_is_checked_before_the_body_is_read(served):
    huge = b" " * 3_000_000  # over the 1 MiB ceiling

    response = served.client.post(
        URL, content=huge, headers={**CALLER, "X-Foundry-Pin": "garbage"}
    )

    never_sent(response, served, 409, "pin_invalid")


def test_a_route_without_an_adapter_is_not_served(served, monkeypatch):
    # Slice 4 gives every supported provider an adapter, so the refusal is shown by
    # taking one away: a pinned provider with no adapter is refused before sending.
    without = {k: v for k, v in completions.ADAPTERS.items() if k != "ollama"}
    monkeypatch.setattr(completions, "ADAPTERS", without)
    approve(served, kind="alias", name="local")
    body = never_sent(served.call(model="local"), served, 422, "unsupported_provider")
    assert "not available" in body["error"]["message"]


# ------------------------------------------------------------ request limits


def test_a_body_over_the_pins_ceiling_is_a_413_with_the_limit(served):
    served.client.put(
        SETTINGS, json={"ceilings": {"max_request_bytes": 2000}}, headers=ADMIN
    )
    token = served.pin()  # carries the lowered ceiling
    big = {"messages": [{"role": "user", "content": "x" * 3000}]}

    body = never_sent(served.call(big, token=token), served, 413, "request_too_large")

    assert body["error"]["limit"] == 2000


def test_a_chunked_body_is_bounded_too(served):
    served.client.put(
        SETTINGS, json={"ceilings": {"max_request_bytes": 2000}}, headers=ADMIN
    )
    token = served.pin()

    def pieces():
        for _ in range(100):
            yield b" " * 1000  # chunked: no Content-Length

    response = served.client.post(
        URL, content=pieces(), headers={**CALLER, "X-Foundry-Pin": token}
    )

    never_sent(response, served, 413, "request_too_large")


def test_a_body_that_is_not_json_is_refused(served):
    response = served.client.post(
        URL, content=b"{not json", headers={**CALLER, "X-Foundry-Pin": served.pin()}
    )

    body = never_sent(response, served, 422, "invalid_request")
    assert body["error"]["field"] == "body"


@pytest.mark.parametrize(
    "payload, status, code, field",
    [
        ({"messages": []}, 422, "invalid_request", "messages"),
        (
            {"messages": [{"role": "user", "content": [{"type": "image_url"}]}]},
            422,
            "unsupported_content",
            "messages[0].content[0].type",
        ),
        ({**HELLO, "temperature": 0.1}, 422, "unsupported_setting", "temperature"),
        ({**HELLO, "stream": True}, 422, "unsupported_setting", "stream"),
        (
            {**HELLO, "response_format": {"type": "json_schema"}},
            422,
            "unsupported_setting",
            "response_format.type",
        ),
        ({**HELLO, "model": "openai/another"}, 422, "invalid_request", "model"),
        ({**HELLO, "max_tokens": 10**9}, 422, "over_ceiling", "max_tokens"),
        ({**HELLO, "timeout_seconds": 301}, 422, "over_ceiling", "timeout_seconds"),
        ({**HELLO, "unknown": 1}, 422, "invalid_request", "unknown"),
    ],
)
def test_each_refusal_names_its_field_and_sends_nothing(
    served, payload, status, code, field
):
    body = never_sent(served.call(payload), served, status, code)

    assert body["error"]["field"] == field


def test_an_over_ceiling_call_value_states_the_limit(served):
    body = never_sent(served.call({"max_tokens": 9000}), served, 422, "over_ceiling")

    assert body["error"]["limit"] == 8192


# ------------------------------------------------------------- the good path


def test_a_call_reaches_the_provider_once_and_returns_its_answer(served):
    served.provider.reply_with(
        {
            "json": completion(
                "the answer",
                usage={"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            )
        }
    )

    response = served.call()

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "openai/mock-model"
    assert "usage" not in body
    assert body["choices"] == [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "the answer"},
            "finish_reason": "stop",
        }
    ]
    assert body["foundry"] == {
        "provider_attempt": "response_received",
        "provider_status": 200,
        "provider_finish_reason": "stop",
        "usage": {
            "source": "provider",
            "input_tokens": 5,
            "output_tokens": 3,
            "cache_read_tokens": None,
            "cache_write_tokens": None,
            "reasoning_tokens": None,
        },
        "connection": "mock",
        "model": "openai/mock-model",
        "continuation": None,
    }
    (seen,) = served.provider.requests
    assert seen["path"] == "/v1/chat/completions"
    assert seen["json"]["model"] == "mock-model"
    assert seen["headers"]["authorization"] == f"Bearer {ENDPOINT_KEY}"


def test_the_pinned_settings_reach_the_provider(served):
    token = served.pin(settings={"temperature": 0.3, "seed": 5})

    assert served.call(token=token).status_code == 200

    sent = served.provider.requests[0]["json"]
    assert (sent["temperature"], sent["seed"]) == (0.3, 5)


def test_a_missing_usage_and_finish_reason_are_unknown_and_null(served):
    served.provider.reply_with({"json": completion(drop_usage=True, drop_finish=True)})

    body = served.call().json()

    assert body["choices"][0]["finish_reason"] is None
    assert body["foundry"]["provider_finish_reason"] is None
    assert body["foundry"]["usage"]["source"] == "unknown"
    assert body["foundry"]["usage"]["input_tokens"] is None


def test_a_truncated_tool_call_is_length_and_keeps_the_original_reason(served):
    served.provider.reply_with(
        {
            "json": completion(
                None, tool_calls=[tool_call(arguments='{"p":')], finish="length"
            )
        }
    )

    body = served.call({"tools": [TOOL]}).json()

    assert body["choices"][0]["finish_reason"] == "length"
    assert body["foundry"]["provider_finish_reason"] == "length"
    assert (
        body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
        == '{"p":'
    )


TOOL = {
    "type": "function",
    "function": {"name": "read_file", "parameters": {"type": "object"}},
}


def test_a_two_turn_tool_exchange_round_trips_continuation_data(served):
    thought = "synthetic-reasoning-token-7781"
    served.provider.reply_with(
        {
            "json": completion(
                None,
                tool_calls=[tool_call("read_file", '{"path":"a"}', "call_77")],
                finish="tool_calls",
                message_extra={"reasoning_content": thought},
            )
        },
        {"json": completion("all done")},
    )
    token = served.pin()

    first = served.call({"tools": [TOOL]}, token=token).json()

    assert first["choices"][0]["finish_reason"] == "tool_calls"
    assert first["foundry"]["continuation"] == {"reasoning_content": thought}
    assert thought not in str(first["choices"])
    assistant = {
        "role": "assistant",
        "content": first["choices"][0]["message"]["content"],
        "tool_calls": first["choices"][0]["message"]["tool_calls"],
        "foundry": {"continuation": first["foundry"]["continuation"]},
    }
    second = served.call(
        {
            "tools": [TOOL],
            "messages": [
                {"role": "user", "content": "read it"},
                assistant,
                {"role": "tool", "tool_call_id": "call_77", "content": "file text"},
            ],
        },
        token=token,
    )

    assert second.status_code == 200, second.text
    assert second.json()["choices"][0]["message"]["content"] == "all done"
    assert len(served.provider.requests) == 2
    wire = served.provider.requests[1]["json"]["messages"][1]
    assert wire["reasoning_content"] == thought
    assert "foundry" not in wire
    assert wire["tool_calls"][0]["id"] == "call_77"


def test_a_lower_max_tokens_reaches_the_provider(served):
    served.call({"max_tokens": 64})

    assert served.provider.requests[0]["json"]["max_tokens"] == 64


def test_a_lower_call_timeout_takes_effect(served):
    served.provider.reply_with({"hang": True})

    started = time.monotonic()
    response = served.call({"timeout_seconds": 0.5})

    assert time.monotonic() - started < 3
    body = error(response, 504, "provider_timeout")
    assert body["foundry"]["provider_attempt"] == "possibly_sent"
    assert len(served.provider.requests) == 1
    assert served.provider.client_gone.wait(2)


def test_the_pinned_timeout_is_the_default_deadline(served):
    served.provider.reply_with({"hang": True})
    token = served.pin(timeout_seconds=0.5)

    started = time.monotonic()
    response = served.call(token=token)

    assert time.monotonic() - started < 3
    error(response, 504, "provider_timeout")


def test_a_reply_that_trickles_is_cut_off_at_the_call_deadline(served):
    served.provider.reply_with(
        {"body": b'{"choices": []}', "trickle": [(b" ", 0.2)] * 20}
    )

    started = time.monotonic()
    response = served.call({"timeout_seconds": 0.8})

    assert time.monotonic() - started < 3
    body = error(response, 504, "provider_timeout")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200


# ------------------------------------------------------- provider failures


@pytest.mark.parametrize("status", [429, 500, 503, 401, 404])
def test_a_provider_error_status_is_one_attempt_and_a_502(served, status):
    served.provider.reply_with({"status": status, "json": {"error": {"message": "x"}}})

    body = error(served.call(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == status
    assert len(served.provider.requests) == 1


def test_a_redirect_is_not_followed(served):
    served.provider.reply_with({"redirect": "/elsewhere"})

    body = error(served.call(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 307
    assert [r["path"] for r in served.provider.requests] == ["/v1/chat/completions"]


def test_a_hang_up_is_unreachable_and_possibly_sent(served):
    served.provider.reply_with({"close": True})

    body = error(served.call(), 502, "provider_unreachable")

    assert body["foundry"]["provider_attempt"] == "possibly_sent"
    assert len(served.provider.requests) == 1


def test_a_refused_connection_is_not_sent(served, monkeypatch, network):
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    network.allow("127.0.0.1", port)
    config = provider_config(served.provider.url)
    config["models"]["mock"]["api_base"] = f"http://127.0.0.1:{port}/v1"
    use_registry(monkeypatch, config)
    approve(served, kind="alias", name="mock")

    body = error(served.call(), 502, "provider_unreachable")

    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert served.provider.requests == []


def test_a_400_with_an_overflow_signal_is_context_exceeded(served):
    served.provider.reply_with(
        {"status": 400, "json": {"error": {"code": "context_length_exceeded"}}}
    )

    body = error(served.call(), 502, "context_exceeded")

    assert body["foundry"]["provider_status"] == 400
    assert body["foundry"]["provider_attempt"] == "response_received"


def test_any_other_400_is_a_provider_error(served):
    served.provider.reply_with({"status": 400, "json": {"error": {"message": "bad"}}})

    body = error(served.call(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 400


def test_a_malformed_success_reply_is_a_provider_error_with_its_usage(served):
    served.provider.reply_with(
        {
            "json": {
                "choices": "nope",
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            }
        }
    )

    body = error(served.call(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 4


def test_a_reply_over_the_size_limit_is_refused(served):
    token = served.pin(max_output_tokens=1)
    served.provider.reply_with({"body": b" " * 400_000})

    body = error(served.call(token=token), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"


def test_a_reply_that_is_not_utf8_is_a_provider_error(served):
    served.provider.reply_with({"body": b"\xff\xfe\xfd"})

    error(served.call(), 502, "provider_error")


# ------------------------------------------------- no second resolution


class Counting:
    def __init__(self, real):
        self.real = real
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.real()


def test_a_call_reads_the_registry_once(served, monkeypatch):
    token = served.pin()
    counter = Counting(connections.get_registry)
    monkeypatch.setattr(connections, "get_registry", counter)

    assert served.call(token=token).status_code == 200

    assert counter.calls == 1


def test_the_request_goes_to_the_verified_address_even_if_the_registry_changes(
    served, monkeypatch
):
    token = served.pin()
    real_parse = completion_request.parse

    def parse_then_repoint(body, claims):
        result = real_parse(body, claims)
        config = provider_config("http://127.0.0.1:9")  # nowhere: would be refused
        config["models"]["mock"]["model"] = "openai/swapped-model"
        use_registry(monkeypatch, config)
        return result

    monkeypatch.setattr(completion_request, "parse", parse_then_repoint)

    response = served.call(token=token)

    assert response.status_code == 200, response.text
    (seen,) = served.provider.requests
    assert seen["json"]["model"] == "mock-model"


def test_the_pinned_model_is_sent_after_the_alias_is_repointed(served, monkeypatch):
    token = served.pin()
    config = provider_config(served.provider.url)
    config["models"]["mock"]["model"] = "openai/other-model"  # same address
    use_registry(monkeypatch, config)

    response = served.call(token=token)

    assert response.status_code == 200, response.text
    assert served.provider.requests[0]["json"]["model"] == "mock-model"
    assert response.json()["model"] == "openai/mock-model"


def test_an_endpoint_pin_sends_its_model_not_the_probe(served):
    token = served.pin("mockep/chosen-model")

    served.call(token=token)

    assert served.provider.requests[0]["json"]["model"] == "chosen-model"


def test_rotated_credentials_are_used_without_a_new_pin(served, monkeypatch):
    token = served.pin()
    config = provider_config(served.provider.url)
    config["models"]["mock"]["api_key"] = "rotated-synthetic-key"
    config["models"]["mock"]["extra_headers"]["X-Api-Token"] = "rotated-header"
    use_registry(monkeypatch, config)

    assert served.call(token=token).status_code == 200

    headers = served.provider.requests[0]["headers"]
    assert headers["authorization"] == "Bearer rotated-synthetic-key"
    assert headers["x-api-token"] == "rotated-header"
