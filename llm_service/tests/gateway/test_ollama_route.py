"""The native Ollama route (spec 022, slice 4, tasks S4-1 to S4-4; criteria 1 to 17
and owner decisions D1 to D6).

Everything runs against the loopback mock provider: no live inference, no spending.
The wire bodies are asserted exactly, because what the runtime meant is what Ollama
must receive. The mock speaks the native chat shape here (``message``, ``done``,
``prompt_eval_count``), not an OpenAI-compatible one.
"""

import copy
import gzip
import json
import re
from typing import Any, Dict, Optional

import pytest

from src.core import model_registry
from src.gateway import completion_request, connections, ollama_route, pins
from src.gateway.completions import adapter_for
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
ENV_KEY = "synthetic-ollama-env-key-0123456789"
MODEL = "ollama_chat/qwen3:4b"
SENT_MODEL = "qwen3:4b"
SYNTHETIC = re.compile(r"ollama_call_[0-9a-f]{16}_[0-9]+")
HELLO = [{"role": "user", "content": "hello"}]
WEATHER = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Weather by city",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
    },
}


def native(
    content: Any = "synthetic answer",
    *,
    tool_calls: Any = None,
    thinking: Any = None,
    done: Any = True,
    done_reason: Any = "stop",
    usage: Any = "default",
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """A native ``/api/chat`` reply (stream false)."""
    message: Dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    if thinking is not None:
        message["thinking"] = thinking
    body: Dict[str, Any] = {
        "model": SENT_MODEL,
        "created_at": "2026-12-11T00:00:00Z",
        "message": message,
        "done": done,
    }
    if done_reason is not None:
        body["done_reason"] = done_reason
    if usage == "default":
        body.update({"prompt_eval_count": 11, "eval_count": 7})
    elif usage:
        body.update(usage)
    body.update(extra or {})
    return body


def tcall(name="get_weather", args=None, ident=None):
    """A native tool call (arguments are an object)."""
    entry: Dict[str, Any] = {
        "function": {
            "name": name,
            "arguments": {"city": "Oslo"} if args is None else args,
        }
    }
    if ident is not None:
        entry["id"] = ident
    return entry


def call(ident="call_1", name="get_weather", args='{"city":"Oslo"}'):
    """A neutral tool call as a caller sends it back."""
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": args},
    }


def result(ident="call_1", content="sunny", **extra):
    return {"role": "tool", "tool_call_id": ident, "content": content, **extra}


def assistant(*calls, content=None, continuation=None):
    message: Dict[str, Any] = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = list(calls)
    if continuation is not None:
        message["foundry"] = {"continuation": continuation}
    return message


@pytest.fixture()
def o(served, monkeypatch):
    base = served.provider.url
    config = provider_config(base)
    config["models"].update(
        {
            "ol": {"model": MODEL, "api_base": base},
            "ol-key": {"model": MODEL, "api_base": base, "api_key": ENDPOINT_KEY},
            "ol-header": {
                "model": MODEL,
                "api_base": base,
                "extra_headers": {"X-Api-Token": HEADER_KEY},
                "credential_headers": ["X-Api-Token"],
            },
            "ol-auth": {
                "model": MODEL,
                "api_base": base,
                "api_key": ENDPOINT_KEY,
                "extra_headers": {"Authorization": "Bearer registry-own"},
                "credential_headers": ["Authorization"],
            },
            "ol-prefix": {"model": "ollama/qwen3:4b", "api_base": base},
            "ol-slash": {"model": "ollama/hf.co/user/model:tag", "api_base": base},
            "ol-api": {"model": MODEL, "api_base": f"{base}/api"},
            "ol-chat": {"model": MODEL, "api_base": f"{base}/api/chat"},
            "ol-user": {
                "model": MODEL,
                "api_base": base.replace("http://", "http://user:pw@"),
            },
        }
    )
    use_registry(monkeypatch, config)
    names = [n for n in config["models"] if n.startswith("ol")]
    response = served.client.put(
        SETTINGS,
        json={"approve": [{"kind": "alias", "name": n} for n in names]},
        headers=ADMIN,
    )
    assert response.status_code == 200, response.text
    served.monkeypatch = monkeypatch
    served.config = config

    def go(messages=None, alias="ol", body=None, **options):
        token = served.pin(alias, **options)
        payload = {"messages": messages or HELLO, **(body or {})}
        return served.client.post(
            URL, json=payload, headers={**CALLER, "X-Foundry-Pin": token}
        )

    served.go = go
    served.provider.reply_with({"json": native()})
    return served


def wire(served, index=0) -> Dict[str, Any]:
    return served.provider.requests[index]["json"]


def headers_of(served, index=0) -> Dict[str, str]:
    return served.provider.requests[index]["headers"]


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


def sent(served, messages, **kw):
    assert served.go(messages=messages, **kw).status_code == 200
    return wire(served)


# ----------------------------------------------------- the adapter and the pin


def test_the_adapter_is_registered_and_both_registry_spellings_reach_it(o):
    assert adapter_for("ollama").build is ollama_route.build
    for alias in ("ol", "ol-prefix"):  # ollama_chat/ and ollama/
        assert pins.verify_connection(o.pin(alias)).claims.provider == "ollama"
        assert o.go(alias=alias).status_code == 200
    assert [wire(o, i)["model"] for i in (0, 1)] == [SENT_MODEL, SENT_MODEL]


# ----------------------------------------------- 1: wire request, path, model


