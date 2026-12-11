"""The Anthropic Messages route (spec 022, slice 3, task S3-3; criteria 1 to 12, 15,
16 and 18).

Everything runs against the loopback mock provider: no live inference, no spending.
The wire bodies are asserted exactly, because the whole point of this adapter is
that what the runtime meant is what Anthropic receives.
"""

import copy
import gzip
import json
from typing import Any, Dict, List, Optional

import pytest

from src.gateway import anthropic_route, completion_request, connections, pins
from src.gateway.completions import adapter_for
from src.gateway.errors import GatewayError
from tests.gateway.conftest import (
    ADMIN,
    CALLER,
    ENDPOINT_KEY,
    provider_config,
    use_registry,
)

URL = "/v1/chat/completions"
SETTINGS = "/v1/gateway/admin/settings"
HEADER_KEY = "synthetic-header-key-0123456789"
ENV_KEY = "synthetic-env-key-0123456789"
MODEL = "anthropic/claude-haiku-4-5"
SENT_MODEL = "claude-haiku-4-5"
HELLO = [{"role": "user", "content": "hello"}]
WEATHER = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Weather by city",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
    },
}
SEARCH = {"type": "function", "function": {"name": "search"}}


def text(value: str) -> Dict[str, str]:
    return {"type": "text", "text": value}


def message(
    content: Optional[List[Dict[str, Any]]] = None,
    *,
    stop: Any = "end_turn",
    usage: Any = "default",
    drop_usage: bool = False,
) -> Dict[str, Any]:
    body: Dict[str, Any] = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": SENT_MODEL,
        "content": [text("synthetic answer")] if content is None else content,
        "stop_reason": stop,
        "stop_sequence": None,
    }
    if not drop_usage:
        body["usage"] = (
            {"input_tokens": 11, "output_tokens": 7} if usage == "default" else usage
        )
    return body


def tool_use(ident="toolu_1", name="get_weather", args=None):
    return {
        "type": "tool_use",
        "id": ident,
        "name": name,
        "input": {"city": "Oslo"} if args is None else args,
    }


def call(ident="toolu_1", name="get_weather", args='{"city":"Oslo"}'):
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": args},
    }


THINKING = {"type": "thinking", "thinking": "step one", "signature": "sig-AAA=="}
REDACTED = {"type": "redacted_thinking", "data": "opaque-blob-BBB"}


@pytest.fixture()
def a(served, monkeypatch):
    config = provider_config(served.provider.url)
    base = served.provider.url
    config["models"].update(
        {
            "claude": {"model": MODEL, "api_base": base, "api_key": ENDPOINT_KEY},
            "claude-plain": {"model": MODEL, "api_base": base},
            "claude-header": {
                "model": MODEL,
                "api_base": base,
                "api_key": ENDPOINT_KEY,
                "extra_headers": {"X-Api-Key": HEADER_KEY},
            },
            "claude-v": {
                "model": MODEL,
                "api_base": base,
                "api_key": ENDPOINT_KEY,
                "extra_headers": {"Anthropic-Version": "2024-02-02"},
            },
            "claude-default": {"model": MODEL},
        }
    )
    use_registry(monkeypatch, config)
    names = ["claude", "claude-plain", "claude-header", "claude-v", "claude-default"]
    response = served.client.put(
        SETTINGS,
        json={"approve": [{"kind": "alias", "name": n} for n in names]},
        headers=ADMIN,
    )
    assert response.status_code == 200, response.text
    served.monkeypatch = monkeypatch
    served.config = config

    def go(messages=None, alias="claude", body=None, **options):
        token = served.pin(alias, **options)
        payload = {"messages": messages or HELLO, **(body or {})}
        return served.client.post(
            URL, json=payload, headers={**CALLER, "X-Foundry-Pin": token}
        )

    served.go = go
    served.provider.reply_with({"json": message()})
    return served


def wire(served, index=0) -> Dict[str, Any]:
    return served.provider.requests[index]["json"]


def headers_of(served, index=0) -> Dict[str, str]:
    return served.provider.requests[index]["headers"]


def build(served, messages=None, alias="claude", body=None, **options):
    ok = pins.verify_connection(served.pin(alias, **options))
    request = completion_request.parse(
        {"messages": messages or HELLO, **(body or {})}, ok.claims
    )
    return adapter_for(ok.claims.provider).build(ok, request)


def fails(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    return body


def refused_before_sending(served, code="invalid_request", **kw):
    response = served.go(**kw)

    body = fails(response, 422, code)
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert served.provider.requests == []
    return body


# ------------------------------------------------------ 1: path and headers


def test_the_mock_gets_the_pinned_model_at_the_messages_path(a):
    assert a.go().status_code == 200

    request = a.provider.requests[0]
    assert request["path"] == "/v1/messages"
    assert request["json"]["model"] == SENT_MODEL
    assert request["headers"]["x-api-key"] == ENDPOINT_KEY
    assert request["headers"]["anthropic-version"] == "2023-06-01"
    assert "authorization" not in request["headers"]
    assert request["headers"]["content-type"] == "application/json"


def test_max_tokens_is_always_sent_and_nothing_enables_thinking(a):
    a.go()
    a.go(body={"max_tokens": 77})

    assert wire(a, 0)["max_tokens"] == 8192
    assert wire(a, 1)["max_tokens"] == 77
    for sent in a.provider.bodies():
        assert "thinking" not in sent and "stream" not in sent


# ------------------------------------------------ 2: credentials and privacy


def test_a_registry_credential_header_beats_the_api_key(a):
    a.go(alias="claude-header")

    assert headers_of(a)["x-api-key"] == HEADER_KEY
    assert a.provider.requests[0]["header_names"].count("X-Api-Key") == 1


def test_the_entry_api_key_beats_the_environment_variable(a):
    a.monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)

    a.go()

    assert headers_of(a)["x-api-key"] == ENDPOINT_KEY


def test_the_environment_variable_is_the_last_resort(a):
    a.monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)

    a.go(alias="claude-plain")

    assert headers_of(a)["x-api-key"] == ENV_KEY


