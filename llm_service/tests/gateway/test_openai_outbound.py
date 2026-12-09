"""The provider request the OpenAI-compatible route builds (spec 022 FR-005,
FR-006, FR-014, FR-028, FR-040, FR-041; slice 2 criteria 5, 6, 7).

The three source-review requirements are tested here at the point where the
request is made: the pinned model is the model sent, the routing inputs sent are
the ones that were fingerprinted, and no pinned setting is silently dropped.
"""

import dataclasses
import json
from typing import Any, Dict

import pytest

from src.core import model_registry
from src.gateway import completion_request, openai_route, pins
from src.gateway.errors import GatewayError
from tests.gateway.conftest import (
    ENDPOINT_KEY,
    HEADER_SECRET,
    provider_config,
    use_registry,
)

USER = {"messages": [{"role": "user", "content": "hello"}]}


def verified_for(served, model="mock", **options):
    return pins.verify_connection(served.pin(model, **options))


def build(served, body=None, model="mock", verified=None, **options):
    verified = verified or verified_for(served, model, **options)
    request = completion_request.parse({**USER, **(body or {})}, verified.claims)
    return openai_route.build(verified, request)


def sent(outbound) -> Dict[str, Any]:
    return json.loads(outbound.body)


def header_names(outbound):
    return {name.lower() for name in outbound.headers}


def refused(served, code, body=None, **kw):
    with pytest.raises(GatewayError) as caught:
        build(served, body, **kw)
    assert caught.value.code == code, caught.value.message
    assert caught.value.provider_attempt == "not_sent"
    return caught.value


def reconfigure(served, monkeypatch, alias="mock", **entry):
    config = provider_config(served.provider.url)
    config["models"][alias] = {**config["models"][alias], **entry}
    use_registry(monkeypatch, config)


# ----------------------------------------------------- where the request goes


def test_the_request_goes_to_the_address_with_the_completions_path(served):
    outbound = build(served)

    assert outbound.url == f"{served.provider.url}/v1/chat/completions"


def test_a_query_in_the_address_stays_after_the_path(served, monkeypatch):
    config = provider_config(served.provider.url)
    config["models"]["mock"]["api_base"] = f"{served.provider.url}/v1/?api-version=3"
    use_registry(monkeypatch, config)
    served.client.put(
        "/v1/gateway/admin/settings",
        json={"approve": [{"kind": "alias", "name": "mock"}]},
        headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
    )

    outbound = build(served)

    assert outbound.url == f"{served.provider.url}/v1/chat/completions?api-version=3"


def test_only_the_openai_route_is_available(served):
    for model in ("local", "fast", "grok"):
        served.client.put(
            "/v1/gateway/admin/settings",
            json={"approve": [{"kind": "alias", "name": model}]},
            headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
        )
        err = refused(served, "unsupported_provider", model=model)
        assert "not available" in err.message


# --------------------------------------------------------- the pinned model


def test_the_model_sent_is_the_pinned_model(served):
    assert sent(build(served))["model"] == "mock-model"


def test_the_old_pin_survives_a_repointed_alias_and_sends_the_old_model(
    served, monkeypatch
):
    token = served.pin()  # on openai/mock-model
    reconfigure(served, monkeypatch, model="openai/other-model")

    verified = pins.verify_connection(token)
    outbound = build(served, verified=verified)

    assert verified.connection.route == "openai/other-model"
    assert verified.claims.route == "openai/mock-model"
    assert sent(outbound)["model"] == "mock-model"


def test_an_endpoint_pin_sends_its_model_never_the_probe(served):
    verified = pins.verify_connection(served.pin("mockep/chosen-model"))

    assert verified.connection.route == "openai/probe"
    assert sent(build(served, verified=verified))["model"] == "chosen-model"


def test_a_model_name_with_a_slash_is_kept_whole(served):
    verified = pins.verify_connection(served.pin("mockep/org/model-x"))

    assert sent(build(served, verified=verified))["model"] == "org/model-x"


def test_a_pin_whose_route_belongs_to_another_provider_is_refused(served):
    verified = verified_for(served)
    forged = dataclasses.replace(verified.claims, route="anthropic/claude-x")

    refused(
        served,
        "unsupported_provider",
        verified=dataclasses.replace(verified, claims=forged),
    )


