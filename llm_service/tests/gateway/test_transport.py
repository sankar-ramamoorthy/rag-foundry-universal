"""The owned HTTP transport (spec 022 FR-008, FR-009, FR-040, FR-044; slice 2
criteria 9, 10, 11, 13).

One attempt, a deadline for the whole of it, a bounded and decoded reply, a
conservative account of what may have been sent, and every resource released. The
provider is a mock on the loopback interface; the guard refuses everything else.
"""

import asyncio
import gzip
import socket
import ssl
import threading
import time

import httpx
import pytest

from src.gateway import transport
from src.gateway.errors import GatewayError
from src.gateway.transport import Outbound
from tests.gateway.mock_provider import MockProvider, completion

LIMIT = 100_000
HEADERS = {"Content-Type": "application/json", "X-Synthetic": "1"}


def outbound(provider, body=b'{"synthetic":1}', path="/v1/chat/completions"):
    return Outbound(
        url=provider.url + path, headers=dict(HEADERS), body=body, max_tokens=10
    )


def run(provider_or_outbound, *, timeout=5.0, limit=LIMIT):
    target = provider_or_outbound
    if not isinstance(target, Outbound):
        target = outbound(target)
    return asyncio.run(transport.exchange(target, timeout=timeout, limit=limit))


def fails(provider, *, timeout=5.0, limit=LIMIT, **kw):
    with pytest.raises(GatewayError) as caught:
        run(outbound(provider, **kw), timeout=timeout, limit=limit)
    return caught.value


@pytest.fixture()
def clients(monkeypatch):
    """Every HTTP client the transport creates, so a test can see it was closed."""
    created = []
    real = httpx.AsyncClient

    class Recording(real):
        def __init__(self, *args, **kwargs):
            created.append((self, kwargs))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(transport.httpx, "AsyncClient", Recording)
    return created


# ------------------------------------------------------------- one attempt


def test_a_successful_exchange_returns_the_status_and_body(provider):
    provider.reply_with({"json": completion()})

    reply = run(provider)

    assert reply.status == 200
    assert b"synthetic answer" in reply.body
    (seen,) = provider.requests
    assert seen["method"] == "POST" and seen["path"] == "/v1/chat/completions"
    assert seen["raw"] == b'{"synthetic":1}'
    assert seen["headers"]["x-synthetic"] == "1"


@pytest.mark.parametrize("status", [400, 401, 429, 500, 503])
def test_an_error_status_is_returned_and_never_retried(provider, status):
    provider.reply_with({"status": status, "json": {"error": "synthetic"}})

    reply = run(provider)

    assert reply.status == status
    assert len(provider.requests) == 1


def test_a_redirect_is_returned_not_followed(provider):
    provider.reply_with({"redirect": "/elsewhere"})

    reply = run(provider)

    assert reply.status == 307
    assert [r["path"] for r in provider.requests] == ["/v1/chat/completions"]


def test_an_empty_reply_is_returned_as_it_is(provider):
    provider.reply_with({"status": 204, "body": b""})

    reply = run(provider)

    assert (reply.status, reply.body) == (204, b"")


# --------------------------------------------------------- attempt states


def test_a_hang_up_after_the_request_is_possibly_sent(provider):
    provider.reply_with({"close": True})

    err = fails(provider)

    assert err.code == "provider_unreachable"
    assert err.provider_attempt == "possibly_sent"
    assert err.provider_status is None
    assert len(provider.requests) == 1


def test_a_reply_that_is_not_http_is_possibly_sent(provider):
    provider.reply_with({"raw": b"\x00\x01 not http at all\r\n\r\n"})

    err = fails(provider)

    assert err.code == "provider_unreachable"
    assert err.provider_attempt == "possibly_sent"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_a_refused_connection_is_not_sent(provider, network):
    port = free_port()
    network.allow("127.0.0.1", port)
    target = Outbound(
        url=f"http://127.0.0.1:{port}/v1/chat/completions",
        headers=dict(HEADERS),
        body=b"{}",
        max_tokens=1,
    )

    with pytest.raises(GatewayError) as caught:
        run(target)

    assert caught.value.code == "provider_unreachable"
    assert caught.value.provider_attempt == "not_sent"
    assert provider.requests == []


def test_a_stalled_connection_phase_is_not_sent(provider, monkeypatch):
    from httpcore._backends import anyio as backend

    async def never_connects(self, *args, **kwargs):
        await asyncio.sleep(30)

    monkeypatch.setattr(backend.AnyIOBackend, "connect_tcp", never_connects)

    err = fails(provider, timeout=0.3)

    assert err.code == "provider_timeout"
    assert err.provider_attempt == "not_sent"
    assert provider.requests == []