def test_no_key_is_refused_at_any_address(a):
    response = a.go(alias="claude-plain")

    body = fails(response, 422, "unsupported_provider")
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert a.provider.requests == []
    assert "ANTHROPIC_API_KEY" not in response.text


def test_other_key_variables_are_never_used(a):
    for name in ("OPENAI_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY"):
        a.monkeypatch.setenv(name, "must-not-be-sent")

    response = a.go(alias="claude-plain")

    fails(response, 422, "unsupported_provider")
    assert a.provider.requests == []


@pytest.mark.parametrize("with_key", [True, False])
def test_a_user_and_password_in_the_address_are_never_basic_authentication(a, with_key):
    address = a.provider.url.replace("//", "//sentinel-user:sentinel-pw@")
    entry = {"model": MODEL, "api_base": address}
    if with_key:
        entry["api_key"] = ENDPOINT_KEY
    config = copy.deepcopy(a.config)
    config["models"]["claude"] = entry
    use_registry(a.monkeypatch, config)

    response = a.go()

    fails(response, 422, "unsupported_provider")
    assert a.provider.requests == []
    assert "sentinel" not in response.text


def test_no_secret_reaches_a_reply_or_a_log(a, caplog):
    caplog.set_level("DEBUG")
    a.monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    a.provider.reply_with(
        {"status": 401, "json": {"type": "error", "error": {"message": ENDPOINT_KEY}}}
    )

    bad = a.go()
    a.provider.reply_with({"json": message()})
    good = a.go(alias="claude-plain")

    for response in (bad, good):
        assert ENDPOINT_KEY not in response.text and ENV_KEY not in response.text
    assert ENDPOINT_KEY not in caplog.text and ENV_KEY not in caplog.text


@pytest.mark.parametrize("key", ["bad\nkey", "bad\x00key", "with\rreturn"])
def test_a_key_that_cannot_be_a_header_is_refused_without_echoing_it(a, key):
    config = copy.deepcopy(a.config)
    config["models"]["claude"]["api_key"] = key
    use_registry(a.monkeypatch, config)

    with pytest.raises(GatewayError) as caught:
        build(a)

    assert caught.value.code == "unsupported_provider"
    assert "bad" not in caught.value.message


def test_the_hosted_address_with_the_environment_key(a):
    a.monkeypatch.setenv("ANTHROPIC_API_KEY", ENV_KEY)
    a.monkeypatch.setenv("ANTHROPIC_API_BASE", "http://127.0.0.1:9/elsewhere")

    outbound = build(a, alias="claude-default")

    assert outbound.url == "https://api.anthropic.com/v1/messages"
    assert outbound.headers["x-api-key"] == ENV_KEY
    assert a.provider.requests == []


# ---------------------------------------------------- 3: API version, pins


def test_a_registry_version_header_is_the_version_not_a_collision(a):
    assert a.go(alias="claude-v").status_code == 200

    assert headers_of(a)["anthropic-version"] == "2024-02-02"
    assert a.provider.requests[0]["header_names"].count("Anthropic-Version") == 1
    assert "anthropic-version" not in [
        n for n in a.provider.requests[0]["header_names"] if n != "Anthropic-Version"
    ]


def test_a_changed_effective_version_refuses_the_old_pin(a):
    token = a.pin("claude")
    config = copy.deepcopy(a.config)
    config["models"]["claude"]["extra_headers"] = {"anthropic-version": "2024-02-02"}
    use_registry(a.monkeypatch, config)

    response = a.client.post(
        URL, json={"messages": HELLO}, headers={**CALLER, "X-Foundry-Pin": token}
    )

    fails(response, 409, "pin_connection_changed")
    assert a.provider.requests == []


def test_a_changed_address_or_header_refuses_the_old_pin(a):
    for change in (
        {"api_base": "http://127.0.0.1:9"},
        {"extra_headers": {"X-Tenant": "b"}},
    ):
        a.provider.requests.clear()
        token = a.pin("claude")
        config = copy.deepcopy(a.config)
        config["models"]["claude"] = {**config["models"]["claude"], **change}
        use_registry(a.monkeypatch, config)

        response = a.client.post(
            URL, json={"messages": HELLO}, headers={**CALLER, "X-Foundry-Pin": token}
        )

        fails(response, 409, "pin_connection_changed")
        assert a.provider.requests == []
        use_registry(a.monkeypatch, a.config)


# --------------------------------------------------------- 4: settings


def test_temperature_and_top_p_are_applied(a):
    a.go(settings={"temperature": 0.5, "top_p": 0.9})

    assert (wire(a)["temperature"], wire(a)["top_p"]) == (0.5, 0.9)


def test_temperature_above_the_providers_range_is_refused_naming_the_field(a):
    body = refused_before_sending(
        a, "unsupported_setting", settings={"temperature": 1.5}
    )

    assert body["error"]["field"] == "settings.temperature"


def test_the_edge_of_the_providers_range_is_accepted(a):
    a.go(settings={"temperature": 1, "top_p": 1})
    a.go(settings={"temperature": 0})

    assert len(a.provider.requests) == 2


def test_seed_is_refused_at_the_pin(a):
    with pytest.raises(GatewayError) as caught:
        a.pin("claude", settings={"seed": 3})

    assert caught.value.code == "unsupported_setting"
    assert caught.value.field == "settings.seed"


def test_a_forged_seed_is_refused_by_the_route_too(a):
    ok = pins.verify_connection(a.pin("claude"))
    request = completion_request.parse({"messages": HELLO}, ok.claims)
    import dataclasses

    forged = dataclasses.replace(
        ok, claims=dataclasses.replace(ok.claims, settings={"seed": 3})
    )

    with pytest.raises(GatewayError) as caught:
        anthropic_route.build(forged, request)

    assert caught.value.code == "unsupported_setting"
    assert caught.value.field == "settings.seed"


def test_reasoning_default_sends_nothing_and_the_rest_is_refused(a):
    a.go(settings={"reasoning": "default"})
    assert not {"reasoning", "thinking", "reasoning_effort"} & set(wire(a))

    for settings in ({"reasoning": "off"}, {"context_window": 4096}):
        with pytest.raises(GatewayError) as caught:
            a.pin("claude", settings=settings)
        assert caught.value.code == "unsupported_setting"