def test_the_native_chat_request_has_the_exact_wire_form(o):
    assert o.go().status_code == 200

    request = o.provider.requests[0]
    assert request["path"] == "/api/chat"
    assert request["json"] == {
        "model": SENT_MODEL,
        "messages": [{"role": "user", "content": "hello"}],
        "stream": False,
        "options": {"num_predict": 8192},
    }
    assert request["headers"]["content-type"] == "application/json"
    assert "authorization" not in request["headers"]


def test_only_the_chat_path_is_ever_requested(o):
    o.go()
    o.go()

    assert {r["path"] for r in o.provider.requests} == {"/api/chat"}


def test_a_model_name_with_a_slash_and_a_tag_is_sent_whole(o):
    o.go(alias="ol-slash")

    assert wire(o)["model"] == "hf.co/user/model:tag"


def test_max_tokens_becomes_num_predict_and_nothing_else_is_added(o):
    o.go(body={"max_tokens": 77})

    body = wire(o)
    assert body["options"] == {"num_predict": 77}
    for absent in ("keep_alive", "think", "format", "tools", "raw", "template"):
        assert absent not in body


# -------------------------------------------------------- 4: settings (D3, D4)


def test_pinned_settings_become_options(o):
    o.go(
        settings={
            "temperature": 0.25,
            "top_p": 0.5,
            "seed": 7,
            "context_window": 16384,
        }
    )

    assert wire(o)["options"] == {
        "temperature": 0.25,
        "top_p": 0.5,
        "seed": 7,
        "num_ctx": 16384,
        "num_predict": 8192,
    }


def test_no_num_ctx_unless_the_pin_sets_a_context_window(o):
    o.go(settings={"temperature": 0})

    assert "num_ctx" not in wire(o)["options"]


def test_reasoning_off_sends_think_false_and_default_sends_nothing(o):
    o.go(settings={"reasoning": "off"})
    o.go(settings={"reasoning": "default"})
    o.go()

    assert wire(o, 0)["think"] is False
    assert "think" not in wire(o, 1)
    assert "think" not in wire(o, 2)


def test_no_truncation_control_is_ever_sent(o):
    o.go(settings={"context_window": 4096, "reasoning": "off"})

    flat = json.dumps(wire(o))
    for name in ("truncate", "shift", "keep_alive", "num_keep"):
        assert name not in flat


def test_the_ceiling_still_refuses_a_context_window_at_the_pin(o):
    with pytest.raises(Exception) as caught:
        o.pin("ol", settings={"context_window": 10**9})

    assert getattr(caught.value, "code", "") == "over_ceiling"


def test_a_value_the_route_cannot_send_is_refused_not_dropped(o):
    with pytest.raises(Exception) as caught:
        o.pin("ol", settings={"reasoning": "high"})

    assert getattr(caught.value, "code", "") == "unsupported_setting"


# ------------------------------------------------- tools, choice, format (5)


def test_tools_pass_through_in_the_native_form(o):
    o.go(body={"tools": [WEATHER]})

    assert wire(o)["tools"] == [WEATHER]


def test_tool_choice_auto_sends_nothing(o):
    o.go(body={"tools": [WEATHER], "tool_choice": "auto"})

    assert "tool_choice" not in wire(o)


@pytest.mark.parametrize(
    "choice",
    [
        "none",
        "required",
        {"type": "function", "function": {"name": "get_weather"}},
    ],
)
def test_a_tool_choice_the_route_cannot_express_is_refused(o, choice):
    body = refused_before_sending(
        o,
        code="unsupported_setting",
        body={"tools": [WEATHER], "tool_choice": choice},
    )

    assert body["error"]["field"] == "tool_choice"


@pytest.mark.parametrize(
    "tool",
    [
        {**WEATHER, "function": {**WEATHER["function"], "strict": True}},
        {"type": "function", "function": {"name": "f"}, "extra": 1},
        {
            "type": "function",
            "function": {"name": "f", "description": 5},
        },
    ],
    ids=["strict", "extra-key", "description-not-text"],
)
def test_a_tool_the_route_cannot_express_is_refused(o, tool):
    refused_before_sending(o, body={"tools": [tool]})


def test_response_format_json_object_is_format_json_and_text_is_nothing(o):
    o.go(body={"response_format": {"type": "json_object"}})
    o.go(body={"response_format": {"type": "text"}})

    assert wire(o, 0)["format"] == "json"
    assert "format" not in wire(o, 1)


def test_json_schema_is_still_refused(o):
    refused_before_sending(
        o,
        code="unsupported_setting",
        body={"response_format": {"type": "json_schema", "json_schema": {}}},
    )


# ------------------------------------------------------- 5: the translation

THINKING = "step one"


def test_a_full_tool_exchange_has_the_exact_wire_form(o):
    messages = [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "weather in Oslo and Rome?"},
        assistant(
            call("c1"),
            call("c2", args='{"city":"Rome"}'),
            continuation={"thinking": THINKING},
        ),
        result("c1", "sunny"),
        result("c2", "rainy", name="get_weather"),
        {"role": "user", "content": "thanks"},
        {"role": "assistant", "content": "welcome"},
    ]

    body = sent(o, messages, body={"tools": [WEATHER]})

    assert body["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "weather in Oslo and Rome?"},
        {
            "role": "assistant",
            "content": "",
            "thinking": THINKING,
            "tool_calls": [
                {"function": {"name": "get_weather", "arguments": {"city": "Oslo"}}},
                {"function": {"name": "get_weather", "arguments": {"city": "Rome"}}},
            ],
        },
        {"role": "tool", "content": "sunny", "tool_name": "get_weather"},
        {"role": "tool", "content": "rainy", "tool_name": "get_weather"},
        {"role": "user", "content": "thanks"},
        {"role": "assistant", "content": "welcome"},
    ]
    assert "tool_call_id" not in json.dumps(body)  # identifiers are never sent


