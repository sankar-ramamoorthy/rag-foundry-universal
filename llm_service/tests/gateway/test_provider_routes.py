"""The NVIDIA NIM, Groq and OpenRouter routes (spec 022, slice 3, task S3-2;
criteria 1 to 4, 7 to 14, 17 and 18).

All three speak the OpenAI-compatible dialect through the same adapter with a
different profile, so every test here runs once per route against the loopback
mock provider. Nothing reaches a real provider: the network guard fails any test
that tries.
"""

import gzip
import json
from types import SimpleNamespace
from typing import Any, Dict

import pytest

from src.gateway import completion_request, connections, pins
from src.gateway.completions import adapter_for
from src.gateway.errors import GatewayError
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
HEADER_KEY = "synthetic-header-key-0123456789"
ENV_KEY = "synthetic-env-key-0123456789"
USER = {"messages": [{"role": "user", "content": "hello"}]}
TOOL = {
    "type": "function",
    "function": {"name": "read_file", "parameters": {"type": "object"}},
}

ROUTES = {
    "nvidia_nim": SimpleNamespace(
        model="nvidia_nim/meta/llama3-8b-instruct",
        sent="meta/llama3-8b-instruct",
        env="NVIDIA_API_KEY",
        key="reasoning_content",
        value="synthetic thought",
    ),
    "groq": SimpleNamespace(
        model="groq/llama-3.1-8b-instant",
        sent="llama-3.1-8b-instant",
        env="GROQ_API_KEY",
        key="reasoning",
        value="synthetic thought",
    ),
    "openrouter": SimpleNamespace(
        model="openrouter/anthropic/claude-x",
        sent="anthropic/claude-x",
        env="OPENROUTER_API_KEY",
        key="reasoning_details",
        value=[{"type": "reasoning.text", "text": "t", "signature": "s"}],
    ),
}
ALL_KEY_VARIABLES = [r.env for r in ROUTES.values()] + [
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
]


def configure(served, route, monkeypatch, **entries):
    """The registry with, for this route: ``keyed`` (an api_key), ``plain`` (no
    key), ``header`` (a credential Authorization header and an api_key) and
    ``default`` (no address, so the provider's hosted address)."""
    config = provider_config(served.provider.url)
    base = f"{served.provider.url}/v1"
    config["models"].update(
        {
            "keyed": {"model": route.model, "api_base": base, "api_key": ENDPOINT_KEY},
            "plain": {"model": route.model, "api_base": base},
            "header": {
                "model": route.model,
                "api_base": base,
                "api_key": ENDPOINT_KEY,
                "extra_headers": {"Authorization": f"Bearer {HEADER_KEY}"},
                "credential_headers": ["Authorization"],
            },
            "default": {"model": route.model},
        }
    )
    config["models"].update(entries)
    use_registry(monkeypatch, config)
    names = {"keyed", "plain", "header", "default", *entries}
    approvals = [{"kind": "alias", "name": n} for n in sorted(names)]
    response = served.client.put(SETTINGS, json={"approve": approvals}, headers=ADMIN)
    assert response.status_code == 200, response.text


@pytest.fixture(params=list(ROUTES))
def r(request, served, monkeypatch):
    route = ROUTES[request.param]
    route.provider = request.param
    configure(served, route, monkeypatch)
    served.route = route
    served.monkeypatch = monkeypatch

    def call(body=None, alias="keyed", **options):
        token = served.pin(alias, **options)
        return served.client.post(
            URL,
            json={**USER, **(body or {})},
            headers={**CALLER, "X-Foundry-Pin": token},
        )

    served.go = call
    return served


def sent(served) -> Dict[str, Any]:
    assert len(served.provider.requests) == 1
    return served.provider.requests[0]["json"]


def headers_of(served) -> Dict[str, str]:
    return served.provider.requests[0]["headers"]


def verified(served, alias="keyed", **options):
    return pins.verify_connection(served.pin(alias, **options))