def test_a_caller_cannot_send_a_setting_the_pin_fixes(a):
    for name in ("temperature", "top_p", "seed", "stream", "n"):
        response = a.go(body={name: 1})
        assert fails(response, 422, "unsupported_setting")["error"]["field"] == name
    assert a.provider.requests == []


@pytest.mark.parametrize(
    "settings",
    [{"top_p": 0}, {"top_p": 1.5}, {"temperature": -1}, {"temperature": 2.5}],
)
def test_the_public_pin_ranges_are_unchanged(a, settings):
    with pytest.raises(GatewayError) as caught:
        a.pin("claude", settings=settings)

    assert caught.value.code == "invalid_request"


# ------------------------------------------- 5: exact wire bodies


def sent_messages(a, messages, **kw):
    response = a.go(messages, **kw)
    assert response.status_code == 200, response.text
    return wire(a)


def test_text_and_system_become_blocks_in_a_system_field(a):
    sent = sent_messages(
        a,
        [
            {"role": "system", "content": "be brief"},
            {"role": "system", "content": [text("and kind")]},
            {"role": "user", "content": "hello"},
        ],
    )

    assert sent == {
        "model": SENT_MODEL,
        "max_tokens": 8192,
        "system": [text("be brief"), text("and kind")],
        "messages": [{"role": "user", "content": [text("hello")]}],
    }


def test_a_full_tool_exchange_has_the_exact_wire_form(a):
    sent = sent_messages(
        a,
        [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "weather in Oslo and Rome?"},
            {
                "role": "assistant",
                "content": "checking",
                "tool_calls": [
                    call("toolu_1"),
                    call("toolu_2", args='{"city":"Rome"}'),
                ],
            },
            {"role": "tool", "tool_call_id": "toolu_1", "content": "cold"},
            {"role": "tool", "tool_call_id": "toolu_2", "content": [text("warm")]},
            {"role": "user", "content": "thanks, summarise"},
        ],
        body={"tools": [WEATHER, SEARCH], "tool_choice": "auto"},
    )

    assert sent == {
        "model": SENT_MODEL,
        "max_tokens": 8192,
        "system": [text("S")],
        "messages": [
            {"role": "user", "content": [text("weather in Oslo and Rome?")]},
            {
                "role": "assistant",
                "content": [
                    text("checking"),
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "get_weather",
                        "input": {"city": "Oslo"},
                    },
                    {
                        "type": "tool_use",
                        "id": "toolu_2",
                        "name": "get_weather",
                        "input": {"city": "Rome"},
                    },
                ],
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_1",
                        "content": "cold",
                    },
                    {
                        "type": "tool_result",
                        "tool_use_id": "toolu_2",
                        "content": [text("warm")],
                    },
                    text("thanks, summarise"),
                ],
            },
        ],
        "tools": [
            {
                "name": "get_weather",
                "description": "Weather by city",
                "input_schema": WEATHER["function"]["parameters"],
            },
            {
                "name": "search",
                "input_schema": {"type": "object", "properties": {}},
            },
        ],
        "tool_choice": {"type": "auto"},
    }


@pytest.mark.parametrize(
    "choice,wired",
    [
        ("auto", {"type": "auto"}),
        ("required", {"type": "any"}),
        ("none", {"type": "none"}),
        (
            {"type": "function", "function": {"name": "search"}},
            {"type": "tool", "name": "search"},
        ),
    ],
)
def test_tool_choice_maps_to_the_providers_form(a, choice, wired):
    sent = sent_messages(
        a, HELLO, body={"tools": [WEATHER, SEARCH], "tool_choice": choice}
    )

    assert sent["tool_choice"] == wired


def test_an_assistant_turn_with_only_tool_calls_has_no_text_block(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "go"},
            {"role": "assistant", "content": None, "tool_calls": [call()]},
            {"role": "tool", "tool_call_id": "toolu_1", "content": "ok"},
        ],
        body={"tools": [WEATHER]},
    )

    assert [b["type"] for b in sent["messages"][1]["content"]] == ["tool_use"]


def test_an_empty_tool_result_omits_its_content(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "go"},
            {"role": "assistant", "content": None, "tool_calls": [call()]},
            {"role": "tool", "tool_call_id": "toolu_1", "content": ""},
        ],
        body={"tools": [WEATHER]},
    )

    assert sent["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_1"}
    ]


def test_consecutive_user_messages_share_one_turn(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "one"},
            {"role": "user", "content": [text("two"), text("three")]},
        ],
    )

    assert sent["messages"] == [
        {"role": "user", "content": [text("one"), text("two"), text("three")]}
    ]


def test_a_final_assistant_message_is_sent_as_it_is(a):
    sent = sent_messages(
        a,
        [{"role": "user", "content": "go"}, {"role": "assistant", "content": "Sure:"}],
    )

    assert sent["messages"][-1] == {"role": "assistant", "content": [text("Sure:")]}


def test_the_message_name_of_a_tool_result_may_repeat_the_function_name(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "go"},
            {"role": "assistant", "content": None, "tool_calls": [call()]},
            {
                "role": "tool",
                "tool_call_id": "toolu_1",
                "name": "get_weather",
                "content": "ok",
            },
        ],
        body={"tools": [WEATHER]},
    )

    assert sent["messages"][2]["content"][0]["tool_use_id"] == "toolu_1"


def test_the_caller_object_is_never_changed_by_translation(a):
    messages = [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call()]},
        {"role": "tool", "tool_call_id": "toolu_1", "content": "ok"},
    ]
    before = copy.deepcopy(messages)

    a.go(messages, body={"tools": [WEATHER]})

    assert messages == before


# ------------------------------------------- 6: untranslatable sequences


def tool_turn(*results, extra=None):
    return [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [call("toolu_1"), call("toolu_2", args="{}")],
        },
        *results,
        *(extra or []),
    ]


def result(ident, content="ok", **more):
    return {"role": "tool", "tool_call_id": ident, "content": content, **more}


