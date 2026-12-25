"""Spec 022 feasibility (#516): can each route's own reply be read, once?

Not gateway code. Offline: a stub provider on the loopback address and
synthetic credentials. offline_guard refuses every other connection. Run in its
own process:

    FOUNDRY_FEASIBILITY=1 uv run --locked pytest tests/feasibility

The assertions describe the pinned library. If an upgrade changes one, the
gateway design has to be looked at again.
"""

import asyncio
import gzip
import json
import os
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import litellm
import offline_guard
import openai
import pytest
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler

KEY = "synthetic-feasibility-key-0000"

# route -> (model string, path under the stub, reply family, client family)
ROUTES = {
    "openai": ("openai/test-model", "/v1", "openai", "sdk"),
    "nvidia_nim": ("nvidia_nim/vendor/test-model", "/v1", "openai", "sdk"),
    "groq": ("groq/test-model", "/openai/v1", "openai", "handler"),
    "openrouter": ("openrouter/vendor/test-model", "/api/v1", "openai", "handler"),
    "anthropic": ("anthropic/claude-sonnet-4-5", "", "anthropic", "handler"),
    "ollama_chat": ("ollama_chat/test-model", "", "ollama", "handler"),
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "synthetic",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
            },
        },
    }
]


# ------------------------------------------------------------------ replies


def reply(family, *, usage=True, finish=True, tag="x", extra=None):
    """A tool call cut off by the output limit, in the provider's own shape."""
    extra = extra or {}
    if family == "openai":
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call_{tag}",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": '{"path":  "a'},
                }
            ],
            **extra,
        }
        choice = {"index": 0, "message": message}
        body = {
            "id": f"id-{tag}",
            "object": "chat.completion",
            "created": 0,
            "model": "test-model",
            "choices": [choice],
        }
        if finish:
            choice["finish_reason"] = "length"
        if usage:
            body["usage"] = {
                "prompt_tokens": 11,
                "completion_tokens": 7,
                "total_tokens": 18,
            }
        return body
    if family == "anthropic":
        body = {
            "id": f"msg_{tag}",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-4-5",
            "content": extra.get("blocks", [])
            + [
                {
                    "type": "tool_use",
                    "id": f"toolu_{tag}",
                    "name": "read_file",
                    "input": {},
                }
            ],
        }
        if finish:
            body["stop_reason"] = "max_tokens"
        if usage:
            body["usage"] = {"input_tokens": 11, "output_tokens": 7}
        return body
    body = {
        "model": "test-model",
        "created_at": "2026-01-01T00:00:00Z",
        "message": {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"path": "a"}}}
            ],
            **extra,
        },
        "done": True,
    }
    if finish:
        body["done_reason"] = "length"
    if usage:
        body["prompt_eval_count"] = 11
        body["eval_count"] = 7
    return body


def provider_facts(family, raw):
    """(finish reason, input tokens, output tokens) as the provider sent them."""
    body = json.loads(raw)
    if family == "openai":
        usage = body.get("usage") or {}
        return (
            body["choices"][0].get("finish_reason"),
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )
    if family == "anthropic":
        usage = body.get("usage") or {}
        return (
            body.get("stop_reason"),
            usage.get("input_tokens"),
            usage.get("output_tokens"),
        )
    return (
        body.get("done_reason"),
        body.get("prompt_eval_count"),
        body.get("eval_count"),
    )


# --------------------------------------------------------------------- stub


# the library's own Ollama model-detail lookup, when no address overrides it
OLLAMA_DEFAULT_PORT = 11434


class Stub(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), StubHandler)
        offline_guard.MOCK_PORTS.add(self.server_address[1])
        self.script = {}
        self.requests = []
        self.client_gone = threading.Event()

    def server_close(self):
        # The system can give this port to a listener that is not a mock.
        offline_guard.MOCK_PORTS.discard(self.server_address[1])
        super().server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def seen(self, case):
        return [r for r in self.requests if f"case:{case}" in r["body"]]