def test_results_pair_with_calls_by_name_in_call_order(o):
    messages = [
        {"role": "user", "content": "go"},
        assistant(call("a", "search", '{"q":"x"}'), call("b", "get_weather")),
        result("a", "found"),
        result("b", "sunny"),
    ]

    body = sent(o, messages)

    assert [m.get("tool_name") for m in body["messages"][2:]] == [
        "search",
        "get_weather",
    ]


def test_an_empty_tool_result_is_allowed_and_sent_as_empty_content(o):
    messages = [
        {"role": "user", "content": "go"},
        assistant(call()),
        result(content=""),
    ]

    body = sent(o, messages)

    assert body["messages"][2] == {
        "role": "tool",
        "content": "",
        "tool_name": "get_weather",
    }


def test_a_single_text_part_is_joined_into_the_content_string(o):
    messages = [{"role": "user", "content": [{"type": "text", "text": "hello"}]}]

    assert sent(o, messages)["messages"] == [{"role": "user", "content": "hello"}]


def test_the_caller_object_is_never_changed_by_translation(o):
    messages = [
        {"role": "user", "content": "go"},
        assistant(call(), continuation={"thinking": THINKING}),
        result(),
    ]
    before = copy.deepcopy(messages)

    o.go(messages=messages)

    assert messages == before


UNTRANSLATABLE = {
    "arguments-text": [
        {"role": "user", "content": "go"},
        assistant(call(args='"just text"')),
        result(),
    ],
    "arguments-list": [
        {"role": "user", "content": "go"},
        assistant(call(args="[1]")),
        result(),
    ],
    "arguments-not-json": [
        {"role": "user", "content": "go"},
        assistant(call(args="not json")),
        result(),
    ],
    "arguments-nan": [
        {"role": "user", "content": "go"},
        assistant(call(args='{"n": NaN}')),
        result(),
    ],
    "arguments-surrogate": [
        {"role": "user", "content": "go"},
        assistant(call(args='{"k": "\\ud800"}')),
        result(),
    ],
    "results-out-of-order": [
        {"role": "user", "content": "go"},
        assistant(call("a"), call("b")),
        result("b"),
        result("a"),
    ],
    "results-repeat-the-second-call": [
        {"role": "user", "content": "go"},
        assistant(call("a"), call("b")),
        result("b"),
        result("b"),
    ],
    "result-without-a-call": [{"role": "user", "content": "go"}, result("zzz")],
    "result-twice": [
        {"role": "user", "content": "go"},
        assistant(call()),
        result(),
        result(),
    ],
    "call-without-result-before-the-next-turn": [
        {"role": "user", "content": "go"},
        assistant(call()),
        {"role": "user", "content": "next"},
    ],
    "call-without-result-at-the-end": [
        {"role": "user", "content": "go"},
        assistant(call("a"), call("b")),
        result("a"),
    ],
    "call-answered-after-another-assistant-message": [
        {"role": "user", "content": "go"},
        assistant(call()),
        {"role": "assistant", "content": "oops"},
        result(),
    ],
    "duplicate-ids-in-one-turn": [
        {"role": "user", "content": "go"},
        assistant(call("a"), call("a")),
        result("a"),
        result("a"),
    ],
    "duplicate-ids-across-turns": [
        {"role": "user", "content": "go"},
        assistant(call("a")),
        result("a"),
        {"role": "user", "content": "again"},
        assistant(call("a")),
        result("a"),
    ],
    "empty-user-text": [{"role": "user", "content": ""}],
    "empty-system-text": [
        {"role": "system", "content": ""},
        {"role": "user", "content": "hi"},
    ],
    "empty-text-part": [{"role": "user", "content": [{"type": "text", "text": ""}]}],
    "several-text-parts": [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "a"},
                {"type": "text", "text": "b"},
            ],
        }
    ],
    "name-on-a-user-message": [{"role": "user", "name": "bob", "content": "hi"}],
    "result-names-another-function": [
        {"role": "user", "content": "go"},
        assistant(call()),
        result(name="search"),
    ],
    "empty-assistant-message": [
        {"role": "user", "content": "go"},
        {"role": "assistant", "content": None},
    ],
}


@pytest.mark.parametrize(
    "messages", list(UNTRANSLATABLE.values()), ids=list(UNTRANSLATABLE)
)
def test_a_sequence_that_cannot_be_translated_is_refused_and_nothing_is_sent(
    o, messages
):
    refused_before_sending(o, messages=messages, body={"tools": [WEATHER]})


def test_a_refusal_names_the_result_that_is_out_of_order(o):
    body = refused_before_sending(
        o, messages=UNTRANSLATABLE["results-out-of-order"], body={"tools": [WEATHER]}
    )

    assert body["error"]["field"].startswith("messages[")
    assert "order" in body["error"]["message"]


# ------------------------------------------------------------- 3: credentials


def test_the_environment_key_is_never_sent_not_even_to_a_remote_style_alias(o):
    o.monkeypatch.setenv("OLLAMA_API_KEY", ENV_KEY)

    for alias in ("ol", "ol-key", "ol-header"):
        assert o.go(alias=alias).status_code == 200

    for index in range(3):
        assert ENV_KEY not in json.dumps(headers_of(o, index))
        assert ENV_KEY not in json.dumps(wire(o, index))
    assert "authorization" not in headers_of(o, 0)