UNTRANSLATABLE = {
    "system-after-a-turn": [
        {"role": "user", "content": "hi"},
        {"role": "system", "content": "late"},
    ],
    "result-without-a-call": [
        {"role": "user", "content": "go"},
        result("toolu_9"),
    ],
    "result-before-any-call": [result("toolu_1"), {"role": "user", "content": "x"}],
    "call-without-result-before-next-user": tool_turn(
        result("toolu_1"), extra=[{"role": "user", "content": "next"}]
    ),
    "call-without-any-result-at-the-end": tool_turn(),
    "one-result-missing-at-the-end": tool_turn(result("toolu_1")),
    "result-twice": tool_turn(result("toolu_1"), result("toolu_1"), result("toolu_2")),
    "duplicate-call-ids-in-one-turn": [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [call("toolu_1"), call("toolu_1")],
        },
        result("toolu_1"),
    ],
    "duplicate-call-id-across-turns": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call("toolu_1")]},
        result("toolu_1"),
        {"role": "assistant", "content": None, "tool_calls": [call("toolu_1")]},
        result("toolu_1"),
    ],
    "starts-with-assistant": [{"role": "assistant", "content": "hi"}],
    "consecutive-assistants": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "a"},
        {"role": "assistant", "content": "b"},
    ],
    "tool-result-after-an-assistant-without-calls": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": "a"},
        result("toolu_1"),
    ],
    "arguments-not-json": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call(args="{nope")]},
        result("toolu_1"),
    ],
    "arguments-not-an-object": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call(args="[1]")]},
        result("toolu_1"),
    ],
    "arguments-a-string": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call(args='"x"')]},
        result("toolu_1"),
    ],
    "arguments-nan": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call(args='{"a":NaN}')]},
        result("toolu_1"),
    ],
    "empty-user-text": [{"role": "user", "content": ""}],
    "empty-text-part": [{"role": "user", "content": [text("")]}],
    "empty-assistant": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": ""},
    ],
    "empty-system": [
        {"role": "system", "content": ""},
        {"role": "user", "content": "x"},
    ],
    "only-a-system-message": [{"role": "system", "content": "x"}],
    "name-on-a-user-message": [{"role": "user", "name": "bob", "content": "hi"}],
    "name-on-the-wrong-tool-result": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None, "tool_calls": [call()]},
        result("toolu_1", name="other_function"),
    ],
}


@pytest.mark.parametrize(
    "messages", list(UNTRANSLATABLE.values()), ids=list(UNTRANSLATABLE)
)
def test_a_sequence_that_cannot_be_translated_faithfully_is_refused(a, messages):
    response = a.go(messages, body={"tools": [WEATHER]})

    body = fails(response, 422, response.json()["error"]["code"])
    assert body["error"]["code"] in ("invalid_request", "unsupported_content")
    assert body["error"].get("field", "").startswith("messages")
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert a.provider.requests == []


@pytest.mark.parametrize(
    "fmt", [{"type": "json_object"}, {"type": "text"}, {"type": "json_schema"}]
)
def test_response_format_is_refused_on_this_route(a, fmt):
    body = refused_before_sending(
        a, "unsupported_setting", body={"response_format": fmt}
    )

    assert body["error"]["field"].startswith("response_format")


@pytest.mark.parametrize(
    "tool",
    [
        {"type": "function", "function": {"name": "f", "strict": True}},
        {"type": "function", "function": {"name": "f"}, "cache_control": {}},
    ],
)
def test_a_tool_the_route_cannot_express_is_refused(a, tool):
    body = refused_before_sending(a, body={"tools": [tool]})

    assert body["error"]["field"].startswith("tools[0]")


def test_a_surrogate_in_tool_arguments_is_refused(a):
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [call(args='{"a":"\\ud800"}')],
        },
        result("toolu_1"),
    ]

    response = a.go(messages, body={"tools": [WEATHER]})

    fails(response, 422, "invalid_request")
    assert a.provider.requests == []


# ------------------------------------------------------------ 7: usage


def usage_row(response):
    u = response.json()["foundry"]["usage"]
    return (
        u["source"],
        u["input_tokens"],
        u["output_tokens"],
        u["cache_read_tokens"],
        u["cache_write_tokens"],
    )