def test_a_timeout_while_waiting_for_the_reply_is_possibly_sent(provider):
    provider.reply_with({"hang": True})

    started = time.monotonic()
    err = fails(provider, timeout=0.4)

    assert time.monotonic() - started < 2
    assert err.code == "provider_timeout"
    assert err.provider_attempt == "possibly_sent"
    assert err.provider_status is None
    assert provider.client_gone.wait(2), "the provider connection was not closed"


def test_a_slow_status_line_is_cut_off_at_the_deadline(provider):
    provider.reply_with({"delay": 3, "json": completion()})

    err = fails(provider, timeout=0.4)

    assert err.code == "provider_timeout"
    assert err.provider_attempt == "possibly_sent"


def test_a_reply_that_trickles_in_is_cut_off_by_the_total_deadline(provider):
    # each piece arrives well inside any per-read timeout; the total does not
    pieces = [(b" ", 0.2)] * 20
    provider.reply_with({"body": b"{}", "trickle": pieces})

    started = time.monotonic()
    err = fails(provider, timeout=0.7)

    assert time.monotonic() - started < 2.5
    assert err.code == "provider_timeout"
    assert err.provider_attempt == "response_received"
    assert err.provider_status == 200


def test_a_deadline_longer_than_the_reply_does_not_interfere(provider):
    provider.reply_with({"body": b'{"a":1}', "trickle": [(b"", 0.05)] * 2})

    assert run(provider, timeout=3).body == b'{"a":1}'


def test_the_deadline_is_one_for_the_whole_attempt(provider):
    # a slow reply followed by a slow body: neither alone passes the deadline
    provider.reply_with({"delay": 0.4, "body": b"{}", "trickle": [(b" ", 0.4)] * 3})

    err = fails(provider, timeout=1.0)

    assert err.code == "provider_timeout"


# ------------------------------------------------------- bounded reply


def test_a_reply_over_the_limit_is_refused_after_a_status_came_back(provider):
    provider.reply_with({"body": b" " * 5000})

    err = fails(provider, limit=1000)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert err.provider_status == 200
    assert "larger" in err.message


def test_a_reply_with_no_declared_length_is_counted_as_it_arrives(provider):
    # the length cannot be trusted, or may be missing: the running count decides
    provider.reply_with({"body": b" " * 5000, "no_length": True})

    err = fails(provider, limit=1000)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert "larger" in err.message


def test_a_reply_that_never_stops_is_cut_off_at_the_limit(provider):
    pieces = [(b" " * 1000, 0.0)] * 200
    provider.reply_with({"body": b"", "trickle": pieces, "no_length": True})

    started = time.monotonic()
    err = fails(provider, limit=3000)

    assert time.monotonic() - started < 3
    assert "larger" in err.message


def test_a_reply_without_a_length_that_fits_is_read_whole(provider):
    provider.reply_with({"body": b'{"a":1}', "no_length": True})

    assert run(provider).body == b'{"a":1}'


def test_a_reply_exactly_at_the_limit_is_accepted(provider):
    provider.reply_with({"body": b"x" * 1000})

    assert len(run(provider, limit=1000).body) == 1000


def test_a_declared_length_over_the_limit_is_refused_without_reading_it(provider):
    provider.reply_with({"body": b"{}", "trickle": [(b" " * 10, 5)]})  # would stall

    started = time.monotonic()
    err = fails(provider, limit=5)

    assert time.monotonic() - started < 2
    assert err.provider_attempt == "response_received"


def test_a_gzip_reply_is_decoded(provider):
    provider.reply_with({"json": completion(), "gzip": True})

    reply = run(provider)

    assert reply.status == 200 and b"synthetic answer" in reply.body


def test_a_gzip_reply_that_expands_past_the_limit_is_refused(provider):
    bomb = b'{"x":"' + b"0" * 5_000_000 + b'"}'
    assert len(gzip.compress(bomb)) < 10_000
    provider.reply_with({"body": bomb, "gzip": True})

    err = fails(provider, limit=100_000)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert "larger" in err.message