class StubHandler(BaseHTTPRequestHandler):
    server: "Stub"  # pyright: ignore[reportIncompatibleVariableOverride]

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self.server.requests.append({"path": self.path, "body": "", "method": "GET"})
        self._send(404, b"{}")

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        body = self.rfile.read(length).decode()
        self.server.requests.append(
            {"path": self.path, "body": body, "method": "POST"}
        )
        step = next(
            (v for k, v in self.server.script.items() if f"case:{k}" in body), None
        )
        if step is None:
            return self._send(404, b"{}")
        if step.get("close"):
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if step.get("watch_for_hangup"):
            readable, _, _ = select.select([self.connection], [], [], 5)
            if readable and not self.connection.recv(1, socket.MSG_PEEK):
                self.server.client_gone.set()
            self.close_connection = True
            return
        time.sleep(step.get("delay", 0))
        payload = json.dumps(step.get("json", {"error": "synthetic"})).encode()
        headers = dict(step.get("headers", {}))
        if step.get("gzip"):
            payload = gzip.compress(payload)
            headers["content-encoding"] = "gzip"
        step["sent"] = payload
        self._send(step.get("status", 200), payload, headers)

    def _send(self, status, payload, headers=None):
        try:
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(payload)
        except OSError:
            pass


def test_a_closed_mock_port_is_refused_again():
    server = Stub()
    port = server.server_address[1]
    server.server_close()
    assert port not in offline_guard.MOCK_PORTS