USAGE_CASES = {
    "uncached-without-cache-fields": (
        {"input_tokens": 11, "output_tokens": 7},
        ("provider", 11, 7, None, None),
    ),
    "uncached-with-zero-cache-fields": (
        {
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
        ("provider", 11, 7, 0, 0),
    ),
    "cached": (
        {
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_creation_input_tokens": 100,
            "cache_read_input_tokens": 400,
        },
        ("provider", 511, 7, 400, 100),
    ),
    "read-only": (
        {"input_tokens": 3, "output_tokens": 2, "cache_read_input_tokens": 50},
        ("provider", 53, 2, 50, None),
    ),
    "null-cache-field-is-absent": (
        {
            "input_tokens": 3,
            "output_tokens": 2,
            "cache_read_input_tokens": None,
            "cache_creation_input_tokens": 5,
        },
        ("provider", 8, 2, None, 5),
    ),
    "breakdown-object-is-not-added-twice": (
        {
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_creation_input_tokens": 100,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 60,
                "ephemeral_1h_input_tokens": 40,
            },
            "cache_read_input_tokens": 0,
        },
        ("provider", 111, 7, 0, 100),
    ),
    "output-missing": (
        {"input_tokens": 11},
        ("unknown", None, None, None, None),
    ),
    "input-missing": (
        {"output_tokens": 7, "cache_read_input_tokens": 4},
        ("unknown", None, 7, 4, None),
    ),
    "negative-cache": (
        {"input_tokens": 11, "output_tokens": 7, "cache_read_input_tokens": -1},
        ("unknown", None, 7, None, None),
    ),
    "float-cache": (
        {
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_creation_input_tokens": 1.5,
            "cache_read_input_tokens": 4,
        },
        ("unknown", None, 7, 4, None),
    ),
    "string-cache": (
        {"input_tokens": 11, "output_tokens": 7, "cache_read_input_tokens": "4"},
        ("unknown", None, 7, None, None),
    ),
    "boolean-count": (
        {"input_tokens": True, "output_tokens": 7},
        ("unknown", None, 7, None, None),
    ),
    # Finding 2: a breakdown that shows more input than the totals say must not
    # produce a "provider" total that is too small.
    "breakdown-shows-creation-but-the-total-is-absent": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 500,
                "ephemeral_1h_input_tokens": 0,
            },
        },
        ("unknown", None, 20, None, None),
    ),
    "breakdown-shows-creation-but-the-total-is-null": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": None,
            "cache_read_input_tokens": 40,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 0,
                "ephemeral_1h_input_tokens": 9,
            },
        },
        ("unknown", None, 20, 40, None),
    ),
    "breakdown-with-one-part-shows-creation-but-the-total-is-absent": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation": {"ephemeral_5m_input_tokens": 3},
        },
        ("unknown", None, 20, None, None),
    ),
    "breakdown-of-zeros-and-no-total-is-an-uncached-reply": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 0,
                "ephemeral_1h_input_tokens": 0,
            },
        },
        ("provider", 100, 20, None, None),
    ),
    "empty-or-null-breakdown-and-no-total-is-an-uncached-reply": (
        {"input_tokens": 100, "output_tokens": 20, "cache_creation": {}},
        ("provider", 100, 20, None, None),
    ),
    "null-breakdown-is-absent": (
        {"input_tokens": 100, "output_tokens": 20, "cache_creation": None},
        ("provider", 100, 20, None, None),
    ),
    "total-of-zero-contradicted-by-a-breakdown": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 0,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 5,
                "ephemeral_1h_input_tokens": 0,
            },
        },
        ("unknown", None, 20, None, 0),
    ),
    "breakdown-part-above-the-total-with-the-other-part-absent": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 4,
            "cache_creation": {"ephemeral_5m_input_tokens": 9},
        },
        ("unknown", None, 20, None, 4),
    ),
    "breakdown-part-below-the-total-with-the-other-part-absent": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 9,
            "cache_creation": {"ephemeral_5m_input_tokens": 4},
        },
        ("provider", 109, 20, None, 9),
    ),
    "breakdown-part-is-not-a-count": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 5,
            "cache_creation": {
                "ephemeral_5m_input_tokens": "5",
                "ephemeral_1h_input_tokens": 0,
            },
        },
        ("unknown", None, 20, None, 5),
    ),
    "breakdown-part-is-negative": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 5,
            "cache_creation": {"ephemeral_5m_input_tokens": -1},
        },
        ("unknown", None, 20, None, 5),
    ),
    "breakdown-part-is-a-float-without-a-total": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation": {"ephemeral_1h_input_tokens": 1.5},
        },
        ("unknown", None, 20, None, None),
    ),
    "breakdown-is-not-an-object": (
        {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 5,
            "cache_creation": [5],
        },
        ("unknown", None, 20, None, 5),
    ),
    "breakdown-is-text": (
        {"input_tokens": 100, "output_tokens": 20, "cache_creation": "500"},
        ("unknown", None, 20, None, None),
    ),
    "breakdown-contradicts-the-total": (
        {
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_creation_input_tokens": 100,
            "cache_creation": {
                "ephemeral_5m_input_tokens": 1,
                "ephemeral_1h_input_tokens": 1,
            },
        },
        ("unknown", None, 7, None, 100),
    ),
}


@pytest.mark.parametrize(
    "usage,expected", list(USAGE_CASES.values()), ids=list(USAGE_CASES)
)
def test_usage_cases(a, usage, expected):
    a.provider.reply_with({"json": message(usage=usage)})

    assert usage_row(a.go()) == expected


def test_absent_or_non_object_usage_stays_unknown(a):
    for body in (
        message(drop_usage=True),
        message(usage="nope"),
        message(usage=[1]),
    ):
        a.provider.reply_with({"json": body})
        assert usage_row(a.go()) == ("unknown", None, None, None, None)


def test_usage_never_invents_a_reasoning_count(a):
    a.provider.reply_with({"json": message()})

    assert a.go().json()["foundry"]["usage"]["reasoning_tokens"] is None


# --------------------------------------------------- 8: stop reasons


@pytest.mark.parametrize(
    "stop,mapped",
    [
        ("end_turn", "stop"),
        ("stop_sequence", "stop"),
        ("max_tokens", "length"),
        ("model_context_window_exceeded", "length"),
        ("tool_use", "tool_calls"),
        ("refusal", "content_filter"),
        ("pause_turn", None),
        ("brand_new_reason", None),
    ],
)
def test_every_stop_reason_maps_and_the_original_is_kept(a, stop, mapped):
    a.provider.reply_with({"json": message(stop=stop)})

    body = a.go().json()

    assert body["choices"][0]["finish_reason"] == mapped
    assert body["foundry"]["provider_finish_reason"] == stop


def test_a_missing_or_unprintable_stop_reason_is_null(a):
    for stop in (None, "x" * 100, "bad\nreason", 5):
        a.provider.reply_with({"json": message(stop=stop)})
        body = a.go().json()
        assert body["choices"][0]["finish_reason"] is None
        assert body["foundry"]["provider_finish_reason"] is None


def test_truncation_has_precedence_over_a_tool_call(a):
    a.provider.reply_with(
        {
            "json": message(
                [tool_use(args={"p": 1})],
                stop="max_tokens",
            )
        }
    )

    body = a.go(body={"tools": [WEATHER]}).json()

    assert body["choices"][0]["finish_reason"] == "length"
    assert body["choices"][0]["message"]["tool_calls"]


# ---------------------------------------------- the reply, in the gateway form


def test_a_reply_becomes_an_assistant_message_with_tool_calls(a):
    a.provider.reply_with(
        {
            "json": message(
                [text("looking"), tool_use("toolu_7", args={"city": "Oslo", "n": 1})],
                stop="tool_use",
            )
        }
    )

    body = a.go(body={"tools": [WEATHER]}).json()

    assert body["choices"][0]["message"] == {
        "role": "assistant",
        "content": "looking",
        "tool_calls": [
            {
                "id": "toolu_7",
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "arguments": '{"city":"Oslo","n":1}',
                },
            }
        ],
    }
    assert body["model"] == MODEL and body["foundry"]["model"] == MODEL
    assert body["foundry"]["continuation"] is None


def test_a_reply_with_only_tool_use_has_null_content(a):
    a.provider.reply_with({"json": message([tool_use()], stop="tool_use")})

    assert (
        a.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"]["content"]
        is None
    )


