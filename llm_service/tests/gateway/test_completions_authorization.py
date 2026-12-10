"""The last authorization before dispatch (spec 022, slice 2 correction).

The pin is verified first, so that the body's size limit is the pin's and only a
caller with a valid pin makes the gateway read. The body then takes time to
arrive; the pin can expire, be revoked or lose its approval meanwhile. Each of
those must stop the call, and the provider must receive nothing.
"""

import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest

from src.gateway import connections, pins
from src.gateway.errors import GatewayError
from tests.gateway.conftest import ADMIN, CALLER, provider_config, use_registry

URL = "/v1/chat/completions"
SETTINGS = "/v1/gateway/admin/settings"
FIRST = b'{"messages": [{"role": "user", '
SECOND = b'"content": "hello"}]}'


def during_the_body(token, between):
    """POST the request with a body that pauses mid-way, and run ``between`` while
    the gateway is waiting for the rest."""
    from src.api.v1.main import app

    async def pieces():
        yield FIRST
        between()
        yield SECOND

    async def post():
        wire = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=wire, base_url="http://gateway") as c:
            return await c.post(
                URL,
                content=pieces(),
                headers={
                    **CALLER,
                    "X-Foundry-Pin": token,
                    "Content-Type": "application/json",
                },
            )

    return asyncio.run(post())


def refused(response, served, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["error"]["code"] == code
    assert body["foundry"]["provider_attempt"] == "not_sent"
    assert served.provider.requests == []
    return body


def test_a_call_whose_pin_is_still_good_after_the_body_is_served(served):
    response = during_the_body(served.pin(), lambda: None)

    assert response.status_code == 200, response.text
    assert len(served.provider.requests) == 1


def test_a_pin_that_expires_while_the_body_arrives_sends_nothing(served, monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr(pins, "time", SimpleNamespace(time=lambda: clock[0]))
    token = served.pin(run_seconds=1)  # expires 61 seconds on

    def later():
        clock[0] += 3600

    refused(during_the_body(token, later), served, 409, "pin_expired")


def test_a_revocation_while_the_body_arrives_sends_nothing(served):
    def revoke():
        done = served.client.post("/v1/gateway/admin/revoke", headers=ADMIN)
        assert done.status_code == 200

    refused(during_the_body(served.pin(), revoke), served, 409, "pin_invalid")


def test_a_withdrawn_approval_while_the_body_arrives_sends_nothing(served):
    def withdraw():
        done = served.client.put(
            SETTINGS,
            json={"withdraw": [{"kind": "alias", "name": "mock"}]},
            headers=ADMIN,
        )
        assert done.status_code == 200

    refused(
        during_the_body(served.pin(), withdraw), served, 403, "connection_not_approved"
    )


def test_an_approval_withdrawn_and_granted_again_is_a_new_approval(served):
    """A new approval has a new identifier, so the old pin does not follow it."""

    def churn():
        entry = {"kind": "alias", "name": "mock"}
        served.client.put(SETTINGS, json={"withdraw": [entry]}, headers=ADMIN)
        served.client.put(SETTINGS, json={"approve": [entry]}, headers=ADMIN)

    refused(
        during_the_body(served.pin(), churn), served, 403, "connection_not_approved"
    )


def test_the_dispatch_check_reads_neither_the_registry_nor_the_model(
    served, monkeypatch
):
    """Routing stays the snapshot that was fingerprinted: nothing is resolved
    again between the first check and the request."""
    reads = []
    real = connections.current
    monkeypatch.setattr(
        connections, "current", lambda *a, **k: (reads.append(1), real(*a, **k))[1]
    )
    token = served.pin()
    reads.clear()
    verified = pins.verify_connection(token)
    assert len(reads) == 1

    pins.authorize_dispatch(token, verified)
    pins.authorize_dispatch(token, verified)

    assert len(reads) == 1


def test_a_registry_change_during_the_body_does_not_change_where_it_goes(served):
    """The call is judged on, and sent to, the connection that was verified."""
    elsewhere = provider_config(served.provider.url)

    def repoint():
        elsewhere["models"]["mock"]["api_base"] = "http://nowhere.example.invalid/v1"
        use_registry(served.monkeypatch, elsewhere)

    response = during_the_body(served.pin(), repoint)

    assert response.status_code == 200, response.text
    assert len(served.provider.requests) == 1  # the verified address, not the new one


def test_the_check_is_synchronous_and_directly_before_the_transport():
    """No await between the final check and the hand-over to the transport."""
    import inspect

    from src.gateway import completions

    source = inspect.getsource(completions.create_completion)
    between = source.split("authorize_dispatch")[1].split("await transport.exchange")[0]
    assert "await" not in between


def test_a_different_pin_does_not_pass_the_last_check(served):
    verified = pins.verify_connection(served.pin(model="mock"))
    other = served.pin(model="mock")  # validly signed, but not the one verified

    with pytest.raises(GatewayError) as caught:
        pins.authorize_dispatch(other, verified)

    assert caught.value.code == "pin_invalid"