def _registry_built_with_the_ambient_key(o, entries):
    """What a service start looks like: the registry is built from its configuration
    *while* the ambient Ollama key is already in the environment, then served."""
    o.monkeypatch.setenv("OLLAMA_API_KEY", ENV_KEY)
    base = o.provider.url
    config = provider_config(base)
    config["models"].update(
        {
            name: {"model": MODEL, "api_base": base, **entry}
            for name, entry in entries.items()
        }
    )
    use_registry(o.monkeypatch, config)
    registry = model_registry.get_registry()
    response = o.client.put(
        SETTINGS,
        json={
            "approve": [
                {"kind": "alias", "name": n}
                for n in entries
                if n in registry.aliases()  # an entry with an unset key is not one
            ]
        },
        headers=ADMIN,
    )
    assert response.status_code == 200, response.text
    return registry


def test_an_ambient_key_present_when_the_registry_is_built_never_reaches_the_wire(o):
    # Slice 4 review, credential boundary: the adapter reads only ``resolved.api_key``,
    # so what matters is whether the registry can put an ambient key there. It sets
    # that field from the entry's own ``api_key`` alone; this runs the real registry,
    # built with the variable already set, through the real pin, dispatch and adapter.
    registry = _registry_built_with_the_ambient_key(o, {"amb-plain": {}})

    resolved = registry.resolve(None, "amb-plain")
    assert resolved.api_key is None
    assert o.go(alias="amb-plain").status_code == 200
    assert "authorization" not in headers_of(o)
    assert ENV_KEY not in json.dumps(headers_of(o)) + json.dumps(wire(o))


def test_no_registry_spelling_of_an_ollama_route_resolves_the_ambient_key(o):
    registry = _registry_built_with_the_ambient_key(o, {"amb-plain": {}})

    for spelling in (
        "amb-plain",  # an alias with no key
        "ollama_chat/qwen3:4b",  # the raw routes
        "ollama/qwen3:4b",
        f"ollama_chat/{SENT_MODEL}",
    ):
        assert registry.resolve(None, spelling).api_key is None, spelling
    assert registry.resolve("ollama", None).api_key is None  # the default route


def test_the_ambient_key_reaches_the_wire_only_through_an_explicit_registry_entry(o):
    # The one way a key is sent is the operator writing it into the entry, here by
    # naming the variable. That is configuration, not ambient credential.
    _registry_built_with_the_ambient_key(
        o, {"amb-explicit": {"api_key": "${OLLAMA_API_KEY}"}}
    )

    assert o.go(alias="amb-explicit").status_code == 200

    assert headers_of(o)["authorization"] == f"Bearer {ENV_KEY}"


def test_an_entry_naming_an_unset_variable_does_not_fall_back_to_the_ambient_key(o):
    # An entry whose key variable is unset does not exist (issue #488), so no key,
    # ambient or otherwise, can be sent for it.
    registry = _registry_built_with_the_ambient_key(
        o, {"amb-unset": {"api_key": "${OLLAMA_KEY_THAT_IS_NOT_SET}"}}
    )

    assert "amb-unset" not in registry.aliases()
    with pytest.raises(ValueError):
        registry.resolve(None, "amb-unset")


def test_the_entrys_own_key_is_sent_as_a_bearer_token(o):
    o.go(alias="ol-key")

    assert headers_of(o)["authorization"] == f"Bearer {ENDPOINT_KEY}"


def test_a_registry_credential_header_is_sent_as_configured(o):
    o.go(alias="ol-header")

    headers = headers_of(o)
    assert headers["x-api-token"] == HEADER_KEY
    assert "authorization" not in headers


def test_a_registry_authorization_header_replaces_the_entrys_key(o):
    o.go(alias="ol-auth")

    assert headers_of(o)["authorization"] == "Bearer registry-own"


def test_no_key_is_required_at_any_address(o):
    assert o.go(alias="ol").status_code == 200


def test_a_user_and_password_in_the_address_are_never_basic_authentication(o):
    response = o.go(alias="ol-user")

    body = fails(response, 422, "unsupported_provider")
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert o.provider.requests == []
    assert "pw" not in response.text


def test_no_secret_is_in_any_reply(o):
    response = o.go(alias="ol-key")

    assert ENDPOINT_KEY not in response.text


def test_a_rotated_credential_header_value_keeps_the_pin_valid(o):
    token = o.pin("ol-header")
    config = copy.deepcopy(o.config)
    config["models"]["ol-header"]["extra_headers"]["X-Api-Token"] = (
        "rotated-value-0123456789"
    )
    use_registry(o.monkeypatch, config)

    response = o.client.post(
        URL, json={"messages": HELLO}, headers={**CALLER, "X-Foundry-Pin": token}
    )

    assert response.status_code == 200, response.text
    assert headers_of(o)["x-api-token"] == "rotated-value-0123456789"


# -------------------------------------------------------------- 2: the address


@pytest.mark.parametrize("alias", ["ol-api", "ol-chat"])
def test_an_address_that_already_names_the_api_is_refused_not_guessed(o, alias):
    body = fails(o.go(alias=alias), 422, "unsupported_provider")

    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert o.provider.requests == []


def test_an_ollama_pin_has_no_api_version_so_its_fingerprint_is_unchanged(o):
    ok = pins.verify_connection(o.pin("ol"))

    assert connections.routing_inputs(ok.connection).api_version is None