def build(served, alias="keyed", body=None, **options):
    ok = verified(served, alias, **options)
    request = completion_request.parse({**USER, **(body or {})}, ok.claims)
    return adapter_for(ok.claims.provider).build(ok, request)


def failure(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    return body


# ------------------------------------------- 1: path, model, authentication


def test_the_mock_gets_the_pinned_model_at_the_completions_path(r):
    assert r.go().status_code == 200

    request = r.provider.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["json"]["model"] == r.route.sent
    assert request["headers"]["authorization"] == f"Bearer {ENDPOINT_KEY}"
    assert "anthropic-version" not in request["headers"]
    assert "x-api-key" not in request["headers"]


def test_the_reply_names_the_full_pinned_route(r):
    body = r.go().json()

    assert body["model"] == r.route.model
    assert body["foundry"]["model"] == r.route.model


# ------------------------------------------------- 2: credentials, privacy


def test_a_registry_credential_header_beats_the_api_key(r):
    assert r.go(alias="header").status_code == 200

    request = r.provider.requests[0]
    assert request["headers"]["authorization"] == f"Bearer {HEADER_KEY}"
    assert request["header_names"].count("Authorization") == 1


def test_the_entry_api_key_beats_the_environment_variable(r):
    r.monkeypatch.setenv(r.route.env, ENV_KEY)

    r.go()

    assert headers_of(r)["authorization"] == f"Bearer {ENDPOINT_KEY}"


def test_the_environment_variable_is_the_last_resort(r):
    r.monkeypatch.setenv(r.route.env, ENV_KEY)

    r.go(alias="plain")

    assert headers_of(r)["authorization"] == f"Bearer {ENV_KEY}"


def test_a_self_hosted_address_may_carry_no_key(r):
    assert r.go(alias="plain").status_code == 200

    assert "authorization" not in headers_of(r)


def test_another_routes_key_variable_is_never_used(r):
    for name in ALL_KEY_VARIABLES:
        if name != r.route.env:
            r.monkeypatch.setenv(name, "must-not-be-sent-" + name)
    r.monkeypatch.setenv("NVIDIA_NIM_API_KEY", "must-not-be-sent-nim-alias")

    r.go(alias="plain")

    assert "authorization" not in headers_of(r)
    assert "must-not-be-sent" not in json.dumps(headers_of(r))


def test_openai_account_selectors_are_not_sent_to_these_routes(r):
    r.monkeypatch.setenv("OPENAI_ORGANIZATION", "org-env")
    r.monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-env")

    r.go()

    assert "openai-organization" not in headers_of(r)
    assert "openai-project" not in headers_of(r)


def test_attribution_headers_come_only_from_the_registry(r):
    for name in ("OR_SITE_URL", "OR_APP_NAME", "HTTP_REFERER", "X_TITLE"):
        r.monkeypatch.setenv(name, "from-the-environment")

    r.go()

    assert "http-referer" not in headers_of(r) and "x-title" not in headers_of(r)


def test_a_registry_attribution_header_is_sent_and_fingerprinted(r):
    configure(
        r,
        r.route,
        r.monkeypatch,
        keyed={
            "model": r.route.model,
            "api_base": f"{r.provider.url}/v1",
            "api_key": ENDPOINT_KEY,
            "extra_headers": {"HTTP-Referer": "https://app.example/one"},
        },
    )
    token = r.pin("keyed")
    r.client.post(
        URL, json=USER, headers={**CALLER, "X-Foundry-Pin": token}
    ).raise_for_status()
    assert headers_of(r)["http-referer"] == "https://app.example/one"

    configure(
        r,
        r.route,
        r.monkeypatch,
        keyed={
            "model": r.route.model,
            "api_base": f"{r.provider.url}/v1",
            "api_key": ENDPOINT_KEY,
            "extra_headers": {"HTTP-Referer": "https://app.example/two"},
        },
    )
    again = r.client.post(URL, json=USER, headers={**CALLER, "X-Foundry-Pin": token})

    failure(again, 409, "pin_connection_changed")
    assert len(r.provider.requests) == 1


def test_no_secret_reaches_a_reply_or_a_log(r, caplog):
    caplog.set_level("DEBUG")
    r.monkeypatch.setenv(r.route.env, ENV_KEY)
    r.provider.reply_with({"status": 401, "json": {"error": {"message": ENDPOINT_KEY}}})

    bad = r.go()
    r.provider.reply_with({"json": completion()})
    good = r.go(alias="plain")

    for response in (bad, good):
        assert ENDPOINT_KEY not in response.text and ENV_KEY not in response.text
    assert ENDPOINT_KEY not in caplog.text and ENV_KEY not in caplog.text


def test_a_key_is_required_at_the_hosted_address(r):
    with pytest.raises(GatewayError) as caught:
        build(r, "default")

    assert caught.value.code == "unsupported_provider"
    assert caught.value.provider_attempt == "not_sent"
    assert r.route.env not in caught.value.message


def test_the_hosted_address_with_the_environment_key(r):
    r.monkeypatch.setenv(r.route.env, ENV_KEY)

    outbound = build(r, "default")

    assert outbound.url == (
        connections.DEFAULT_ADDRESS[r.route.provider] + "/chat/completions"
    )
    assert outbound.headers["Authorization"] == f"Bearer {ENV_KEY}"
    assert r.provider.requests == []


def test_a_registry_credential_header_satisfies_the_hosted_key_rule(r):
    configure(
        r,
        r.route,
        r.monkeypatch,
        default={
            "model": r.route.model,
            "extra_headers": {"Authorization": f"Bearer {HEADER_KEY}"},
            "credential_headers": ["Authorization"],
        },
    )

    outbound = build(r, "default")

    assert outbound.headers["Authorization"] == f"Bearer {HEADER_KEY}"


@pytest.mark.parametrize("key", ["bad\nkey", "bad\x00key", "with\rreturn"])
def test_a_key_that_cannot_be_a_header_is_refused_without_echoing_it(r, key):
    configure(
        r,
        r.route,
        r.monkeypatch,
        keyed={
            "model": r.route.model,
            "api_base": f"{r.provider.url}/v1",
            "api_key": key,
        },
    )

    with pytest.raises(GatewayError) as caught:
        build(r)

    assert caught.value.code == "unsupported_provider"
    assert "bad" not in caught.value.message


# ------------------------------------------------ 3: reconfiguration


@pytest.mark.parametrize(
    "change",
    [
        {"api_base": "http://127.0.0.1:9/v1"},
        {"extra_headers": {"X-Tenant": "team-b"}},
    ],
    ids=["address", "header"],
)
def test_a_change_after_verification_is_refused_before_sending(r, change):
    token = r.pin("keyed")
    entry = {
        "model": r.route.model,
        "api_base": f"{r.provider.url}/v1",
        "api_key": ENDPOINT_KEY,
        **change,
    }
    configure(r, r.route, r.monkeypatch, keyed=entry)
    r.client.put(SETTINGS, json={"approve": []}, headers=ADMIN)

    response = r.client.post(URL, json=USER, headers={**CALLER, "X-Foundry-Pin": token})

    failure(response, 409, "pin_connection_changed")
    assert r.provider.requests == []


def test_these_routes_have_no_api_version_in_their_fingerprint(r):
    inputs = connections.routing_inputs(connections.resolve("keyed"))

    assert inputs.api_version is None


# --------------------------------------------------------- 4: settings


def test_every_supported_setting_is_applied(r):
    r.go(settings={"temperature": 0.25, "top_p": 0.9, "seed": 7})

    body = sent(r)
    assert (body["temperature"], body["top_p"], body["seed"]) == (0.25, 0.9, 7)


def test_reasoning_default_sends_nothing(r):
    r.go(settings={"reasoning": "default"})

    assert not {"reasoning", "reasoning_effort"} & set(sent(r))


@pytest.mark.parametrize(
    "settings,field",
    [
        ({"reasoning": "off"}, "settings.reasoning"),
        ({"context_window": 4096}, "settings.context_window"),
    ],
)
def test_a_setting_the_route_cannot_apply_is_refused_naming_the_field(
    r, settings, field
):
    with pytest.raises(GatewayError) as caught:
        r.pin("keyed", settings=settings)

    assert caught.value.code == "unsupported_setting"
    assert caught.value.field == field
    assert r.provider.requests == []


@pytest.mark.parametrize("setting", ["stream", "n", "temperature", "top_p", "seed"])
def test_a_caller_cannot_send_a_setting_the_pin_fixes(r, setting):
    response = r.go({setting: 1})

    body = failure(response, 422, "unsupported_setting")
    assert body["error"]["field"] == setting
    assert r.provider.requests == []


@pytest.mark.parametrize(
    "settings",
    [{"top_p": 0}, {"top_p": 1.5}, {"temperature": -0.1}, {"temperature": 2.1}],
)
def test_the_public_pin_ranges_are_unchanged(r, settings):
    with pytest.raises(GatewayError) as caught:
        r.pin("keyed", settings=settings)

    assert caught.value.code == "invalid_request"


def test_the_pin_ranges_that_hold_are_still_accepted(r):
    r.pin("keyed", settings={"top_p": 1, "temperature": 2})
    r.pin("keyed", settings={"top_p": 0.01, "temperature": 0})


# -------------------------------------------------------------- 7: usage


def test_usage_uncached_cached_partial_and_malformed(r):
    cases = [
        (
            {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            ("provider", 11, 7, None),
        ),
        (
            {
                "prompt_tokens": 11,
                "completion_tokens": 7,
                "prompt_tokens_details": {"cached_tokens": 4},
            },
            ("provider", 11, 7, 4),
        ),
        ({"prompt_tokens": 11}, ("unknown", 11, None, None)),
        ({"prompt_tokens": -1, "completion_tokens": 7}, ("unknown", None, 7, None)),
        (
            {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 99},
            ("unknown", 11, 7, None),
        ),
    ]
    for usage, expected in cases:
        r.provider.reply_with({"json": completion(usage=usage)})
        shown = r.go().json()["foundry"]["usage"]
        assert (
            shown["source"],
            shown["input_tokens"],
            shown["output_tokens"],
            shown["cache_read_tokens"],
        ) == expected


def test_a_cached_count_is_not_added_to_the_input(r):
    r.provider.reply_with(
        {
            "json": completion(
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 5,
                    "prompt_tokens_details": {"cached_tokens": 60},
                    "completion_tokens_details": {"reasoning_tokens": 3},
                }
            )
        }
    )

    shown = r.go().json()["foundry"]["usage"]

    assert shown["input_tokens"] == 100 and shown["output_tokens"] == 5
    assert shown["cache_read_tokens"] == 60 and shown["reasoning_tokens"] == 3


def test_openrouter_style_cost_is_ignored(r):
    usage = {"prompt_tokens": 3, "completion_tokens": 2, "cost": 0.0042}
    r.provider.reply_with({"json": completion(usage=usage)})

    shown = r.go().json()["foundry"]["usage"]

    assert "cost" not in json.dumps(shown) and shown["source"] == "provider"


def test_absent_usage_stays_unknown(r):
    r.provider.reply_with({"json": completion(drop_usage=True)})

    assert r.go().json()["foundry"]["usage"]["source"] == "unknown"


# ------------------------------------------------------ 8: finish reasons


@pytest.mark.parametrize(
    "given,mapped",
    [
        ("stop", "stop"),
        ("length", "length"),
        ("tool_calls", "tool_calls"),
        ("content_filter", "content_filter"),
        ("error", None),
        ("something_new", None),
    ],
)
def test_every_finish_mapping_keeps_the_original(r, given, mapped):
    r.provider.reply_with({"json": completion(finish=given)})

    body = r.go().json()

    assert body["choices"][0]["finish_reason"] == mapped
    assert body["foundry"]["provider_finish_reason"] == given


def test_truncation_keeps_its_precedence_over_a_tool_call(r):
    r.provider.reply_with(
        {
            "json": completion(
                None, tool_calls=[tool_call(arguments='{"p":')], finish="length"
            )
        }
    )

    body = r.go({"tools": [TOOL]}).json()

    assert body["choices"][0]["finish_reason"] == "length"


# ----------------------------------------------------- 9: errors and overflow


@pytest.mark.parametrize(
    "payload",
    [
        {"error": {"code": "context_length_exceeded"}},
        {"error": {"message": "This model's maximum context length is 8192"}},
    ],
)
def test_a_400_with_an_overflow_signal_is_context_exceeded(r, payload):
    r.provider.reply_with({"status": 400, "json": payload})

    body = failure(r.go(), 502, "context_exceeded")

    assert body["foundry"]["provider_status"] == 400
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert "8192" not in json.dumps(body)


def test_any_other_400_is_a_provider_error(r):
    r.provider.reply_with({"status": 400, "json": {"error": {"message": "bad"}}})

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 400


def test_a_200_carrying_an_error_object_is_controlled_and_sanitized(r):
    r.provider.reply_with(
        {
            "json": {
                "error": {"message": "SECRET-PROVIDER-TEXT", "code": 429},
                "usage": {"prompt_tokens": 4, "completion_tokens": 0},
            }
        }
    )

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 4
    assert "SECRET-PROVIDER-TEXT" not in json.dumps(body)


# ------------------------------------------------------- 10: continuation


def test_continuation_round_trips_on_the_routes_own_key(r):
    r.provider.reply_with(
        {
            "json": completion(
                None,
                tool_calls=[tool_call()],
                finish="tool_calls",
                message_extra={r.route.key: r.route.value},
            )
        }
    )
    first = r.go({"tools": [TOOL]}).json()
    carried = first["foundry"]["continuation"]
    assert carried == {r.route.key: r.route.value}
    assert r.route.key not in first["choices"][0]["message"]

    r.provider.reply_with({"json": completion("done")})
    assistant = {**first["choices"][0]["message"], "foundry": {"continuation": carried}}
    second = r.go(
        {
            "messages": [
                USER["messages"][0],
                assistant,
                {"role": "tool", "tool_call_id": "call_1", "content": "ok"},
            ],
            "tools": [TOOL],
        }
    )

    assert second.status_code == 200, second.text
    wire = r.provider.requests[1]["json"]["messages"][1]
    assert wire[r.route.key] == r.route.value
    assert "foundry" not in wire and "continuation" not in wire


def test_a_continuation_in_the_wrong_shape_is_refused_and_nothing_is_sent(r):
    wrong = 5 if isinstance(r.route.value, list) else [{"a": 1}]
    messages = [
        USER["messages"][0],
        {
            "role": "assistant",
            "content": "x",
            "foundry": {"continuation": {r.route.key: wrong}},
        },
        {"role": "user", "content": "more"},
    ]

    body = failure(r.go({"messages": messages}), 422, "invalid_request")

    assert body["error"]["field"].endswith(r.route.key)
    assert r.provider.requests == []


def test_another_routes_continuation_key_is_refused(r):
    other = "thinking_blocks"
    messages = [
        USER["messages"][0],
        {
            "role": "assistant",
            "content": "x",
            "foundry": {"continuation": {other: [{"a": 1}]}},
        },
        {"role": "user", "content": "more"},
    ]

    failure(r.go({"messages": messages}), 422, "invalid_request")
    assert r.provider.requests == []


def test_an_absent_or_empty_reply_continuation_is_no_continuation(r):
    empty = "" if isinstance(r.route.value, str) else []
    for value in (None, empty):
        r.provider.reply_with(
            {"json": completion("x", message_extra={r.route.key: value})}
        )

        assert r.go().json()["foundry"]["continuation"] is None


@pytest.mark.parametrize("value", [5, 1.5, True, ["a"], [], {"a": 1}, {}])
def test_a_text_route_refuses_a_continuation_that_is_not_text(r, value):
    """Finding 3: a present value of the wrong type is an error, not silence."""
    if not isinstance(r.route.value, str):
        pytest.skip("object-list route")
    r.provider.reply_with(
        {
            "json": completion(
                "x",
                message_extra={r.route.key: value},
                usage={"prompt_tokens": 4, "completion_tokens": 2},
            )
        }
    )

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 4
    assert len(r.provider.requests) == 1
    assert "foundry" not in body or "continuation" not in body["foundry"]


def test_a_200_with_an_error_and_valid_choices_is_refused(r):
    """Finding 4: success and error in one reply is not a reply to trust."""
    reply = completion(
        "an answer that looks fine",
        usage={"prompt_tokens": 4, "completion_tokens": 2},
    )
    reply["error"] = {"message": "SECRET-PROVIDER-TEXT", "code": 429, "type": "x"}
    r.provider.reply_with({"json": reply})

    response = r.go()

    body = failure(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == 200
    assert body["foundry"]["usage"]["input_tokens"] == 4
    assert "SECRET-PROVIDER-TEXT" not in response.text
    assert "an answer that looks fine" not in response.text
    assert len(r.provider.requests) == 1


@pytest.mark.parametrize(
    "value",
    [
        5,
        "text",
        [1],
        [{"a": 1}, "x"],
        [{"a": {"b": {"c": {"d": {"e": {"f": {"g": {}}}}}}}}],
    ],
)
def test_an_object_route_never_returns_what_it_could_not_accept_back(r, value):
    if isinstance(r.route.value, str):
        pytest.skip("text route")
    r.provider.reply_with({"json": completion("x", message_extra={r.route.key: value})})

    response = r.go()

    body = failure(response, 502, "provider_error")
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(r.provider.requests) == 1


# ----------------------------------------------- 11: malformed replies


@pytest.mark.parametrize(
    "step",
    [
        {"body": b"{not json"},
        {"body": b"\xff\xfe\xfd"},
        {"body": b""},
        {"body": b"[1, 2]"},
        {"body": gzip.compress(b'{"choices":')[:-4], "encoding": "gzip"},
        {
            "body": gzip.compress(b'{"choices":') + gzip.compress(b"[]}"),
            "encoding": "gzip",
        },
    ],
    ids=["json", "utf8", "empty", "not-an-object", "truncated-gzip", "two-members"],
)
def test_a_malformed_reply_is_a_controlled_error(r, step):
    r.provider.reply_with(step)

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["provider_attempt"] == "response_received"
    assert len(r.provider.requests) == 1


def test_malformed_unicode_in_a_reply_is_a_controlled_error(r):
    r.provider.reply_with({"json": completion("mark\ud800")})

    body = failure(r.go(), 502, "provider_error")

    assert "mark" not in json.dumps(body)


def test_an_oversize_reply_is_refused(r):
    token = r.pin("keyed", max_output_tokens=1)
    r.provider.reply_with({"body": b" " * 400_000})

    response = r.client.post(URL, json=USER, headers={**CALLER, "X-Foundry-Pin": token})

    failure(response, 502, "provider_error")


# --------------------------------------------- 12: at most one request


@pytest.mark.parametrize("status", [400, 401, 404, 422, 429, 500, 503])
def test_a_provider_failure_is_exactly_one_request(r, status):
    r.provider.reply_with({"status": status, "json": {"error": {"message": "x"}}})

    failure(r.go(), 502, "provider_error")

    assert len(r.provider.requests) == 1


def test_a_redirect_is_one_request_and_not_followed(r):
    r.provider.reply_with({"redirect": "/elsewhere"})

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["provider_status"] == 307
    assert [q["path"] for q in r.provider.requests] == ["/v1/chat/completions"]


def test_a_hang_up_is_one_request_and_possibly_sent(r):
    r.provider.reply_with({"close": True})

    body = failure(r.go(), 502, "provider_unreachable")

    assert body["foundry"]["provider_attempt"] == "possibly_sent"
    assert len(r.provider.requests) == 1


@pytest.mark.parametrize(
    "body,code",
    [
        ({"messages": []}, "invalid_request"),
        ({"max_tokens": 10**9}, "over_ceiling"),
        ({"response_format": {"type": "json_schema"}}, "unsupported_setting"),
        ({"tools": "x"}, "invalid_request"),
    ],
)
def test_a_failure_before_transmission_sends_nothing(r, body, code):
    response = r.go(body)

    assert response.json()["error"]["code"] == code
    assert response.json()["foundry"]["provider_attempt"] == "not_sent"
    assert r.provider.requests == []


def test_proxy_and_certificate_environment_are_ignored(r):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        r.monkeypatch.setenv(name, "http://127.0.0.1:1")
    r.monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")

    assert r.go().status_code == 200
    assert len(r.provider.requests) == 1


def test_an_address_environment_override_is_not_used(r):
    r.monkeypatch.setenv("NVIDIA_NIM_API_BASE", "http://127.0.0.1:9/elsewhere")
    r.monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:9/elsewhere")
    r.monkeypatch.setenv(r.route.env, ENV_KEY)

    outbound = build(r, "default")

    assert outbound.url == (
        connections.DEFAULT_ADDRESS[r.route.provider] + "/chat/completions"
    )


# ------------------------------------------------------------ 14: OpenRouter

FIXED = {"require_parameters": True, "allow_fallbacks": False}


def test_openrouter_sends_its_fixed_provider_object_every_time(r):
    if r.route.provider != "openrouter":
        r.go()
        assert "provider" not in sent(r)
        return
    r.go()
    r.go({"messages": [*USER["messages"], {"role": "assistant", "content": "x"}]})

    assert [b["provider"] for b in r.provider.bodies()] == [FIXED, FIXED]


@pytest.mark.parametrize(
    "extra",
    [
        {"provider": {"allow_fallbacks": True}},
        {"provider": {"order": ["x"]}},
        {"models": ["a/b", "c/d"]},
        {"route": "fallback"},
        {"transforms": ["middle-out"]},
    ],
)
def test_a_caller_cannot_override_the_provider_or_ask_for_fallbacks(r, extra):
    response = r.go(extra)

    body = failure(response, 422, "invalid_request")
    assert body["error"]["field"] in extra
    assert r.provider.requests == []


def test_the_fixed_object_cannot_be_altered_by_a_call(r):
    if r.route.provider != "openrouter":
        pytest.skip("OpenRouter only")
    r.go()
    r.go()

    assert r.provider.bodies()[0]["provider"] == FIXED
    assert r.provider.bodies()[1]["provider"] == FIXED
    assert "models" not in r.provider.bodies()[0]


# -------------------------------------------------- 18: sanitized refusals

SECRETS = ("SECRET-PROVIDER-TEXT", "secret_provider_code", "secret_type", "secret_arg")


@pytest.mark.parametrize("status", [400, 404, 422])
def test_a_model_specific_refusal_is_sanitized(r, status):
    r.provider.reply_with(
        {
            "status": status,
            "json": {
                "error": {
                    "message": "SECRET-PROVIDER-TEXT: model lacks top_p",
                    "code": "secret_provider_code",
                    "type": "secret_type",
                    "param": "secret_arg",
                },
                "code": "secret_provider_code",
            },
        }
    )

    response = r.go()

    body = failure(response, 502, "provider_error")
    text = response.text
    assert not any(secret in text for secret in SECRETS)
    assert set(body["error"]) <= {"code", "message"}
    assert set(body["foundry"]) <= {"provider_attempt", "provider_status", "usage"}
    assert body["foundry"]["provider_attempt"] == "response_received"
    assert body["foundry"]["provider_status"] == status
    assert "provider_error_code" not in text


def test_a_refusal_keeps_the_usage_the_provider_stated(r):
    r.provider.reply_with(
        {
            "status": 400,
            "json": {
                "error": {"message": "x"},
                "usage": {"prompt_tokens": 9, "completion_tokens": 0},
            },
        }
    )

    body = failure(r.go(), 502, "provider_error")

    assert body["foundry"]["usage"]["input_tokens"] == 9