# --------------------------------------------- routing inputs and fingerprint


EXPECTED_HEADERS = {
    "content-type",
    "accept",
    "accept-encoding",
    "user-agent",
    "authorization",
    "x-tenant",
    "x-api-token",
}


def test_exactly_the_fingerprinted_headers_and_the_gateway_own_are_sent(served):
    outbound = build(served)

    assert header_names(outbound) == EXPECTED_HEADERS
    values = {k.lower(): v for k, v in outbound.headers.items()}
    assert values["x-tenant"] == "team-a"
    assert values["x-api-token"] == HEADER_SECRET
    assert values["authorization"] == f"Bearer {ENDPOINT_KEY}"
    assert values["content-type"] == "application/json"
    assert values["accept-encoding"] == "gzip"


def test_rotated_credentials_are_sent_not_the_old_ones(served, monkeypatch):
    token = served.pin()
    reconfigure(
        served,
        monkeypatch,
        api_key="rotated-key-synthetic",
        extra_headers={"X-Tenant": "team-a", "X-Api-Token": "rotated-header-synthetic"},
    )

    outbound = build(served, verified=pins.verify_connection(token))

    values = {k.lower(): v for k, v in outbound.headers.items()}
    assert values["authorization"] == "Bearer rotated-key-synthetic"
    assert values["x-api-token"] == "rotated-header-synthetic"


def test_the_account_selectors_that_were_fingerprinted_are_sent(served, monkeypatch):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-synthetic")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-synthetic")

    outbound = build(served)

    values = {k.lower(): v for k, v in outbound.headers.items()}
    assert values["openai-organization"] == "org-synthetic"
    assert values["openai-project"] == "proj-synthetic"
    assert header_names(outbound) == EXPECTED_HEADERS | {
        "openai-organization",
        "openai-project",
    }


def test_the_other_organization_variable_is_used_when_it_is_the_only_one(
    served, monkeypatch
):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-from-id")

    values = {k.lower(): v for k, v in build(served).headers.items()}

    assert values["openai-organization"] == "org-from-id"


def test_no_selector_is_sent_when_none_is_set(served):
    assert "openai-organization" not in header_names(build(served))
    assert "openai-project" not in header_names(build(served))


def test_selectors_changed_after_verification_do_not_reach_the_request(
    served, monkeypatch
):
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-verified")
    verified = verified_for(served)

    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-later")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-later")
    values = {k.lower(): v for k, v in build(served, verified=verified).headers.items()}

    assert values["openai-organization"] == "org-verified"
    assert "openai-project" not in values


def test_a_snapshot_that_no_longer_matches_the_pin_sends_nothing(served):
    verified = verified_for(served)
    connection = verified.connection
    registry_headers = dict(connection.resolved.extra_headers or {})
    drifted = [
        dataclasses.replace(connection, address=connection.address + "/x"),
        dataclasses.replace(connection, selectors={"OPENAI_ORGANIZATION": "org"}),
        dataclasses.replace(
            connection,
            resolved=dataclasses.replace(
                connection.resolved,
                extra_headers={**registry_headers, "X-Added": "1"},
            ),
        ),
        dataclasses.replace(
            connection,
            resolved=dataclasses.replace(
                connection.resolved,
                extra_headers={"X-Api-Token": HEADER_SECRET},  # X-Tenant dropped
            ),
        ),
        dataclasses.replace(
            connection,
            resolved=dataclasses.replace(
                connection.resolved,
                extra_headers={"X-Tenant": "team-b", "X-Api-Token": HEADER_SECRET},
            ),
        ),
    ]
    for snapshot in drifted:
        refused(
            served,
            "pin_connection_changed",
            verified=dataclasses.replace(verified, connection=snapshot),
        )