# --------------------------------------- 9: errors and overflow


def test_prompt_too_long_on_a_400_is_context_exceeded(a):
    a.provider.reply_with(
        {
            "status": 400,
            "json": {
                "type": "error",
                "error": {
                    "type": "invalid_request_error",
                    "message": "prompt is too long: 210000 tokens > 200000 maximum",
                },
            },
        }
    )

    response = a.go()

    body = fails(response, 502, "context_exceeded")
    assert body["foundry"]["provider_status"] == 400
    assert "210000" not in response.text


def test_any_other_400_is_a_provider_error(a):
    a.provider.reply_with(
        {
            "status": 400,
            "json": {
                "type": "error",
                "error": {"type": "invalid_request_error", "message": "max_tokens: 0"},
            },
        }
    )

    body = fails(a.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 400


def test_a_200_carrying_an_error_object_is_controlled_and_sanitized(a):
    a.provider.reply_with(
        {
            "json": {
                "type": "error",
                "error": {"type": "overloaded_error", "message": "SECRET-TEXT"},
            }
        }
    )

    response = a.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_status"] == 200
    assert "SECRET-TEXT" not in response.text


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 422, 429, 500, 529])
def test_a_model_specific_refusal_is_sanitized(a, status):
    a.provider.reply_with(
        {
            "status": status,
            "json": {
                "type": "error",
                "error": {
                    "type": "secret_type",
                    "message": "SECRET-PROVIDER-TEXT: model lacks top_p",
                    "code": "secret_provider_code",
                    "param": "secret_arg",
                },
            },
        }
    )

    response = a.go()

    body = fails(response, 502, "provider_error")
    for secret in (
        "SECRET-PROVIDER-TEXT",
        "secret_type",
        "secret_provider_code",
        "secret_arg",
        "provider_error_code",
    ):
        assert secret not in response.text
    assert set(body["error"]) <= {"code", "message"}
    assert set(body["foundry"]) <= {"provider_attempt", "provider_status", "usage"}
    assert body["foundry"]["provider_status"] == status
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(a.provider.requests) == 1


def test_a_200_with_an_error_and_a_valid_message_is_refused(a):
    """Finding 4, the Anthropic side: the same condition is refused, with the
    usage the reply states and nothing the provider wrote."""
    reply = message(
        [text("an answer that looks fine")],
        usage={"input_tokens": 4, "output_tokens": 2},
    )
    reply["error"] = {"type": "overloaded_error", "message": "SECRET-TEXT"}
    a.provider.reply_with({"json": reply})

    response = a.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 4
    assert "SECRET-TEXT" not in response.text
    assert "an answer that looks fine" not in response.text
    assert len(a.provider.requests) == 1


def test_a_null_error_does_not_spoil_a_good_message(a):
    reply = message()
    reply["error"] = None
    a.provider.reply_with({"json": reply})

    assert a.go().status_code == 200


# ------------------------------------------ 10 and 15: continuation


def test_thinking_blocks_come_back_unchanged_and_in_order(a):
    blocks = [THINKING, REDACTED]
    a.provider.reply_with({"json": message([*blocks, text("done")], stop="end_turn")})

    body = a.go().json()

    assert body["foundry"]["continuation"] == {"thinking_blocks": blocks}
    assert body["choices"][0]["message"]["content"] == "done"
    assert "thinking" not in json.dumps(body["choices"])


def test_two_turns_with_thinking_tool_use_and_a_tool_result(a):
    first_reply = message(
        [THINKING, REDACTED, text("I will check"), tool_use("toolu_A")],
        stop="tool_use",
    )
    a.provider.reply_with({"json": first_reply}, {"json": message([text("Cold.")])})
    first = a.go(
        [{"role": "user", "content": "weather in Oslo?"}], body={"tools": [WEATHER]}
    ).json()
    assistant = {
        **first["choices"][0]["message"],
        "foundry": {"continuation": first["foundry"]["continuation"]},
    }

    second = a.go(
        [
            {"role": "user", "content": "weather in Oslo?"},
            assistant,
            {"role": "tool", "tool_call_id": "toolu_A", "content": "-3 C"},
        ],
        body={"tools": [WEATHER]},
    )

    assert second.status_code == 200, second.text
    sent = wire(a, 1)
    assert sent["messages"][1] == {
        "role": "assistant",
        "content": [
            THINKING,
            REDACTED,
            text("I will check"),
            {
                "type": "tool_use",
                "id": "toolu_A",
                "name": "get_weather",
                "input": {"city": "Oslo"},
            },
        ],
    }
    assert sent["messages"][2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "toolu_A", "content": "-3 C"}
        ],
    }
    for body in a.provider.bodies():
        assert "thinking" not in body  # extended thinking is never requested


def test_thinking_blocks_stay_first_whatever_else_the_message_holds(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "text",
                "tool_calls": [call()],
                "foundry": {"continuation": {"thinking_blocks": [THINKING]}},
            },
            result("toolu_1"),
        ],
        body={"tools": [WEATHER]},
    )

    kinds = [b["type"] for b in sent["messages"][1]["content"]]
    assert kinds == ["thinking", "text", "tool_use"]
    assert sent["messages"][1]["content"][0] is not THINKING
    assert sent["messages"][1]["content"][0] == THINKING


def test_thinking_only_assistant_message_is_not_empty(a):
    sent = sent_messages(
        a,
        [
            {"role": "user", "content": "go"},
            {
                "role": "assistant",
                "content": "",
                "foundry": {"continuation": {"thinking_blocks": [THINKING]}},
            },
            {"role": "user", "content": "continue"},
        ],
    )

    assert sent["messages"][1]["content"] == [THINKING]


def test_a_continuation_of_another_route_is_refused(a):
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": "x",
            "foundry": {"continuation": {"reasoning_content": "t"}},
        },
        {"role": "user", "content": "more"},
    ]

    refused_before_sending(a, messages=messages)


