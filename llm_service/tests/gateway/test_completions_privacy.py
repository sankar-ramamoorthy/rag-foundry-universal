"""Privacy, Ask and the network around a gateway call (spec 022 FR-021, FR-022,
FR-024, FR-040, FR-043; slice 2 criteria 13, 18, 19).

Synthetic credentials and content markers go in; the logs and the error replies
are searched for every one of them. Ask must send the same provider request before
and after, and a call must reach the mock once and touch nothing else.
"""

import base64
import logging
import os
import socket
import sys

import pytest

import src.core.llm_client as llm_client
from tests.gateway.conftest import (
    ADMIN,
    ADMIN_SECRET,
    CALLER_TOKEN,
    ENDPOINT_KEY,
    HEADER_SECRET,
    provider_config,
    use_registry,
)
from tests.gateway.mock_provider import completion

URL = "/v1/chat/completions"
SETTINGS = "/v1/gateway/admin/settings"

MESSAGE = "MSG-MARKER-0001"
ARGUMENTS = "ARGS-MARKER-0002"
RESULT = "RESULT-MARKER-0003"
CONTINUATION = "CONT-MARKER-0004"
REPLY = "REPLY-MARKER-0005"
PROVIDER_BODY = "PROVBODY-MARKER-0006"
PROVIDER_HEADER = "PROVHDR-MARKER-0007"
USERINFO = ("uname-marker-0008", "pw-marker-0009")

CONTENT_MARKERS = [
    MESSAGE,
    ARGUMENTS,
    RESULT,
    CONTINUATION,
    REPLY,
    PROVIDER_BODY,
    PROVIDER_HEADER,
]
CREDENTIALS = [
    ENDPOINT_KEY,
    HEADER_SECRET,
    CALLER_TOKEN,
    ADMIN_SECRET,
    USERINFO[0],
    USERINFO[1],
    base64.b64encode(f"{USERINFO[0]}:{USERINFO[1]}".encode()).decode(),
]

TOOL = {
    "type": "function",
    "function": {"name": "read_file", "parameters": {"type": "object"}},
}


@pytest.fixture()
def userinfo_alias(served, monkeypatch):
    config = provider_config(served.provider.url)
    host = served.provider.url.replace("http://", "")
    config["models"]["with-userinfo"] = {
        "model": "openai/mock-model",
        "api_base": f"http://{USERINFO[0]}:{USERINFO[1]}@{host}/v1",
    }
    use_registry(monkeypatch, config)
    served.client.put(
        SETTINGS,
        json={"approve": [{"kind": "alias", "name": "with-userinfo"}]},
        headers=ADMIN,
    )


def scenarios(served):
    """Every way a call can end, each carrying the markers it can."""
    rich = {
        "tools": [TOOL],
        "messages": [
            {"role": "user", "content": MESSAGE},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": ARGUMENTS},
                    }
                ],
                "foundry": {"continuation": {"reasoning_content": CONTINUATION}},
            },
            {"role": "tool", "tool_call_id": "c1", "content": RESULT},
        ],
    }
    provider = served.provider
    out = []
    steps = [
        {"json": completion(REPLY, message_extra={"reasoning_content": CONTINUATION})},
        {
            "status": 500,
            "json": {"error": {"message": PROVIDER_BODY}},
            "headers": {"X-Prov": PROVIDER_HEADER},
        },
        {
            "status": 400,
            "json": {
                "error": {"code": "context_length_exceeded", "message": PROVIDER_BODY}
            },
        },
        {"status": 429, "body": PROVIDER_BODY.encode()},
        {"redirect": "/" + PROVIDER_BODY},
        {
            "json": {
                "choices": PROVIDER_BODY,
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        },
        {"body": PROVIDER_BODY.encode() + b"\xff"},
        {"close": True},
        {"hang": True},
    ]
    for step in steps:
        provider.reply_with(step)
        timeout = {"timeout_seconds": 0.4} if step.get("hang") else {}
        out.append(served.call({**rich, **timeout}))
    out.append(served.call({**rich, "temperature": 0.1}))  # refused before sending
    out.append(
        served.call(
            {
                **rich,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {"url": "https://x.invalid/" + MESSAGE},
                            }
                        ],
                    }
                ],
            }
        )
    )
    out.append(served.call({**rich, ENDPOINT_KEY: 1}))  # a credential as a field name
    out.append(served.call({**rich, "messages": []}, token="bad-" + CALLER_TOKEN))
    return out


def test_no_credential_or_content_reaches_a_log_or_an_error_reply(
    served, userinfo_alias, caplog
):
    for name in ("httpx", "httpcore"):  # as the service configures them (#505)
        logging.getLogger(name).setLevel(logging.WARNING)
    with caplog.at_level(logging.DEBUG):
        replies = scenarios(served)
        served.provider.reply_with({"json": completion(REPLY)})
        replies.append(
            served.call(
                {"messages": [{"role": "user", "content": MESSAGE}]},
                model="with-userinfo",
            )
        )
    pins = [r.request.headers.get("x-foundry-pin", "") for r in replies]
    assert any(pins)

    logs = "\n".join(r.getMessage() for r in caplog.records)
    for record in caplog.records:
        logs += "\n" + str(record.exc_text or "") + str(record.args)
    for secret in CREDENTIALS + CONTENT_MARKERS + [p for p in pins if p]:
        assert secret not in logs, f"{secret[:12]}... reached a log"

    seen_codes = set()
    for reply in replies:
        for secret in CREDENTIALS + [p for p in pins if p]:
            assert secret not in reply.text, f"{secret[:12]}... reached a reply"
        if reply.status_code != 200:
            seen_codes.add(reply.json()["error"]["code"])
            for marker in CONTENT_MARKERS:
                if marker in (MESSAGE, ARGUMENTS, RESULT, CONTINUATION):
                    # the caller's own words may come back only as a field name
                    assert marker not in reply.json()["error"]["message"]
                else:
                    assert marker not in reply.text, f"{marker} echoed in an error"
    assert {"provider_error", "context_exceeded", "provider_timeout"} <= seen_codes
    assert "provider_unreachable" in seen_codes