@pytest.mark.parametrize(
    "headers",
    [
        {"Content-Length": "5"},
        {"Host": "elsewhere.invalid"},
        {"Transfer-Encoding": "chunked"},
        {"Content-Type": "text/plain"},
        {"Accept-Encoding": "br"},
        {"Connection": "upgrade"},
        {"OpenAI-Organization": "org-registry"},
        {"openai-project": "proj-registry"},
        {"Bad Name": "x"},
        {"X-Ok": "line\r\nInjected: 1"},
        {"X-Ok": "nul\x00"},
        {"": "x"},
    ],
)
def test_headers_the_transport_cannot_send_faithfully_are_refused(
    served, monkeypatch, headers
):
    reconfigure(
        served,
        monkeypatch,
        extra_headers=headers,
        credential_headers=[],
    )
    served.client.put(
        "/v1/gateway/admin/settings",
        json={"approve": [{"kind": "alias", "name": "mock"}]},
        headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
    )
    monkeypatch.setenv("OPENAI_ORGANIZATION", "org-env")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-env")

    err = refused(served, "unsupported_provider")

    assert "header" in err.message
    assert "line" not in err.message and "Injected" not in err.message


def test_two_headers_that_differ_only_in_case_are_refused(served, monkeypatch):
    reconfigure(
        served,
        monkeypatch,
        extra_headers={"X-Tenant": "a", "x-tenant": "b"},
        credential_headers=[],
    )
    served.client.put(
        "/v1/gateway/admin/settings",
        json={"approve": [{"kind": "alias", "name": "mock"}]},
        headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
    )

    refused(served, "unsupported_provider")


def test_a_registry_user_agent_replaces_the_default(served, monkeypatch):
    reconfigure(
        served,
        monkeypatch,
        extra_headers={"User-Agent": "custom-agent"},
        credential_headers=[],
    )
    served.client.put(
        "/v1/gateway/admin/settings",
        json={"approve": [{"kind": "alias", "name": "mock"}]},
        headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
    )

    agents = [v for k, v in build(served).headers.items() if k.lower() == "user-agent"]

    assert agents == ["custom-agent"]


# --------------------------------------------------------------- credentials


def approve(served, alias):
    served.client.put(
        "/v1/gateway/admin/settings",
        json={"approve": [{"kind": "alias", "name": alias}]},
        headers={"X-Admin-Secret": "admin-secret-synthetic-0123456789abcdef"},
    )


def authorization(outbound):
    return [v for k, v in outbound.headers.items() if k.lower() == "authorization"]


def test_a_registry_authorization_header_is_the_credential(served, monkeypatch):
    reconfigure(
        served,
        monkeypatch,
        extra_headers={"Authorization": "Token registry-token"},
        credential_headers=["Authorization"],
    )
    approve(served, "mock")

    assert authorization(build(served)) == ["Token registry-token"]


def test_the_environment_key_is_used_when_the_registry_has_none(served, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "env-key-synthetic")
    approve(served, "mock-plain")

    assert authorization(build(served, model="mock-plain")) == [
        "Bearer env-key-synthetic"
    ]


def test_no_key_means_no_authorization_header(served):
    approve(served, "mock-plain")

    assert authorization(build(served, model="mock-plain")) == []


def test_credentials_in_the_address_become_basic_authorization(served, monkeypatch):
    host = served.provider.url.replace("http://", "")
    reconfigure(
        served,
        monkeypatch,
        alias="mock-plain",
        api_base=f"http://user%40x:p%3Aw@{host}/v1",
    )
    approve(served, "mock-plain")

    outbound = build(served, model="mock-plain")

    import base64

    expected = "Basic " + base64.b64encode(b"user@x:p:w").decode()
    assert authorization(outbound) == [expected]
    assert "user" not in outbound.url and "p%3Aw" not in outbound.url
    assert "@" not in outbound.url


def test_a_key_beats_credentials_in_the_address(served, monkeypatch):
    host = served.provider.url.replace("http://", "")
    reconfigure(served, monkeypatch, api_base=f"http://user:pw@{host}/v1")
    approve(served, "mock")

    assert authorization(build(served)) == [f"Bearer {ENDPOINT_KEY}"]


@pytest.mark.parametrize("key", ["bad\nkey", "bad\x00key", "with\rreturn"])
def test_a_key_that_cannot_be_a_header_is_refused_without_echoing_it(
    served, monkeypatch, key
):
    reconfigure(served, monkeypatch, api_key=key)
    approve(served, "mock")

    err = refused(served, "unsupported_provider")

    assert "key" in err.message and "bad" not in err.message


