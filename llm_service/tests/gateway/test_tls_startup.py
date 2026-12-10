"""The TLS context is built once, at start-up (spec 022, slice 2 correction).

Building it is synchronous work of a few hundred milliseconds, and a deadline
cannot interrupt synchronous work, so it must not happen inside a call.
"""

import logging
import os
import ssl
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from src import gateway
from src.gateway import credentials, transport
from src.gateway.errors import GatewayError
from tests.gateway.test_transport import fails, run


@pytest.fixture()
def unprepared(monkeypatch):
    monkeypatch.setattr(transport, "_context", None)


def test_start_up_builds_a_verifying_context(gw, unprepared):
    gateway.start()

    context = transport.tls_context()
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname


def test_start_up_touches_no_network(gw, unprepared, network):
    gateway.start()

    assert network.reached == [] and network.attempts == []


def test_start_up_changes_no_process_wide_setting(gw, unprepared):
    environment = dict(os.environ)
    https = ssl._create_default_https_context
    default = ssl.create_default_context
    defaults = (httpx.Client.__init__, httpx.AsyncClient.__init__)

    gateway.start()

    assert dict(os.environ) == environment
    assert ssl._create_default_https_context is https
    assert ssl.create_default_context is default
    assert (httpx.Client.__init__, httpx.AsyncClient.__init__) == defaults


def test_the_application_start_up_prepares_it(creds, unprepared):
    from src.api.v1.main import app

    with TestClient(app):
        assert transport.tls_context().verify_mode == ssl.CERT_REQUIRED


def test_a_failed_build_does_not_stop_the_service_or_the_credentials(
    gw, unprepared, monkeypatch, caplog
):
    def fail():
        raise RuntimeError("secret-marker-in-the-failure")

    monkeypatch.setattr(transport.httpx, "create_ssl_context", fail)
    monkeypatch.setenv("LLM_GATEWAY_TOKEN", "caller-token-synthetic-0123456789abcdef")
    monkeypatch.setenv("LLM_ADMIN_SECRET", "admin-secret-synthetic-0123456789abcdef")
    caplog.set_level(logging.DEBUG)

    gateway.start()  # does not raise

    assert credentials.signing_key() is not None  # the other step still happened
    assert "secret-marker" not in caplog.text
    assert "TLS settings could not be prepared" in caplog.text


def test_a_failed_build_leaves_the_application_and_ask_starting(
    creds, unprepared, monkeypatch
):
    from src.api.v1.main import app

    monkeypatch.setattr(transport, "prepare", lambda: 1 / 0)

    with TestClient(app) as api:  # the lifespan ran and the service answers
        assert api.get("/v1/gateway/limits", headers={}).status_code in (200, 401)
        assert api.get("/openapi.json").status_code == 200
        assert any(getattr(route, "path", "") == "/generate" for route in app.routes), (
            "Ask's route is still registered"
        )


def test_a_credential_failure_does_not_stop_the_tls_context(
    gw, unprepared, monkeypatch
):
    monkeypatch.setattr(credentials, "ensure", lambda: 1 / 0)

    gateway.start()

    assert transport.tls_context() is not None


def test_a_call_without_a_prepared_context_is_refused_before_anything_is_sent(
    served, unprepared, monkeypatch
):
    built = []
    monkeypatch.setattr(
        transport.httpx, "create_ssl_context", lambda *a, **k: built.append(1)
    )

    response = served.call()

    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"]["code"] == "gateway_unavailable"
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert served.provider.requests == []
    assert built == []  # no synchronous build inside the call


def test_the_transport_never_builds_a_context_itself(provider, unprepared, monkeypatch):
    built = []
    monkeypatch.setattr(
        transport.httpx, "create_ssl_context", lambda *a, **k: built.append(1)
    )

    err = fails(provider)

    assert isinstance(err, GatewayError) and err.code == "gateway_unavailable"
    assert err.provider_attempt == "not_sent"
    assert built == [] and provider.requests == []


def test_the_first_call_after_start_up_builds_nothing(served, monkeypatch):
    def trap(*args, **kwargs):
        raise AssertionError("a TLS context was built inside a call")

    monkeypatch.setattr(transport.httpx, "create_ssl_context", trap)

    first = served.call()
    second = served.call()

    assert first.status_code == 200 and second.status_code == 200, first.text


def test_a_slow_build_is_paid_at_start_up_not_inside_the_deadline(
    provider, unprepared, monkeypatch
):
    real = transport.httpx.create_ssl_context
    builds = []

    def slow(*args, **kwargs):
        time.sleep(0.8)  # more than the whole deadline below
        builds.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(transport.httpx, "create_ssl_context", slow)
    transport.prepare()  # start-up pays it
    assert builds == [1]

    started = time.monotonic()
    reply = run(provider, timeout=0.5)  # the first attempt, with a short deadline

    assert reply.status == 200
    assert time.monotonic() - started < 0.5
    assert builds == [1]