def test_decoding_stops_at_the_limit_and_does_not_inflate_the_whole_reply(
    provider, monkeypatch
):
    produced = []
    real = transport.zlib.decompressobj

    class Watching:
        def __init__(self, *args, **kwargs):
            self.inner = real(*args, **kwargs)

        def decompress(self, data, max_length=0):
            out = self.inner.decompress(data, max_length)
            produced.append(len(out))
            return out

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(
        transport.zlib, "decompressobj", lambda *a, **k: Watching(*a, **k)
    )
    provider.reply_with({"body": b"0" * 20_000_000, "gzip": True})

    fails(provider, limit=100_000)

    assert sum(produced) <= 100_000 + 1


@pytest.mark.parametrize("encoding", ["br", "zstd", "deflate", "gzip, br", "compress"])
def test_an_encoding_the_gateway_did_not_ask_for_is_refused(provider, encoding):
    provider.reply_with({"body": b"{}", "encoding": encoding})

    err = fails(provider)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert "encoding" in err.message


def test_identity_encoding_is_accepted(provider):
    provider.reply_with({"body": b"{}", "encoding": "identity"})

    assert run(provider).body == b"{}"


def test_garbage_claimed_as_gzip_is_a_controlled_error(provider):
    provider.reply_with({"body": b"this is not gzip", "encoding": "gzip"})

    err = fails(provider)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"


def test_a_truncated_gzip_reply_is_a_controlled_error(provider):
    whole = gzip.compress(b'{"a": "' + b"x" * 1000 + b'"}')
    provider.reply_with({"body": whole[: len(whole) // 2], "encoding": "gzip"})

    err = fails(provider)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"


def _member(payload: bytes) -> bytes:
    return gzip.compress(payload)


JSON_ONE = b'{"first": true}'
JSON_TWO = b'{"second": true}'


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param(_member(JSON_TWO), id="a second member"),
        pytest.param(_member(b""), id="an empty second member"),
        pytest.param(b"\x00" * 8, id="zero padding"),
        pytest.param(b"trailing bytes", id="trailing text"),
        pytest.param(b"\x1f\x8b", id="the start of another member"),
    ],
)
def test_data_after_the_first_gzip_member_is_refused(provider, extra):
    provider.reply_with(
        {"body": _member(JSON_ONE) + extra, "encoding": "gzip", "status": 200}
    )

    err = fails(provider)

    assert err.code == "provider_error"
    assert err.provider_attempt == "response_received"
    assert err.provider_status == 200
    assert "more than one compressed part" in err.message
    assert "first" not in err.message and "second" not in err.message


def test_a_single_member_is_still_accepted(provider):
    provider.reply_with({"body": _member(JSON_ONE), "encoding": "gzip"})

    assert run(provider).body == JSON_ONE


def test_trailing_data_arriving_in_a_later_piece_is_refused(provider):
    whole = _member(JSON_ONE) + _member(JSON_TWO)
    provider.reply_with({"body": whole, "encoding": "gzip", "trickle": 0.0})

    err = fails(provider)

    assert "more than one compressed part" in err.message


def test_a_concatenated_member_that_would_expand_is_still_bounded(
    provider, monkeypatch
):
    produced = []
    real = transport.zlib.decompressobj

    class Watching:
        def __init__(self, *args, **kwargs):
            self.inner = real(*args, **kwargs)

        def decompress(self, data, max_length=0):
            out = self.inner.decompress(data, max_length)
            produced.append(len(out))
            return out

        def __getattr__(self, name):
            return getattr(self.inner, name)

    monkeypatch.setattr(
        transport.zlib, "decompressobj", lambda *a, **k: Watching(*a, **k)
    )
    bomb = _member(b"0" * 20_000_000)
    provider.reply_with({"body": _member(JSON_ONE) + bomb, "encoding": "gzip"})

    err = fails(provider, limit=100_000)

    assert "more than one compressed part" in err.message
    assert sum(produced) <= 100_000 + 1  # the second member was never inflated


def test_trailing_data_does_not_get_past_the_wire_limit(provider):
    provider.reply_with(
        {"body": _member(JSON_ONE) + b"\x00" * 50_000, "encoding": "gzip"}
    )

    err = fails(provider, limit=10_000)

    assert err.provider_attempt == "response_received"
    assert err.code == "provider_error"


# ------------------------------------------------------ resources released


def test_the_client_is_closed_after_success_and_after_each_failure(provider, clients):
    for step in (
        {"json": completion()},
        {"status": 500, "json": {}},
        {"close": True},
        {"body": b" " * 5000},
    ):
        provider.reply_with(step)
        try:
            run(provider, limit=1000 if "body" in step else LIMIT)
        except GatewayError:
            pass

    assert len(clients) == 4
    assert all(client.is_closed for client, _ in clients)


def test_the_client_is_closed_after_a_timeout(provider, clients):
    provider.reply_with({"hang": True})

    fails(provider, timeout=0.3)

    assert all(client.is_closed for client, _ in clients)
    assert provider.client_gone.wait(2)


def test_a_cancelled_attempt_releases_its_connection(provider, clients):
    provider.reply_with({"hang": True})

    async def scenario():
        task = asyncio.ensure_future(
            transport.exchange(outbound(provider), timeout=30, limit=LIMIT)
        )
        for _ in range(100):  # wait until the request has reached the provider
            if provider.requests:
                break
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())

    assert len(provider.requests) == 1
    assert provider.client_gone.wait(2), "the provider connection was not closed"
    assert all(client.is_closed for client, _ in clients)