def continued(*blocks, calls=None, content=""):
    """A conversation whose assistant message carries these continuation blocks."""
    assistant: Dict[str, Any] = {
        "role": "assistant",
        "content": content,
        "foundry": {"continuation": {"thinking_blocks": list(blocks)}},
    }
    if calls:
        assistant["tool_calls"] = calls
        return [{"role": "user", "content": "go"}, assistant, result(calls[0]["id"])]
    return [
        {"role": "user", "content": "go"},
        assistant,
        {"role": "user", "content": "continue"},
    ]


INJECTED = {
    "tool-use": {
        "type": "tool_use",
        "id": "toolu_X",
        "name": "get_weather",
        "input": {},
    },
    "tool-use-duplicating-a-declared-call": {
        "type": "tool_use",
        "id": "toolu_1",
        "name": "get_weather",
        "input": {"city": "Oslo"},
    },
    "tool-result": {"type": "tool_result", "tool_use_id": "toolu_1", "content": "x"},
    "text": {"type": "text", "text": "injected words"},
    "image": {"type": "image", "source": {"type": "base64"}},
    "server-tool-use": {"type": "server_tool_use", "id": "s", "name": "n"},
    "no-type": {"thinking": "x", "signature": "s"},
    "type-not-text": {"type": 5, "thinking": "x"},
    "type-is-a-list": {"type": ["thinking"], "thinking": "x"},
    "thinking-without-its-text": {"type": "thinking", "signature": "s"},
    "thinking-text-not-text": {"type": "thinking", "thinking": 5},
    "thinking-text-null": {"type": "thinking", "thinking": None},
    "thinking-holding-redacted-data-only": {"type": "thinking", "data": "d"},
    "redacted-without-data": {"type": "redacted_thinking"},
    "redacted-data-not-text": {"type": "redacted_thinking", "data": ["d"]},
    "redacted-holding-thinking-text-only": {
        "type": "redacted_thinking",
        "thinking": "x",
    },
    # Final pass: an unsupported type must not pass on a property named "".
    "tool-use-with-an-empty-property-name": {
        "type": "tool_use",
        "": "unexpected",
        "id": "call_1",
        "name": "example",
        "input": {},
    },
    "text-with-an-empty-property-name": {"type": "text", "": "x", "text": "t"},
    "unknown-type-with-an-empty-property-name": {"type": "mystery", "": "x"},
    "type-the-empty-string-with-an-empty-property-name": {"type": "", "": "x"},
    "type-in-another-case": {"type": "Thinking", "thinking": "x"},
}


@pytest.mark.parametrize("block", list(INJECTED.values()), ids=list(INJECTED))
def test_an_inbound_continuation_may_hold_only_thinking_blocks(a, block):
    """Finding 1: the continuation is opaque, but not a way past message
    validation. Whatever else it holds is refused, and nothing is sent."""
    messages = continued(THINKING, block, calls=[call()])

    body = refused_before_sending(a, messages=messages, body={"tools": [WEATHER]})

    assert body["error"]["field"].startswith("messages[1].foundry.continuation")
    assert "thinking_blocks" in body["error"]["field"]


UNSUPPORTED_WITH_EMPTY_NAME = [
    {"type": "tool_use", "": "unexpected", "id": "call_1", "name": "n", "input": {}},
    {"type": "text", "": "x", "text": "t"},
    {"type": "mystery", "": "x"},
    {"type": "", "": "x"},
    {"type": "Thinking", "thinking": "x"},  # a type is matched exactly
    {"type": "REDACTED_THINKING", "data": "d"},
]


@pytest.mark.parametrize("block", UNSUPPORTED_WITH_EMPTY_NAME)
def test_the_shared_validator_needs_a_supported_type_not_an_empty_name(block):
    """Final pass: the type must be a member of the supported set before its
    content field is looked up, so a property named "" cannot stand in for one."""
    assert completion_request.is_thinking_block(block) is False


@pytest.mark.parametrize(
    "block",
    [
        {"type": "thinking", "thinking": "t"},
        {"type": "thinking", "thinking": "", "signature": "s", "": "kept"},
        {"type": "redacted_thinking", "data": "d"},
        {"type": "redacted_thinking", "data": "d", "": "kept", "x": {"y": [1]}},
    ],
)
def test_the_shared_validator_still_accepts_valid_thinking_blocks(block):
    assert completion_request.is_thinking_block(block) is True


def test_a_reply_tool_use_with_an_empty_property_name_is_a_tool_call(a):
    """The reply side uses the same validator: such a block must not be taken for
    thinking (which would carry it as continuation and lose the call)."""
    block = {**tool_use(), "": "unexpected"}
    a.provider.reply_with({"json": message([block], stop="tool_use")})

    body = a.go(body={"tools": [WEATHER]}).json()

    message_out = body["choices"][0]["message"]
    assert [c["id"] for c in message_out["tool_calls"]] == ["toolu_1"]
    assert body["foundry"]["continuation"] is None


@pytest.mark.parametrize(
    "block",
    [
        {"type": "mystery", "": "x"},
        {"type": "server_tool_use", "": "x", "id": "s", "name": "n"},
        {"type": "image", "": "x"},
    ],
)
def test_a_reply_block_of_an_unsupported_type_is_never_carried_as_thinking(a, block):
    a.provider.reply_with({"json": message([block, text("hi")])})

    response = a.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(a.provider.requests) == 1


def test_a_bad_block_is_named_by_its_position(a):
    messages = continued(THINKING, REDACTED, INJECTED["text"])

    body = refused_before_sending(a, messages=messages)

    assert body["error"]["field"].endswith("thinking_blocks[2]")


def test_a_valid_continuation_keeps_its_blocks_and_opaque_fields_unchanged(a):
    rich = {
        "type": "thinking",
        "thinking": "step",
        "signature": "sig",
        "extra": {"nested": [1, 2, {"deep": None}]},
        "vendor_field": "kept",
    }
    redacted = {"type": "redacted_thinking", "data": "blob", "other": 7}
    a.provider.reply_with({"json": message()})

    sent = sent_messages(a, continued(rich, redacted))

    assert sent["messages"][1]["content"] == [rich, redacted]


def test_a_refused_continuation_leaves_the_caller_object_alone(a):
    messages = continued(THINKING, INJECTED["tool-use"])
    before = copy.deepcopy(messages)

    refused_before_sending(a, messages=messages)

    assert messages == before