def test_error_replies_never_carry_the_providers_words(served):
    served.provider.reply_with(
        {
            "status": 500,
            "json": {"error": {"message": PROVIDER_BODY, "type": "x"}},
            "headers": {"X-Prov": PROVIDER_HEADER},
        }
    )

    reply = served.call()

    assert reply.status_code == 502
    assert PROVIDER_BODY not in reply.text and PROVIDER_HEADER not in reply.text
    assert set(reply.json()) == {"error", "foundry"}


def test_a_credential_used_as_a_field_name_is_not_echoed(served):
    reply = served.call({ENDPOINT_KEY: 1})

    assert reply.status_code == 422
    assert ENDPOINT_KEY not in reply.text


def test_the_log_line_carries_the_pin_identifier_the_model_status_and_sizes(
    served, caplog
):
    token = served.pin()
    with caplog.at_level(logging.INFO):
        served.call(token=token)

    lines = [r.getMessage() for r in caplog.records if r.name.endswith("completions")]
    (line,) = lines
    assert "model=openai/mock-model" in line
    assert "pin_id=" in line and "provider_status=200" in line
    assert "request_bytes=" in line and "response_bytes=" in line
    assert token not in line


# ------------------------------------------------------------------- the network


def test_a_call_reaches_the_mock_once_and_nothing_else(served, network):
    served.call()

    assert len(served.provider.requests) == 1
    assert set(network.reached) == {("127.0.0.1", served.provider.port)}
    assert network.attempts == []


def test_a_call_never_uses_the_model_library(served, monkeypatch):
    import litellm

    def forbidden(*args, **kwargs):
        raise AssertionError("the model library was used")

    for name in (
        "completion",
        "acompletion",
        "token_counter",
        "get_model_info",
        "get_max_tokens",
        "cost_per_token",
    ):
        if hasattr(litellm, name):
            monkeypatch.setattr(litellm, name, forbidden)
    before = {m for m in sys.modules if m.split(".")[0] in TOKENIZER_MODULES}

    assert served.call().status_code == 200

    after = {m for m in sys.modules if m.split(".")[0] in TOKENIZER_MODULES}
    assert after == before  # no tokenizer was loaded for the call


TOKENIZER_MODULES = {"tiktoken", "tokenizers", "transformers", "huggingface_hub"}


def test_a_message_with_a_url_causes_no_fetch(served):
    served.call(
        {"messages": [{"role": "user", "content": "see https://example.invalid/a.png"}]}
    )

    assert len(served.provider.requests) == 1
    assert served.provider.requests[0]["method"] == "POST"


def test_a_non_text_part_is_refused_before_anything_is_sent(served):
    reply = served.call(
        {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": "https://example.invalid/a.png"},
                        }
                    ],
                }
            ]
        }
    )

    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "unsupported_content"
    assert served.provider.requests == []


# ------------------------------------------------------------------------- Ask


class _Usage:
    prompt_tokens = 1
    completion_tokens = 1
    total_tokens = 2


class _Message:
    content = " answer "


class _Choice:
    message = _Message()


class _Response:
    choices = [_Choice()]
    usage = _Usage()


@pytest.fixture()
def ask_calls(monkeypatch):
    calls = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        return _Response()

    monkeypatch.setattr(llm_client.litellm, "acompletion", fake_acompletion)
    return calls


async def test_generate_sends_the_same_provider_request_after_a_gateway_call(
    served, ask_calls
):
    before = await llm_client.generate_completion(context="c", query="q", model="local")
    served.provider.reply_with({"status": 500, "json": {}}, {"json": completion()})
    served.call()
    served.call({"tools": [TOOL]})
    after = await llm_client.generate_completion(context="c", query="q", model="local")

    assert len(ask_calls) == 2
    assert ask_calls[0] == ask_calls[1]
    assert before["response"] == after["response"]


def _plain_settings(module):
    return {
        name: value
        for name, value in vars(module).items()
        if not name.startswith("_")
        and isinstance(value, (bool, int, float, str, type(None)))
    }


def test_a_call_changes_no_process_wide_setting(served):
    import litellm

    environment = dict(os.environ)
    timeout = socket.getdefaulttimeout()
    levels = {
        n: logging.getLogger(n).level for n in ("httpx", "httpcore", "LiteLLM", "src")
    }
    library = _plain_settings(litellm)

    served.provider.reply_with({"json": completion()}, {"status": 500, "json": {}})
    served.call()
    served.call()

    assert dict(os.environ) == environment
    assert socket.getdefaulttimeout() == timeout
    assert {n: logging.getLogger(n).level for n in levels} == levels
    assert _plain_settings(litellm) == library