# ------------------------------------------------------------------ settings


def test_pinned_temperature_top_p_and_seed_are_applied(served):
    body = sent(
        build(
            served,
            settings={"temperature": 0.25, "top_p": 0.5, "seed": 7},
        )
    )

    assert (body["temperature"], body["top_p"], body["seed"]) == (0.25, 0.5, 7)


def test_reasoning_default_is_applied_by_sending_nothing(served):
    body = sent(build(served, settings={"reasoning": "default"}))

    assert not any("reason" in key for key in body)


def test_no_setting_is_sent_unless_pinned(served):
    body = sent(build(served))

    for name in ("temperature", "top_p", "seed", "reasoning", "context_window"):
        assert name not in body


@pytest.mark.parametrize(
    "settings",
    [
        {"context_window": 4096},
        {"reasoning": "off"},
        {"reasoning": "high"},
        {"temperature": 0.5, "top_k": 3},
        {"logit_bias": {}},
    ],
)
def test_a_pinned_setting_the_route_cannot_apply_is_refused_not_dropped(
    served, settings
):
    verified = verified_for(served)
    forged = dataclasses.replace(verified.claims, settings=settings)

    err = refused(
        served,
        "unsupported_setting",
        verified=dataclasses.replace(verified, claims=forged),
    )

    assert err.field and err.field.startswith("settings.")


# ----------------------------------------------------------------- the body


def test_the_body_carries_only_what_was_asked(served):
    body = sent(build(served))

    assert body == {
        "model": "mock-model",
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 8192,
        "stream": False,
    }


def test_a_lower_max_tokens_is_what_the_provider_is_told(served):
    assert sent(build(served, {"max_tokens": 64}))["max_tokens"] == 64


def test_tools_choice_and_json_mode_pass_through(served):
    tool = {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "d",
            "parameters": {"type": "object", "properties": {"p": {"type": "string"}}},
            "strict": True,
        },
    }
    body = sent(
        build(
            served,
            {
                "tools": [tool],
                "tool_choice": "required",
                "response_format": {"type": "json_object"},
            },
        )
    )

    assert body["tools"] == [tool]
    assert body["tool_choice"] == "required"
    assert body["response_format"] == {"type": "json_object"}


def test_continuation_goes_back_as_reasoning_content_and_foundry_never_does(served):
    messages = [
        {"role": "user", "content": "go"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "c1",
                    "type": "function",
                    "function": {"name": "f", "arguments": "{}"},
                }
            ],
            "foundry": {"continuation": {"reasoning_content": "synthetic-thought"}},
        },
        {"role": "tool", "tool_call_id": "c1", "content": "done"},
    ]

    wire = sent(build(served, {"messages": messages}))["messages"]

    assert wire[1]["reasoning_content"] == "synthetic-thought"
    assert "foundry" not in wire[1] and "continuation" not in wire[1]
    assert wire[1]["tool_calls"][0]["function"]["arguments"] == "{}"
    assert wire[2] == {"role": "tool", "tool_call_id": "c1", "content": "done"}


def test_the_body_is_plain_ascii_json_that_round_trips(served):
    text = "café ☃ \U0001f600"

    outbound = build(served, {"messages": [{"role": "user", "content": text}]})

    outbound.body.decode("ascii")
    assert json.loads(outbound.body)["messages"][0]["content"] == text


def test_building_a_request_reads_the_registry_not_at_all(served, monkeypatch):
    verified = verified_for(served)
    calls = []
    monkeypatch.setattr(
        model_registry.ModelRegistry,
        "resolve",
        lambda *a, **k: calls.append(a) or pytest.fail("resolved again"),
    )
    monkeypatch.setattr(model_registry, "get_registry", lambda: pytest.fail("read"))

    build(served, verified=verified)

    assert calls == []


def test_the_response_limit_grows_with_the_output_bound():
    small = openai_route.response_limit(1)
    default = openai_route.response_limit(8192)
    largest = openai_route.response_limit(1_000_000)

    assert small < default < largest
    assert small >= 256 * 1024  # room for usage, reasoning and framing
    assert largest <= 40 * 1024 * 1024