def test_a_continuation_that_would_not_fit_back_is_never_returned(a):
    too_many = [
        {"type": "thinking", "thinking": "t", "signature": "s"}
        for _ in range(completion_request.MAX_CONTINUATION_ITEMS + 1)
    ]
    a.provider.reply_with({"json": message([*too_many, text("hi")])})

    response = a.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(a.provider.requests) == 1


# --------------------------------------- 16: reply blocks that cannot be kept

BAD_REPLIES = {
    "unknown-block-type": [text("a"), {"type": "server_tool_use", "id": "x"}],
    "image-block": [{"type": "image"}],
    "text-before-thinking": [text("a"), THINKING],
    "two-text-blocks": [text("a"), text("b")],
    "tool-use-before-text": [tool_use(), text("a")],
    "thinking-after-tool-use": [tool_use(), THINKING],
    "text-after-tool-use": [tool_use(), text("late")],
    "tool-use-input-not-an-object": [
        {"type": "tool_use", "id": "t", "name": "n", "input": [1]}
    ],
    "tool-use-without-id": [{"type": "tool_use", "name": "n", "input": {}}],
    "tool-use-without-name": [{"type": "tool_use", "id": "t", "input": {}}],
    "duplicate-tool-use-ids": [tool_use("t"), tool_use("t")],
    "text-not-text": [{"type": "text", "text": 5}],
    "block-not-an-object": ["text"],
    "thinking-without-type-fields": [{"thinking": "x"}],
}


@pytest.mark.parametrize("content", list(BAD_REPLIES.values()), ids=list(BAD_REPLIES))
def test_a_reply_that_cannot_be_represented_is_a_controlled_error(a, content):
    a.provider.reply_with({"json": message(content)})

    response = a.go(body={"tools": [WEATHER]})

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 11  # what it stated is kept
    assert len(a.provider.requests) == 1


@pytest.mark.parametrize(
    "reply",
    [
        [],
        {"content": "not a list"},
        {"type": "message", "role": "user", "content": [text("x")]},
        {"type": "other", "role": "assistant", "content": [text("x")]},
        "text",
    ],
)
def test_a_reply_that_is_not_an_assistant_message_is_controlled(a, reply):
    a.provider.reply_with({"json": reply})

    fails(a.go(), 502, "provider_error")


# ---------------------------------------------- 11: malformed replies


@pytest.mark.parametrize(
    "step",
    [
        {"body": b"{not json"},
        {"body": b"\xff\xfe\xfd"},
        {"body": b""},
        {"body": gzip.compress(b'{"content":')[:-4], "encoding": "gzip"},
        {
            "body": gzip.compress(b'{"content":') + gzip.compress(b"[]}"),
            "encoding": "gzip",
        },
    ],
    ids=["json", "utf8", "empty", "truncated-gzip", "two-members"],
)
def test_a_malformed_reply_is_a_controlled_error(a, step):
    a.provider.reply_with(step)

    body = fails(a.go(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(a.provider.requests) == 1


def test_malformed_unicode_in_a_reply_is_a_controlled_error(a):
    for content in ([text("mark\ud800")], [tool_use(args={"k": "mark\udc00"})]):
        a.provider.reply_with({"json": message(content)})

        response = a.go(body={"tools": [WEATHER]})

        fails(response, 502, "provider_error")
        assert "mark" not in response.text


def test_an_oversize_reply_is_refused(a):
    a.provider.reply_with({"body": b" " * 400_000})

    fails(a.go(max_output_tokens=1), 502, "provider_error")


# --------------------------------------------- 12: at most one request


@pytest.mark.parametrize("status", [400, 401, 404, 429, 500, 529])
def test_a_provider_failure_is_exactly_one_request(a, status):
    a.provider.reply_with({"status": status, "json": {"type": "error"}})

    fails(a.go(), 502, "provider_error")

    assert len(a.provider.requests) == 1


def test_a_redirect_is_one_request_and_not_followed(a):
    a.provider.reply_with({"redirect": "/elsewhere"})

    body = fails(a.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 307
    assert [r["path"] for r in a.provider.requests] == ["/v1/messages"]


def test_a_hang_up_is_one_request_and_possibly_sent(a):
    a.provider.reply_with({"close": True})

    body = fails(a.go(), 502, "provider_unreachable")

    assert body["foundry"]["provider_attempt"] == "possibly_sent"
    assert len(a.provider.requests) == 1


def test_a_failure_before_transmission_sends_nothing(a):
    for body, code in (
        ({"messages": []}, "invalid_request"),
        ({"max_tokens": 10**9}, "over_ceiling"),
        ({"tools": "x"}, "invalid_request"),
    ):
        response = a.go(body=body)
        assert response.json()["error"]["code"] == code
        assert response.json()["foundry"]["provider_attempt"] == "not_sent"
    assert a.provider.requests == []


def test_proxy_and_certificate_environment_are_ignored(a):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        a.monkeypatch.setenv(name, "http://127.0.0.1:1")
    a.monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")

    assert a.go().status_code == 200
    assert len(a.provider.requests) == 1


# ---------------------------------------------- the profile and the tables


def test_the_stop_reason_table_is_exactly_the_documented_one():
    assert anthropic_route.FINISH_REASONS == {
        "end_turn": "stop",
        "stop_sequence": "stop",
        "max_tokens": "length",
        "model_context_window_exceeded": "length",
        "tool_use": "tool_calls",
        "refusal": "content_filter",
    }


def test_the_anthropic_key_variable_is_the_documented_one():
    assert anthropic_route.KEY_VARIABLE == "ANTHROPIC_API_KEY"
    assert connections.DEFAULT_ANTHROPIC_VERSION == "2023-06-01"


def test_a_pin_for_another_provider_is_refused_by_this_adapter(a):
    ok = pins.verify_connection(a.pin("claude"))
    request = completion_request.parse({"messages": HELLO}, ok.claims)
    import dataclasses

    forged = dataclasses.replace(
        ok, claims=dataclasses.replace(ok.claims, route="openai/x", provider="openai")
    )

    with pytest.raises(GatewayError) as caught:
        anthropic_route.build(forged, request)

    assert caught.value.code == "unsupported_provider"