def test_a_changed_address_or_header_refuses_the_old_pin(o):
    token = o.pin("ol")
    config = copy.deepcopy(o.config)
    config["models"]["ol"]["extra_headers"] = {"X-Tenant": "other"}
    use_registry(o.monkeypatch, config)

    response = o.client.post(
        URL, json={"messages": HELLO}, headers={**CALLER, "X-Foundry-Pin": token}
    )

    fails(response, 409, "pin_connection_changed")
    assert o.provider.requests == []


# -------------------------------------------------------------- 7: the reply


def test_text_and_the_envelope(o):
    o.provider.reply_with({"json": native("hello there")})

    body = o.go().json()

    assert body["choices"][0]["message"]["content"] == "hello there"
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["foundry"]["provider_finish_reason"] == "stop"


def test_tool_calls_arguments_become_json_text_and_ids_are_assigned(o):
    o.provider.reply_with(
        {"json": native("", tool_calls=[tcall(), tcall("search", {"q": "é"})])}
    )

    message = o.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"]

    calls = message["tool_calls"]
    ids = [c["id"] for c in calls]
    assert [bool(SYNTHETIC.fullmatch(i)) for i in ids] == [True, True]
    assert [i.rsplit("_", 1)[1] for i in ids] == ["0", "1"]  # position kept
    assert len({i.rsplit("_", 1)[0] for i in ids}) == 1  # one token per response
    assert len(set(ids)) == 2
    assert [c["type"] for c in calls] == ["function", "function"]
    assert json.loads(calls[0]["function"]["arguments"]) == {"city": "Oslo"}
    assert json.loads(calls[1]["function"]["arguments"]) == {"q": "é"}
    assert message["content"] == ""


def test_a_valid_provider_identifier_is_preserved(o):
    o.provider.reply_with(
        {
            "json": native(
                "", tool_calls=[tcall(ident="call_abc"), tcall(ident="call_def")]
            )
        }
    )

    calls = o.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"][
        "tool_calls"
    ]

    assert [c["id"] for c in calls] == ["call_abc", "call_def"]


def test_duplicate_supplied_identifiers_are_a_controlled_error_not_repaired(o):
    o.provider.reply_with(
        {"json": native("", tool_calls=[tcall(ident="same"), tcall(ident="same")])}
    )

    body = fails(o.go(body={"tools": [WEATHER]}), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"


@pytest.mark.parametrize("ident", [5, ["x"], {"a": 1}, "x" * 500, "bad\nid"])
def test_an_unusable_supplied_identifier_is_a_controlled_error(o, ident):
    o.provider.reply_with({"json": native("", tool_calls=[tcall(ident=ident)])})

    fails(o.go(body={"tools": [WEATHER]}), 502, "provider_error")


@pytest.mark.parametrize("ident", [None, ""])
def test_a_missing_or_empty_identifier_is_assigned(o, ident):
    reply = native("", tool_calls=[tcall()])
    reply["message"]["tool_calls"][0]["id"] = ident
    o.provider.reply_with({"json": reply})

    calls = o.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"][
        "tool_calls"
    ]

    assert SYNTHETIC.fullmatch(calls[0]["id"])


def _as_sent_back(reply: Dict[str, Any]) -> Dict[str, Any]:
    """The assistant turn exactly as a caller replays it from a gateway reply."""
    message = dict(reply["choices"][0]["message"])
    message["role"] = "assistant"
    continuation = reply["foundry"].get("continuation")
    if continuation:
        message["foundry"] = {"continuation": continuation}
    return message


def test_identifier_less_calls_survive_three_successive_turns(o):
    # Slice 4 review, finding 1: the provider never supplies an identifier, and each
    # response used to number its calls from zero, so the second turn's call repeated
    # the first turn's and the whole conversation was then refused on the third
    # request. The model also repeats the very same call, which a content-derived
    # identifier could not tell apart.
    o.provider.reply_with(
        {"json": native("", tool_calls=[tcall("get_weather", {"city": "Oslo"})])},
        {"json": native("", tool_calls=[tcall("get_weather", {"city": "Oslo"})])},
        {"json": native("all done")},
    )
    user = {"role": "user", "content": "weather in Oslo?"}

    first = o.go(messages=[user], body={"tools": [WEATHER]})
    assert first.status_code == 200, first.text
    turn_one = _as_sent_back(first.json())

    second_request = [user, turn_one, result(turn_one["tool_calls"][0]["id"], "sunny")]
    second = o.go(messages=second_request, body={"tools": [WEATHER]})
    assert second.status_code == 200, second.text
    turn_two = _as_sent_back(second.json())

    assert (
        turn_one["tool_calls"][0]["id"] != turn_two["tool_calls"][0]["id"]
    )  # the same call, asked again, is still a different call
    third_request = [
        *second_request,
        turn_two,
        result(turn_two["tool_calls"][0]["id"], "rainy"),
    ]
    third = o.go(messages=third_request, body={"tools": [WEATHER]})

    assert third.status_code == 200, third.text
    assert len(o.provider.requests) == 3
    assert wire(o, 2)["messages"] == [
        {"role": "user", "content": "weather in Oslo?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "get_weather", "arguments": {"city": "Oslo"}}}
            ],
        },
        {"role": "tool", "content": "sunny", "tool_name": "get_weather"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "get_weather", "arguments": {"city": "Oslo"}}}
            ],
        },
        {"role": "tool", "content": "rainy", "tool_name": "get_weather"},
    ]
    assert "ollama_call" not in json.dumps(wire(o, 2))  # identifiers never go out