def test_each_attempt_uses_its_own_connection(provider, clients):
    provider.reply_with({"json": completion()})

    run(provider)
    run(provider)

    assert len(clients) == 2


# --------------------------------------------- what the client may and may not do


def test_the_client_never_retries_follows_redirects_or_trusts_the_environment(
    provider, clients, monkeypatch
):
    seen = []
    real = httpx.AsyncHTTPTransport.__init__

    def spy(self, *args, **kwargs):
        seen.append(kwargs)
        real(self, *args, **kwargs)

    monkeypatch.setattr(transport.httpx.AsyncHTTPTransport, "__init__", spy)

    run(provider)

    ((_, client_kwargs),) = clients
    (wire,) = seen
    assert client_kwargs["follow_redirects"] is False
    assert client_kwargs["trust_env"] is False
    assert wire.get("retries", 0) == 0
    assert wire.get("trust_env") is False
    context = wire["verify"]  # certificate verification stays on
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert not wire.get("http2", False)
    assert wire.get("cert") is None


def test_certificate_verification_is_never_switched_off(provider, clients, monkeypatch):
    seen = []
    real = httpx.AsyncHTTPTransport.__init__
    monkeypatch.setattr(
        transport.httpx.AsyncHTTPTransport,
        "__init__",
        lambda self, *a, **k: (seen.append((a, k)), real(self, *a, **k))[1],
    )

    run(provider)

    for args, kwargs in seen:
        assert kwargs.get("verify", True) is not False
        assert False not in args
        context = kwargs["verify"]
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    for _, kwargs in clients:
        assert kwargs.get("verify", True) is not False


def test_the_prepared_tls_context_is_reused_by_every_attempt(provider):
    first = transport.tls_context()

    run(provider)
    run(provider)

    assert transport.tls_context() is first


def test_proxy_and_certificate_environment_settings_are_ignored(
    provider, network, monkeypatch
):
    proxy = MockProvider()
    thread = threading.Thread(
        target=proxy.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
    )
    thread.start()
    network.allow("127.0.0.1", proxy.port)
    try:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            monkeypatch.setenv(name, proxy.url)
        monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent/ca-bundle.pem")
        monkeypatch.setenv("SSL_CERT_DIR", "/nonexistent")
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", "/nonexistent/ca.pem")
        monkeypatch.setenv("CURL_CA_BUNDLE", "/nonexistent/ca.pem")
        monkeypatch.delenv("NO_PROXY", raising=False)
        transport.prepare()  # built under the hostile environment

        reply = run(provider)

        assert reply.status == 200
        assert len(provider.requests) == 1  # straight to the provider
        assert proxy.requests == []  # nothing went near the proxy
    finally:
        proxy.stop()
        thread.join(timeout=5)


def test_nothing_but_the_one_request_reaches_the_provider(provider, network):
    provider.reply_with({"status": 500, "json": {"error": "x"}})

    run(provider)

    assert len(provider.requests) == 1
    assert set(network.reached) == {("127.0.0.1", provider.port)}


# ------------------------------------------------------- unexpected failures


def test_an_unexpected_failure_is_a_possibly_sent_error_without_its_text(
    provider, monkeypatch
):
    async def explode(self, *args, **kwargs):
        raise RuntimeError("secret-marker-in-an-exception")

    monkeypatch.setattr(transport.httpx.AsyncClient, "send", explode)

    err = fails(provider)

    assert err.code == "provider_unreachable"
    assert err.provider_attempt == "possibly_sent"
    assert "secret-marker" not in err.message
    assert provider.requests == []
