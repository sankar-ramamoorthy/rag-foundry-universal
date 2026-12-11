"""Continuation values per route (spec 022, slice 3, task S3-1; criterion 10).

A provider's own reasoning state goes back unchanged on the assistant message it
came from. The key and the shape differ by route: text for NVIDIA NIM and Groq,
opaque lists of objects for OpenRouter and Anthropic. The gateway never reads
them; it checks only the key, the shape, the size and that the text is valid.
"""

import json
from typing import Any, Dict

import pytest

from src.gateway import completion_request
from src.gateway.errors import GatewayError
from src.gateway.pins import PinClaims

ROUTES = {
    "openai": ("reasoning_content", "text"),
    "nvidia_nim": ("reasoning_content", "text"),
    "groq": ("reasoning", "text"),
    "openrouter": ("reasoning_details", "objects"),
    "anthropic": ("thinking_blocks", "objects"),
}

BLOCKS = [
    {"type": "thinking", "thinking": "step one", "signature": "sig-1"},
    {"type": "redacted_thinking", "data": "opaque-2"},
]


def claims(provider: str) -> PinClaims:
    return PinClaims(
        pin_id="pin-1",
        issued_at=0,
        expires_at=10**10,
        identity_kind="alias",
        name="x",
        route=f"{provider}/model",
        provider=provider,
        kind="hosted",
        fingerprint="f" * 64,
        approval_id="a1",
        settings={},
        max_output_tokens=8192,
        timeout_seconds=300,
        max_request_bytes=1048576,
        run_seconds=300,
    )


def body(data: Any) -> Dict[str, Any]:
    return {
        "messages": [
            {"role": "user", "content": "hi"},
            {
                "role": "assistant",
                "content": "x",
                "foundry": {"continuation": data},
            },
        ]
    }


def parse(provider: str, data: Any):
    return completion_request.parse(body(data), claims(provider))


def refused(provider: str, data: Any, field: str) -> GatewayError:
    with pytest.raises(GatewayError) as caught:
        parse(provider, data)
    assert caught.value.code == "invalid_request", caught.value.message
    assert caught.value.field == field
    assert caught.value.provider_attempt == "not_sent"
    return caught.value


def at(key: str) -> str:
    return f"messages[1].foundry.continuation.{key}"


def shaped(provider: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """An object the route will carry: Anthropic's continuation may hold only
    thinking blocks, so its probe objects are thinking blocks with extra fields."""
    if provider == "anthropic":
        return {"type": "thinking", "thinking": "t", **payload}
    return payload


def sample(shape: str) -> Any:
    return "synthetic thought" if shape == "text" else BLOCKS


@pytest.mark.parametrize("provider", ROUTES)
def test_each_route_accepts_its_own_key_in_its_own_shape_unchanged(provider):
    key, shape = ROUTES[provider]
    data = {key: sample(shape)}

    request = parse(provider, data)

    assert request.messages[1]["continuation"] == data


@pytest.mark.parametrize("provider", ROUTES)
def test_a_key_that_belongs_to_another_route_is_refused(provider):
    own = ROUTES[provider][0]
    for other, (key, shape) in ROUTES.items():
        if key == own:
            continue
        refused(provider, {key: sample(shape)}, at(key))


@pytest.mark.parametrize("provider", ["nvidia_nim", "groq", "openai"])
def test_a_text_continuation_must_be_text(provider):
    key = ROUTES[provider][0]

    for wrong in (5, ["a"], [{"a": 1}], {"a": 1}, None):
        refused(provider, {key: wrong}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_an_object_list_continuation_must_be_a_list_of_objects(provider):
    key = ROUTES[provider][0]

    for wrong in ("text", 5, {"a": 1}, [1], ["a"], [[{"a": 1}]], [{"a": 1}, None]):
        refused(provider, {key: wrong}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_an_empty_list_is_refused_rather_than_sent_as_nothing(provider):
    key = ROUTES[provider][0]

    refused(provider, {key: []}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_a_list_over_the_item_bound_is_refused(provider):
    key = ROUTES[provider][0]
    limit = completion_request.MAX_CONTINUATION_ITEMS

    parse(provider, {key: [shaped(provider, {"i": i}) for i in range(limit)]})
    refused(
        provider,
        {key: [shaped(provider, {"i": i}) for i in range(limit + 1)]},
        at(key),
    )


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_nesting_over_the_depth_bound_is_refused(provider):
    key = ROUTES[provider][0]
    limit = completion_request.MAX_CONTINUATION_DEPTH

    def nested(levels: int) -> Dict[str, Any]:
        value: Any = "leaf"
        for _ in range(levels):
            value = {"n": value}
        return value

    parse(provider, {key: [shaped(provider, nested(limit - 1))]})
    refused(provider, {key: [shaped(provider, nested(limit))]}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_a_value_over_the_size_bound_is_refused(provider):
    key = ROUTES[provider][0]
    limit = completion_request.MAX_CONTINUATION_BYTES
    padding = "a" * (limit // 2)

    def block(text: str) -> Dict[str, Any]:
        return shaped(provider, {"t": text})

    parse(provider, {key: [block(padding)]})
    refused(provider, {key: [block(padding), block(padding), block("a")]}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_malformed_unicode_inside_a_value_is_refused(provider):
    key = ROUTES[provider][0]

    for lone in ("\ud800", "ok\udc00", "\udfffend"):
        refused(provider, {key: [{"thinking": lone}]}, at(key))
        refused(provider, {key: [{"a": [{"b": lone}]}]}, at(key))
        refused(provider, {key: [{lone: "x"}]}, at(key))


@pytest.mark.parametrize("provider", ["nvidia_nim", "groq", "openai"])
def test_malformed_unicode_in_a_text_continuation_is_refused(provider):
    key = ROUTES[provider][0]

    refused(provider, {key: "before \ud800 after"}, at(key))


@pytest.mark.parametrize("provider", ["openrouter", "anthropic"])
def test_non_json_numbers_are_not_carried(provider):
    key = ROUTES[provider][0]

    for bad in (float("nan"), float("inf")):
        refused(provider, {key: [{"x": bad}]}, at(key))


@pytest.mark.parametrize("provider", ROUTES)
def test_a_continuation_on_a_non_assistant_message_is_still_refused(provider):
    key, shape = ROUTES[provider]
    raw = {
        "messages": [
            {
                "role": "user",
                "content": "hi",
                "foundry": {"continuation": {key: sample(shape)}},
            }
        ]
    }

    with pytest.raises(GatewayError) as caught:
        completion_request.parse(raw, claims(provider))

    assert caught.value.field == "messages[0].foundry"


def test_the_value_is_returned_exactly_as_json_would_carry_it():
    request = parse("anthropic", {"thinking_blocks": BLOCKS})

    carried = request.messages[1]["continuation"]["thinking_blocks"]
    assert json.dumps(carried, sort_keys=False) == json.dumps(BLOCKS, sort_keys=False)
    assert carried is not BLOCKS  # a copy: the caller's object is never aliased