def test_the_turns_keep_their_own_names_and_order_when_calls_differ_and_repeat(o):
    # Turn one has two calls (different functions), turn two has two calls that
    # reuse those functions in the opposite order; the third request carries all
    # four, and each result is paired by name with its own call, in order.
    o.provider.reply_with(
        {
            "json": native(
                "",
                tool_calls=[
                    tcall("search", {"q": "a"}),
                    tcall("get_weather", {"city": "Oslo"}),
                ],
            )
        },
        {
            "json": native(
                "",
                tool_calls=[
                    tcall("get_weather", {"city": "Rome"}),
                    tcall("search", {"q": "b"}),
                ],
            )
        },
        {"json": native("done")},
    )
    user = {"role": "user", "content": "go"}
    first = _as_sent_back(o.go(messages=[user]).json())
    ids_one = [c["id"] for c in first["tool_calls"]]
    history = [user, first, result(ids_one[0], "found"), result(ids_one[1], "sunny")]
    second = _as_sent_back(o.go(messages=history).json())
    ids_two = [c["id"] for c in second["tool_calls"]]
    history += [second, result(ids_two[0], "rainy"), result(ids_two[1], "found b")]

    assert len({*ids_one, *ids_two}) == 4
    assert o.go(messages=history).status_code == 200
    names = [m.get("tool_name") for m in wire(o, 2)["messages"] if m["role"] == "tool"]
    assert names == ["search", "get_weather", "get_weather", "search"]
    contents = [m["content"] for m in wire(o, 2)["messages"] if m["role"] == "tool"]
    assert contents == ["found", "sunny", "rainy", "found b"]


def test_synthetic_identifiers_differ_between_responses_and_within_one(o):
    o.provider.reply_with({"json": native("", tool_calls=[tcall(), tcall(), tcall()])})

    def ids():
        message = o.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"]
        return [c["id"] for c in message["tool_calls"]]

    one, two = ids(), ids()

    assert len(set(one)) == 3 and len(set(two)) == 3
    assert not set(one) & set(two)


def test_a_synthetic_identifier_avoids_every_supplied_identifier_in_its_response(
    o, monkeypatch
):
    # With the per-response component pinned, a supplied identifier can land exactly
    # on a name the assigner would choose; the assigned ones must step around it.
    monkeypatch.setattr(ollama_route, "_response_token", lambda: "t")
    assert ollama_route._identifiers([{}, {}], 200, None)[1] == "ollama_call_t_1"
    taken = "ollama_call_t_1"  # exactly what the second call would be assigned
    o.provider.reply_with(
        {
            "json": native(
                "",
                tool_calls=[tcall(ident=taken), tcall(), tcall(ident="call_abc")],
            )
        }
    )

    calls = o.go(body={"tools": [WEATHER]}).json()["choices"][0]["message"][
        "tool_calls"
    ]

    ids = [c["id"] for c in calls]
    assert ids[0] == taken and ids[2] == "call_abc"
    assert ids[1] != taken
    assert len(set(ids)) == 3


def test_a_supplied_identifier_is_preserved_across_turns_beside_synthetic_ones(o):
    o.provider.reply_with(
        {"json": native("", tool_calls=[tcall(ident="call_abc")])},
        {"json": native("", tool_calls=[tcall(), tcall(ident="call_def")])},
        {"json": native("done")},
    )
    user = {"role": "user", "content": "go"}
    first = _as_sent_back(o.go(messages=[user]).json())
    assert first["tool_calls"][0]["id"] == "call_abc"
    history = [user, first, result("call_abc", "one")]
    second = _as_sent_back(o.go(messages=history).json())
    assert second["tool_calls"][1]["id"] == "call_def"
    synthetic = second["tool_calls"][0]["id"]
    history += [second, result(synthetic, "two"), result("call_def", "three")]

    assert o.go(messages=history).status_code == 200
    assert [m["content"] for m in wire(o, 2)["messages"] if m["role"] == "tool"] == [
        "one",
        "two",
        "three",
    ]


def test_a_conversation_that_reuses_an_identifier_is_still_refused(o):
    # The refusal stays: uniqueness is now met by assignment, not by relaxing it.
    messages = [
        {"role": "user", "content": "go"},
        assistant(call("same")),
        result("same", "one"),
        assistant(call("same")),
        result("same", "two"),
    ]

    body = refused_before_sending(o, messages=messages)

    assert "used by another tool call" in body["error"]["message"]


def test_empty_content_with_tool_calls_is_a_valid_reply(o):
    o.provider.reply_with({"json": native("", tool_calls=[tcall()])})

    response = o.go(body={"tools": [WEATHER]})

    assert response.status_code == 200
    assert response.json()["choices"][0]["finish_reason"] == "tool_calls"


# ----------------------------------------------- 7 and 13: thinking continuation


def test_thinking_is_returned_as_continuation_and_goes_back_unchanged(o):
    odd = "  step one\nwith spaces  and ünïcode  "
    o.provider.reply_with(
        {"json": native("", tool_calls=[tcall(ident="c1")], thinking=odd)}
    )

    first = o.go(body={"tools": [WEATHER]}).json()

    assert first["foundry"]["continuation"] == {"thinking": odd}
    assert "thinking" not in json.dumps(first["choices"])
    message = first["choices"][0]["message"]
    o.provider.reply_with({"json": native("done")})
    history = [
        {"role": "user", "content": "go"},
        {**message, "foundry": {"continuation": first["foundry"]["continuation"]}},
        result("c1"),
    ]
    assert o.go(messages=history, body={"tools": [WEATHER]}).status_code == 200
    second = wire(o, 1)
    assert second["messages"][1]["thinking"] == odd
    assert "think" not in second  # reasoning is never enabled beyond the pin