@pytest.fixture
def stub():
    server = Stub()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Yields the connections refused during this test; unexpected ones fail it."""
    for name in list(os.environ):
        if name.endswith(("_API_KEY", "_API_BASE", "_BASE_URL", "_TOKEN")):
            monkeypatch.delenv(name)
    monkeypatch.setattr(litellm, "disable_hf_tokenizer_download", True)
    offline_guard.REFUSED.clear()
    refused = offline_guard.REFUSED
    yield refused
    unexpected = {entry for entry in refused if entry[1] != OLLAMA_DEFAULT_PORT}
    assert not unexpected, f"tried to reach {unexpected}"


# -------------------------------------------------------- one-call transport


class SecondAttempt(Exception):
    pass


class OneCall(httpx.AsyncBaseTransport):
    """Sends at most one request and keeps what came back."""

    def __init__(self):
        self.inner = httpx.AsyncHTTPTransport(retries=0)
        self.sends = 0
        self.blocked = 0
        self.status = None
        self.body = b""
        self.failure = None

    async def handle_async_request(self, request):
        if self.sends:
            self.blocked += 1
            raise SecondAttempt("a second provider request was attempted")
        self.sends = 1
        try:
            response = await self.inner.handle_async_request(request)
            self.status = response.status_code
            stream = response.stream
            assert isinstance(stream, httpx.AsyncByteStream)
            wire = b"".join([chunk async for chunk in stream])
            await response.aclose()
        except BaseException as exc:
            self.failure = exc
            raise

        def rebuilt():
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                stream=httpx.ByteStream(wire),
                extensions=response.extensions,
            )

        self.body = rebuilt().read()  # decoded copy
        return rebuilt()

    @property
    def attempt(self):
        if self.status is not None:
            return "response_received"
        never_left = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
        if not self.sends or isinstance(self.failure, never_left):
            return "not_sent"
        return "possibly_sent"


async def call(
    route, base_url, case, *, transport=None, timeout: float = 20, **extra
) -> Any:
    # generous: a first call can stall for seconds while the library loads
    model, path, _, client_family = ROUTES[route]
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": f"case:{case}"}],
        "tools": TOOLS,
        "api_base": base_url + path,
        "api_key": KEY,
        "num_retries": 0,
        "max_retries": 0,
        "timeout": timeout,
        **extra,
    }
    closer = None
    if transport is not None and client_family == "sdk":
        client = openai.AsyncOpenAI(
            api_key=KEY,
            base_url=base_url + path,
            max_retries=0,
            http_client=httpx.AsyncClient(transport=transport, follow_redirects=False),
        )
        kwargs["client"], closer = client, client.close
    elif transport is not None:
        handler = AsyncHTTPHandler(
            timeout=timeout, transport=transport, follow_redirects=False
        )
        kwargs["client"], closer = handler, handler.close
    try:
        return await litellm.acompletion(**kwargs)
    finally:
        if closer:
            await closer()


async def failing_call(route, base_url, case, **kwargs):
    with pytest.raises(Exception) as caught:
        await call(route, base_url, case, **kwargs)
    return caught.value


# ------------------------------------------------------------------- tests


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("compressed", [False, True])
async def test_truncated_tool_call_is_read_as_sent(stub, route, compressed):
    family = ROUTES[route][2]
    step = {"json": reply(family), "gzip": compressed}
    stub.script["full"] = step
    wire = OneCall()
    response = await call(route, stub.url, "full", transport=wire)
    print(f"TRUNCATED {route}: library says {response.choices[0].finish_reason!r}")

    sent = gzip.decompress(step["sent"]) if compressed else step["sent"]
    assert wire.body == sent
    finish = "max_tokens" if family == "anthropic" else "length"
    assert provider_facts(family, wire.body) == (finish, 11, 7)
    assert wire.attempt == "response_received"
    assert len(stub.seen("full")) == 1


# what the pinned library reports when the provider sent neither field
INVENTED = {
    "openai": ("tool_calls", 0, 0),
    "nvidia_nim": ("tool_calls", 0, 0),
    "openrouter": ("tool_calls", 0, 0),
    "groq": ("stop", None, None),
    "ollama_chat": ("tool_calls", "estimate", 0),
    "anthropic": "raises",
}


@pytest.mark.parametrize("route", ROUTES)
async def test_missing_usage_and_finish_reason_stay_missing(stub, route):
    family = ROUTES[route][2]
    stub.script["bare"] = {"json": reply(family, usage=False, finish=False)}
    wire = OneCall()
    try:
        response = await call(route, stub.url, "bare", transport=wire)
    except Exception:
        library = "raises"
    else:
        usage = getattr(response, "usage", None)
        tokens_in = getattr(usage, "prompt_tokens", None)
        if route == "ollama_chat" and tokens_in:
            tokens_in = "estimate"  # counted by the library's own tokenizer
        library = (
            response.choices[0].finish_reason,
            tokens_in,
            getattr(usage, "completion_tokens", None),
        )
    assert library == INVENTED[route]
    assert provider_facts(family, wire.body) == (None, None, None)
    assert len(stub.seen("bare")) == 1


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("status", [429, 500, 503])
async def test_error_status_makes_one_request(stub, route, status):
    stub.script["err"] = {"status": status, "headers": {"retry-after": "0"}}
    wire = OneCall()
    await failing_call(route, stub.url, "err", transport=wire)
    assert len(stub.seen("err")) == 1
    assert (wire.attempt, wire.status) == ("response_received", status)
    # nvidia_nim retries although both retry settings are 0
    assert wire.blocked == (2 if route == "nvidia_nim" else 0)


@pytest.mark.parametrize("route", ROUTES)
async def test_redirect_is_not_followed(stub, route):
    stub.script["moved"] = {
        "status": 307,
        "headers": {"location": stub.url + "/elsewhere"},
    }
    wire = OneCall()
    try:
        await call(route, stub.url, "moved", transport=wire)
    except Exception:
        pass
    assert len(stub.seen("moved")) == 1
    assert wire.status == 307


@pytest.mark.parametrize("route", ROUTES)
async def test_hangup_after_receipt_is_possibly_sent(stub, route):
    stub.script["drop"] = {"close": True}
    wire = OneCall()
    await failing_call(route, stub.url, "drop", transport=wire)
    assert len(stub.seen("drop")) == 1
    assert wire.attempt == "possibly_sent"


@pytest.mark.parametrize("route", ROUTES)
async def test_read_timeout_is_possibly_sent(stub, route):
    stub.script["slow"] = {"delay": 2, "json": reply(ROUTES[route][2])}
    wire = OneCall()
    await failing_call(route, stub.url, "slow", transport=wire, timeout=0.5)
    assert len(stub.seen("slow")) == 1
    assert wire.attempt == "possibly_sent"


@pytest.mark.parametrize("route", ROUTES)
async def test_refused_connection_is_not_sent(route):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    offline_guard.MOCK_PORTS.add(port)
    wire = OneCall()
    await failing_call(route, f"http://127.0.0.1:{port}", "none", transport=wire)
    offline_guard.MOCK_PORTS.discard(port)
    assert wire.attempt == "not_sent"
    # the library tries again by itself; only the transport stops it
    assert wire.blocked == {"openai": 0, "nvidia_nim": 2}.get(route, 1)


@pytest.mark.parametrize("route", ROUTES)
async def test_cancelled_before_transmission_sends_nothing(stub, route):
    stub.script["early"] = {"json": reply(ROUTES[route][2])}
    wire = OneCall()
    task = asyncio.ensure_future(call(route, stub.url, "early", transport=wire))
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (wire.attempt, stub.seen("early")) == ("not_sent", [])


@pytest.mark.parametrize("route", ROUTES)
async def test_cancel_in_flight_closes_the_provider_connection(stub, route):
    stub.script["gone"] = {"watch_for_hangup": True}
    wire = OneCall()
    task = asyncio.ensure_future(
        call(route, stub.url, "gone", transport=wire, timeout=30)
    )
    for _ in range(300):
        if stub.seen("gone"):
            break
        await asyncio.sleep(0.01)
    assert stub.seen("gone")
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await asyncio.to_thread(stub.client_gone.wait, 5)
    assert wire.attempt == "possibly_sent"


@pytest.mark.parametrize("route", ROUTES)
async def test_overlapping_calls_keep_their_own_reply(stub, route):
    family = ROUTES[route][2]
    stub.script["first"] = {"delay": 0.6, "json": reply(family, tag="first")}
    stub.script["second"] = {"json": reply(family, tag="second")}
    if family == "ollama":  # Ollama replies carry no id of their own
        stub.script["first"]["json"]["eval_count"] = 101
        stub.script["second"]["json"]["eval_count"] = 202
    one, two = OneCall(), OneCall()
    await asyncio.gather(
        call(route, stub.url, "first", transport=one),
        call(route, stub.url, "second", transport=two),
    )
    assert one.body == stub.script["first"]["sent"]
    assert two.body == stub.script["second"]["sent"]
    assert one.body != two.body


def process_state():
    names = (
        "add_function_to_prompt",
        "drop_params",
        "modify_params",
        "num_retries",
        "api_base",
        "api_key",
        "aclient_session",
        "client_session",
    )
    lists = (
        "callbacks",
        "success_callback",
        "failure_callback",
        "input_callback",
    )
    state = {n: getattr(litellm, n, None) for n in names}
    state.update({n: len(getattr(litellm, n, []) or []) for n in lists})
    state["environment"] = sorted(os.environ)
    state["model_cost"] = len(litellm.model_cost)
    return state


@pytest.mark.parametrize("route", ROUTES)
async def test_a_tool_call_leaves_process_settings_alone(stub, route):
    stub.script["state"] = {"json": reply(ROUTES[route][2])}
    before = process_state()
    await call(route, stub.url, "state", transport=OneCall())
    assert process_state() == before


@pytest.mark.parametrize("route", ROUTES)
async def test_explicit_address_beats_environment_overrides(stub, route, monkeypatch):
    decoy = Stub()
    threading.Thread(target=decoy.serve_forever, daemon=True).start()
    try:
        for name in (
            "OPENAI_API_BASE",
            "OPENAI_BASE_URL",
            "ANTHROPIC_API_BASE",
            "ANTHROPIC_BASE_URL",
            "GROQ_API_BASE",
            "OPENROUTER_API_BASE",
            "NVIDIA_NIM_API_BASE",
            "OLLAMA_API_BASE",
        ):
            monkeypatch.setenv(name, decoy.url)
        stub.script["addr"] = {"json": reply(ROUTES[route][2])}
        await call(route, stub.url, "addr", transport=OneCall())
        assert len(stub.seen("addr")) == 1
        assert decoy.seen("addr") == []  # the conversation never goes there
        side = {r["path"] for r in decoy.requests}
        # but ollama_chat reads model details from the environment's address
        assert side == ({"/api/show"} if route == "ollama_chat" else set())
    finally:
        decoy.shutdown()
        decoy.server_close()


async def test_ollama_tool_call_looks_up_the_default_local_server(stub, offline):
    """With no environment override the lookup goes to localhost:11434, not to
    the address the call was given."""
    stub.script["side"] = {"json": reply("ollama")}
    await call("ollama_chat", stub.url, "side", transport=OneCall())
    assert {port for _, port in offline} == {OLLAMA_DEFAULT_PORT}


async def test_ollama_lookup_sends_the_environment_key(stub, monkeypatch):
    """The side lookup carries OLLAMA_API_KEY to an address the call never named."""
    headers = []

    class Recording(StubHandler):
        def do_POST(self):
            headers.append((self.path, self.headers.get("authorization")))
            super().do_POST()

    other = Stub()
    other.RequestHandlerClass = Recording
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("OLLAMA_API_BASE", other.url)
        monkeypatch.setenv("OLLAMA_API_KEY", "synthetic-environment-key")
        stub.script["key"] = {"json": reply("ollama")}
        await call("ollama_chat", stub.url, "key", transport=OneCall())
        assert ("/api/show", "Bearer synthetic-environment-key") in headers
    finally:
        other.shutdown()
        other.server_close()


@pytest.mark.parametrize("route", [r for r in ROUTES if r != "ollama_chat"])
async def test_a_call_makes_no_other_connection(stub, route, offline):
    stub.script["only"] = {"json": reply(ROUTES[route][2])}
    await call(route, stub.url, "only", transport=OneCall())
    await asyncio.sleep(0.5)  # the library finishes some work in the background
    assert len(stub.requests) == 1
    # a late Ollama lookup from an earlier test may land here; nothing else may
    assert [e for e in offline if e[1] != OLLAMA_DEFAULT_PORT] == []


async def test_library_fetches_a_url_found_in_a_message(stub, offline):
    """Why the gateway accepts text content only. Seen on anthropic with http://;
    the other routes passed the URL on to the provider."""
    stub.script["image"] = {"json": reply("anthropic")}
    content = [
        {"type": "text", "text": "case:image"},
        {"type": "image_url", "image_url": {"url": "http://image.invalid/a.png"}},
    ]
    await failing_call(
        "anthropic",
        stub.url,
        "image",
        transport=OneCall(),
        messages=[{"role": "user", "content": content}],
    )
    assert ("image.invalid", 80) in offline
    offline[:] = [e for e in offline if e[0] != "image.invalid"]


# ---------------------------------------------- provider continuation data

CONTINUATION = {
    # route -> (extra reply content, extra request message field, markers)
    "anthropic": (
        {
            "blocks": [
                {
                    "type": "thinking",
                    "thinking": "synthetic thought",
                    "signature": "sig-AAA+/==",
                },
                {"type": "redacted_thinking", "data": "opaque-BBB=="},
            ]
        },
        "thinking_blocks",
        ["sig-AAA+/==", "opaque-BBB=="],
    ),
    "openrouter": (
        {
            "reasoning_details": [
                {"type": "reasoning.encrypted", "data": "opaque-CCC=="}
            ]
        },
        "reasoning_details",
        ["opaque-CCC=="],
    ),
    "groq": ({"reasoning": "synthetic-DDD"}, "reasoning", ["synthetic-DDD"]),
    "nvidia_nim": (
        {"reasoning_content": "synthetic-EEE"},
        "reasoning_content",
        ["synthetic-EEE"],
    ),
    "openai": (
        {"reasoning_content": "synthetic-FFF"},
        "reasoning_content",
        ["synthetic-FFF"],
    ),
    "ollama_chat": ({"thinking": "synthetic-GGG"}, "thinking", ["synthetic-GGG"]),
}

# request fields the pinned library drops on the way back to the provider
DROPPED = {"ollama_chat"}


@pytest.mark.parametrize("route", CONTINUATION)
async def test_continuation_data_there_and_back(stub, route):
    family = ROUTES[route][2]
    extra, field, markers = CONTINUATION[route]
    stub.script["turn1"] = {"json": reply(family, extra=extra)}
    stub.script["turn2"] = {"json": reply(family)}
    wire = OneCall()
    await call(route, stub.url, "turn1", transport=wire)
    for marker in markers:  # present in the provider's own reply
        assert marker in wire.body.decode()

    value = extra["blocks"] if route == "anthropic" else extra[field]
    history = [
        {"role": "user", "content": "case:turn2"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "toolu_x",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": '{"path":"a"}'},
                }
            ],
            field: value,
        },
        {"role": "tool", "tool_call_id": "toolu_x", "content": "synthetic"},
    ]
    options: dict[str, Any] = {"messages": history}
    if route == "anthropic":
        options["thinking"] = {"type": "enabled", "budget_tokens": 1024}
        options["max_tokens"] = 2048
    await call(route, stub.url, "turn2", transport=OneCall(), **options)

    (sent,) = stub.seen("turn2")
    forwarded = all(marker in sent["body"] for marker in markers)
    assert forwarded == (route not in DROPPED)


async def test_ollama_thinking_goes_back_only_as_reasoning_content(stub):
    stub.script["turn2"] = {"json": reply("ollama")}
    history = [
        {"role": "user", "content": "case:turn2"},
        {"role": "assistant", "content": "", "reasoning_content": "synthetic-HHH"},
        {"role": "user", "content": "go on"},
    ]
    await call(
        "ollama_chat", stub.url, "turn2", transport=OneCall(), messages=history
    )
    (sent,) = stub.seen("turn2")
    assistant = json.loads(sent["body"])["messages"][1]
    keys = sorted(k for k, v in assistant.items() if v == "synthetic-HHH")
    print(f"OLLAMA assistant keys carrying it: {keys}")
    assert keys == ["thinking"]


async def test_ollama_generate_route_with_tools_changes_process_state(
    stub, monkeypatch
):
    """FR-012: why that route is never given tools."""
    monkeypatch.setattr(litellm, "add_function_to_prompt", False)
    stub.script["generate"] = {
        "json": {"model": "test-model", "response": "synthetic", "done": True}
    }
    try:
        await litellm.acompletion(
            model="ollama/test-model",
            messages=[{"role": "user", "content": "case:generate"}],
            tools=TOOLS,
            api_base=stub.url,
            num_retries=0,
            timeout=3,
        )
    except Exception:
        pass  # only the side effect matters here
    assert litellm.add_function_to_prompt is True