@pytest.mark.parametrize("value", [None, ""])
def test_absent_null_and_empty_thinking_are_no_continuation(o, value):
    reply = native()
    reply["message"]["thinking"] = value
    o.provider.reply_with({"json": reply})

    assert o.go().json()["foundry"]["continuation"] is None


@pytest.mark.parametrize("value", [5, True, [], ["x"], {}, {"a": 1}])
def test_thinking_that_is_not_text_is_a_controlled_error_with_usage_kept(o, value):
    reply = native()
    reply["message"]["thinking"] = value
    o.provider.reply_with({"json": reply})

    body = fails(o.go(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 11
    assert len(o.provider.requests) == 1


@pytest.mark.parametrize(
    "continuation",
    [
        {"reasoning_content": "x"},  # another route's key
        {"thinking_blocks": [{"type": "thinking", "thinking": "x"}]},
        {"thinking": ["x"]},  # the wrong shape
        {"thinking": 5},
    ],
)
def test_a_continuation_that_is_not_this_routes_is_refused_and_nothing_is_sent(
    o, continuation
):
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": "hi",
            "foundry": {"continuation": continuation},
        },
        {"role": "user", "content": "next"},
    ]

    refused_before_sending(o, messages=messages)


def test_malformed_unicode_in_a_returned_continuation_is_refused(o):
    token = o.pin("ol")
    raw = (
        b'{"messages":[{"role":"user","content":"go"},{"role":"assistant",'
        b'"content":"hi","foundry":{"continuation":{"thinking":"mark\\ud800"}}},'
        b'{"role":"user","content":"next"}]}'
    )

    response = o.client.post(
        URL,
        content=raw,
        headers={**CALLER, "X-Foundry-Pin": token, "Content-Type": "application/json"},
    )

    body = fails(response, 422, "invalid_request")
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert o.provider.requests == []


# --------------------------------------------------------- 8: finish reasons


@pytest.mark.parametrize(
    "reason, calls, finish, original",
    [
        ("stop", None, "stop", "stop"),
        ("stop", [tcall()], "tool_calls", "stop"),
        ("length", None, "length", "length"),
        ("length", [tcall()], "length", "length"),  # truncation beats a tool call
        ("load", None, None, "load"),
        ("unload", None, None, "unload"),
        ("something-new", None, None, "something-new"),
        (None, None, None, None),
        (7, None, None, None),
        ("x" * 200, None, None, None),
    ],
)
def test_finish_reasons(o, reason, calls, finish, original):
    o.provider.reply_with({"json": native("t", tool_calls=calls, done_reason=reason)})

    body = o.go(body={"tools": [WEATHER]}).json()

    assert body["choices"][0]["finish_reason"] == finish
    assert body["foundry"]["provider_finish_reason"] == original


# --------------------------------------------------------------- 9: usage (D6)

CACHED = {"prompt_eval_count": 11, "prompt_eval_cached_count": 8, "eval_count": 7}


@pytest.mark.parametrize(
    "stated, expected_in, expected_out",
    [
        ("default", 11, 7),
        (CACHED, 11, 7),  # the cached count is not reported, added or subtracted
        ({"prompt_eval_count": 11}, 11, None),
        ({"eval_count": 7}, None, 7),
        ({"prompt_eval_count": 0, "eval_count": 0}, 0, 0),
        ({"prompt_eval_count": -1, "eval_count": 7}, None, 7),
        ({"prompt_eval_count": 1.5, "eval_count": 7}, None, 7),
        ({"prompt_eval_count": "11", "eval_count": 7}, None, 7),
        ({"prompt_eval_count": True, "eval_count": True}, None, None),
        ({"prompt_eval_count": None, "eval_count": None}, None, None),
        (None, None, None),
    ],
    ids=[
        "both",
        "with-cached-count",
        "no-output",
        "no-input",
        "zero",
        "negative",
        "fractional",
        "text",
        "boolean",
        "null",
        "absent",
    ],
)
def test_usage_is_never_provider_and_stated_counts_are_kept(
    o, stated, expected_in, expected_out
):
    o.provider.reply_with({"json": native(usage=stated)})

    usage = o.go().json()["foundry"]["usage"]

    assert usage["source"] == "unknown"
    assert usage["input_tokens"] == expected_in
    assert usage["output_tokens"] == expected_out
    assert usage["cache_read_tokens"] is None
    assert usage["cache_write_tokens"] is None
    assert usage["reasoning_tokens"] is None


def test_an_error_reply_keeps_the_usage_it_stated(o):
    o.provider.reply_with({"json": native(done=False)})

    body = fails(o.go(), 502, "provider_error")

    assert body["foundry"]["usage"]["source"] == "unknown"
    assert body["foundry"]["usage"]["input_tokens"] == 11


# ----------------------------------------------------------- 10: error replies


@pytest.mark.parametrize("status", [400, 401, 404, 422, 429, 500, 503])
def test_a_provider_failure_is_exactly_one_request_and_never_repeats_its_text(
    o, status
):
    o.provider.reply_with(
        {"status": status, "json": {"error": "secret provider words"}}
    )

    response = o.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_status"] == status
    assert "secret provider words" not in response.text
    assert len(o.provider.requests) == 1


@pytest.mark.parametrize(
    "text",
    [
        "prompt exceeds the context length",
        "maximum context length is 4096 tokens",
        "context_length_exceeded",
        "input length exceeds context window",
    ],
)
def test_a_400_that_mentions_the_context_is_still_provider_error(o, text):
    o.provider.reply_with({"status": 400, "json": {"error": text}})

    body = fails(o.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 400


def test_a_redirect_is_one_request_and_not_followed(o):
    o.provider.reply_with({"redirect": "/elsewhere"})

    body = fails(o.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 307
    assert [r["path"] for r in o.provider.requests] == ["/api/chat"]


def test_a_hang_up_is_one_request_and_possibly_sent(o):
    o.provider.reply_with({"close": True})

    body = fails(o.go(), 502, "provider_unreachable")

    assert body["foundry"]["provider_attempt"] == "possibly_sent"
    assert len(o.provider.requests) == 1


# ---------------------------------------------------------- 11: malformed replies


@pytest.mark.parametrize(
    "step",
    [
        {"body": b"{not json"},
        {"body": b"\xff\xfe\xfd"},
        {"body": b""},
        {"body": gzip.compress(b'{"message":')[:-4], "encoding": "gzip"},
        {
            "body": gzip.compress(b'{"message":') + gzip.compress(b"{}}"),
            "encoding": "gzip",
        },
        # a streamed reply: several JSON objects, one per line
        {
            "body": (
                json.dumps(native("a", done=False)) + "\n" + json.dumps(native("b"))
            ).encode()
        },
    ],
    ids=["json", "utf8", "empty", "truncated-gzip", "two-members", "ndjson"],
)
def test_a_malformed_reply_is_a_controlled_error(o, step):
    o.provider.reply_with(step)

    body = fails(o.go(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(o.provider.requests) == 1


def _without(key):
    reply = native()
    del reply[key]
    return reply


MALFORMED = {
    "not-an-object": [],
    "text": "text",
    "done-false": native(done=False),
    "done-missing": _without("done"),
    "done-not-boolean": native(done="yes"),
    "message-missing": _without("message"),
    "message-not-object": {**native(), "message": "text"},
    "role-not-assistant": {
        **native(),
        "message": {"role": "user", "content": "x"},
    },
    "content-not-text": native(content=5),
    "content-missing": {**native(), "message": {"role": "assistant"}},
    "tool-call-without-name": native("", tool_calls=[{"function": {"arguments": {}}}]),
    "tool-call-name-empty": native("", tool_calls=[tcall(name="")]),
    "tool-call-arguments-text": native("", tool_calls=[tcall(args="x")]),
    "tool-call-arguments-list": native("", tool_calls=[tcall(args=[1])]),
    "tool-call-not-an-object": native("", tool_calls=["x"]),
    "tool-calls-not-a-list": native("", tool_calls={"function": {}}),
}


@pytest.mark.parametrize("reply", list(MALFORMED.values()), ids=list(MALFORMED))
def test_a_reply_that_is_not_a_native_message_is_controlled(o, reply):
    o.provider.reply_with({"json": reply})

    body = fails(o.go(body={"tools": [WEATHER]}), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert "synthetic answer" not in json.dumps(body)


def test_malformed_unicode_in_a_reply_is_a_controlled_error(o):
    for reply in (
        native("mark\ud800"),
        native("", tool_calls=[tcall(args={"k": "mark\udc00"})]),
    ):
        o.provider.reply_with({"json": reply})

        response = o.go(body={"tools": [WEATHER]})

        fails(response, 502, "provider_error")
        assert "mark" not in response.text


def test_an_oversize_reply_is_refused(o):
    o.provider.reply_with({"body": b" " * 400_000})

    fails(o.go(max_output_tokens=1), 502, "provider_error")


# ------------------------------------------------ 12: an error beside a message


@pytest.mark.parametrize("error", ["boom", {"message": "boom"}, 500, False, 0, ""])
def test_a_non_null_error_beside_a_message_is_refused(o, error):
    o.provider.reply_with({"json": native(extra={"error": error})})

    response = o.go()

    body = fails(response, 502, "provider_error")
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 11
    assert "synthetic answer" not in response.text
    assert len(o.provider.requests) == 1


def test_a_null_error_does_not_spoil_a_good_reply(o):
    o.provider.reply_with({"json": native(extra={"error": None})})

    assert o.go().status_code == 200


# ----------------------------------------------- 14: one request, no ambient setup


def test_a_failure_before_transmission_sends_nothing(o):
    for body, code in (
        ({"messages": []}, "invalid_request"),
        ({"max_tokens": 10**9}, "over_ceiling"),
        ({"tools": "x"}, "invalid_request"),
    ):
        response = o.go(body=body)
        assert response.json()["error"]["code"] == code
        assert response.json()["foundry"]["provider_attempt"] == "not_sent"
    assert o.provider.requests == []


def test_the_ambient_ollama_proxy_and_certificate_environment_change_nothing(o):
    o.monkeypatch.setenv("OLLAMA_API_BASE", "http://127.0.0.1:1")
    o.monkeypatch.setenv("OLLAMA_API_KEY", ENV_KEY)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        o.monkeypatch.setenv(name, "http://127.0.0.1:1")
    o.monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")

    assert o.go().status_code == 200
    assert [r["path"] for r in o.provider.requests] == ["/api/chat"]  # no /api/show


# --------------------------------------------------------------- the module


def test_the_validator_of_the_neutral_request_is_the_one_the_adapter_builds_from(o):
    ok = pins.verify_connection(o.pin("ol"))
    request = completion_request.parse({"messages": HELLO}, ok.claims)

    outbound = ollama_route.build(ok, request)

    assert outbound.url.endswith("/api/chat")
    assert outbound.max_tokens == 8192
