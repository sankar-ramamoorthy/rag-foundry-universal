"""Caller disconnect as the cancellation signal (spec 022, slice 6, task S6-1;
FR-010, requirement C1).

Each test drives the real ASGI app with a scripted caller and the loopback mock
provider, using barriers rather than sleeps to place the disconnect: before the send,
after the provider received the request, after the provider's status, and racing
completion. The invariants are the same everywhere: the mock sees zero or one request,
the connection to it is closed, exactly one finalization is logged, and no task
survives.
"""

import asyncio
import json
import logging
import time

import pytest

from src.api.v1.main import app
from src.gateway import capture, disconnect, pins, transport
from tests.gateway.asgi_caller import Caller, until
from tests.gateway.mock_provider import completion

LOG = "src.gateway.completions"


def finalizations(caplog):
    return [r for r in caplog.records if r.getMessage().startswith("gateway call ")]


def received(served, count=1):
    return lambda: len(served.provider.requests) >= count


def test_a_connected_caller_is_not_cancelled(run, served, caplog):
    served.provider.reply_with({"delay": 0.3, "json": completion()})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        await caller.finished()  # the caller stays connected throughout
        return caller

    caller = run(scenario)
    assert caller.status == 200
    assert caller.reply["foundry"]["provider_attempt"] == "response_received"
    assert len(served.provider.requests) == 1
    assert len(finalizations(caplog)) == 1


def test_a_disconnect_before_the_send_prevents_it(run, served, caplog):
    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start(disconnect_at_once=True)  # gone before anything is sent
        await caller.finished()
        return caller

    caller = run(scenario)
    assert served.provider.requests == []  # zero requests
    assert caller.reply["foundry"]["provider_attempt"] == "not_sent"
    assert len(finalizations(caplog)) == 1


def test_a_disconnect_after_the_provider_got_the_request(run, served, caplog):
    served.provider.reply_with({"hang": True})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))  # the request reached the provider
        started = time.monotonic()
        caller.disconnect()
        await caller.finished(within=3)
        assert time.monotonic() - started < 2  # not left to the 60 s deadline
        await until(s.provider.client_gone.is_set)  # the connection was closed
        return caller

    caller = run(scenario)
    assert len(served.provider.requests) == 1  # never a second
    assert caller.reply["foundry"]["provider_attempt"] == "possibly_sent"
    assert caller.reply["foundry"]["provider_status"] is None
    assert len(finalizations(caplog)) == 1


def test_a_disconnect_after_the_provider_status(run, served, caplog):
    served.provider.reply_with(
        {"json": completion(), "trickle": [(b" ", 30)]}  # status now, end never
    )

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        await asyncio.sleep(0.2)  # the status line and headers have arrived
        caller.disconnect()
        await caller.finished(within=3)
        await until(s.provider.client_gone.is_set)
        return caller

    caller = run(scenario)
    assert len(served.provider.requests) == 1
    assert caller.reply["foundry"]["provider_attempt"] == "response_received"
    assert caller.reply["foundry"]["provider_status"] == 200
    assert len(finalizations(caplog)) == 1


@pytest.mark.parametrize("delay", [0, 0.02, 0.05, 0.1, 0.2])
def test_completion_racing_a_disconnect_finalizes_once(run, served, caplog, delay):
    served.provider.reply_with({"delay": 0.1, "json": completion()})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        await asyncio.sleep(delay)
        caller.disconnect()
        await caller.finished(within=3)
        return caller

    caller = run(scenario)
    assert len(served.provider.requests) == 1
    assert len(finalizations(caplog)) == 1
    assert caller.reply["foundry"]["provider_attempt"] in (
        "response_received",
        "possibly_sent",
    )


def test_the_whole_call_deadline_still_holds(run, served):
    served.provider.reply_with({"hang": True})

    async def scenario(s):
        caller = Caller(
            app,
            s.pin(),
            {"messages": [{"role": "user", "content": "x"}], "timeout_seconds": 1},
        )
        started = time.monotonic()
        caller.start()
        await caller.finished(within=5)  # the caller never disconnects
        return caller, time.monotonic() - started

    caller, elapsed = run(scenario)
    assert caller.status == 504
    assert caller.reply["error"]["code"] == "provider_timeout"
    assert 0.9 < elapsed < 3


def test_a_trickling_reply_is_still_bounded_by_the_original_deadline(run, served):
    served.provider.reply_with(
        {"json": completion(), "trickle": [(b" ", 0.3)] * 40}  # 12 s of dribble
    )

    async def scenario(s):
        caller = Caller(
            app,
            s.pin(),
            {"messages": [{"role": "user", "content": "x"}], "timeout_seconds": 1},
        )
        started = time.monotonic()
        caller.start()
        await caller.finished(within=5)
        return caller, time.monotonic() - started

    caller, elapsed = run(scenario)
    assert caller.reply["error"]["code"] == "provider_timeout"
    assert elapsed < 3


def test_no_task_is_added_between_the_last_authorization_and_the_send(
    run, served, monkeypatch
):
    """C1: the dispatch authorization is synchronous and the exchange starts with no
    suspension after it, so the watcher cannot open a window for another task."""
    events = []
    real_authorize = pins.authorize_dispatch
    real_exchange = transport.exchange

    def authorize(*args, **kwargs):
        result = real_authorize(*args, **kwargs)
        asyncio.get_running_loop().call_soon(events.append, "other task ran")
        events.append("authorized")
        return result

    async def exchange(*args, **kwargs):
        events.append("exchange started")
        return await real_exchange(*args, **kwargs)

    monkeypatch.setattr(pins, "authorize_dispatch", authorize)
    monkeypatch.setattr(transport, "exchange", exchange)

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await caller.finished()
        return caller

    run(scenario)
    assert events[:2] == ["authorized", "exchange started"]


def test_a_cancellation_that_is_not_the_callers_still_propagates(run, served):
    served.provider.reply_with({"hang": True})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        assert caller.task is not None
        caller.task.cancel()  # for example, the server shutting down
        with pytest.raises(asyncio.CancelledError):
            await caller.task
        await until(s.provider.client_gone.is_set)  # still released the connection

    run(scenario)


def test_a_real_server_sees_the_caller_hang_up(served, caplog, network):
    """The same behavior through uvicorn and a real socket, not only the scripted
    ASGI caller: the server's own disconnect reporting reaches the watcher."""
    import socket
    import threading

    import uvicorn

    caplog.set_level(logging.INFO, logger=LOG)
    served.provider.reply_with({"hang": True})
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, lifespan="off", log_level="warning"
    )
    server = uvicorn.Server(config)
    listener = socket.socket()  # pre-bound: a host name would need a lookup
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started
    port = listener.getsockname()[1]
    network.allow("127.0.0.1", port)
    try:
        body = b'{"messages":[{"role":"user","content":"hello"}]}'
        head = (
            "POST /v1/chat/completions HTTP/1.1\r\nHost: x\r\n"
            f"Authorization: Bearer caller-token-synthetic-0123456789abcdef\r\n"
            f"X-Foundry-Pin: {served.pin()}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n"
        ).encode()
        with socket.socket() as caller:
            caller.settimeout(5)
            caller.connect(("127.0.0.1", port))
            caller.sendall(head + body)
            end = time.monotonic() + 5
            while not served.provider.requests and time.monotonic() < end:
                time.sleep(0.02)
            assert len(served.provider.requests) == 1
        # the caller hung up; the provider's connection must close promptly
        assert served.provider.client_gone.wait(3)
        end = time.monotonic() + 3
        while not finalizations(caplog) and time.monotonic() < end:
            time.sleep(0.02)
        assert len(finalizations(caplog)) == 1
        assert "attempt=possibly_sent" in finalizations(caplog)[0].getMessage()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()


def test_a_cancellation_beside_the_watchers_is_not_swallowed():
    """If the watcher cancelled the task and something else did too, the watcher must
    not claim the cancellation: it is given back to whoever else asked."""
    from src.gateway.disconnect import Watch

    async def absorb():  # the task was cancelled while running: take the exception
        try:
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            pass

    async def main():
        task = asyncio.current_task()
        assert task is not None
        watch = Watch(None)  # type: ignore[arg-type]
        assert watch.ours() is False  # it never fired
        watch.fired = True
        task.cancel()  # the watcher's request
        assert watch.ours() is True  # only its own: taken back
        await absorb()
        watch.fired = True
        task.cancel()  # the watcher's request...
        task.cancel()  # ...and another party's
        assert watch.ours() is False  # someone else still wants it cancelled
        assert task.cancelling() == 1
        await absorb()
        while task.cancelling():
            task.uncancel()

    asyncio.run(main())


# ------------------------- one finalization under external cancellation (F2)


def cancelled_call(served, caller):
    """The handler's task must end cancelled: nothing swallows the cancellation."""

    async def go():
        assert caller.task is not None
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(caller.task, 3)

    return go()


def only_finalization(caplog):
    (record,) = finalizations(caplog)
    return record.getMessage()


@pytest.mark.parametrize("status_seen", [False, True])
def test_an_external_cancellation_is_finalized_once_and_propagates(
    run, served, caplog, status_seen
):
    plan = {"json": completion(), "trickle": [(b" ", 30)]}
    served.provider.reply_with(plan if status_seen else {"hang": True})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        await asyncio.sleep(0.2)
        caller.cancel()  # not the caller's disconnect: a shutdown, say
        await cancelled_call(s, caller)
        await until(s.provider.client_gone.is_set)
        return caller

    caller = run(scenario)
    assert caller.sent == []  # no reply is invented for a cancelled handler
    assert len(served.provider.requests) == 1
    line = only_finalization(caplog)
    assert "outcome=cancelled " in line
    expected = (
        "attempt=response_received provider_status=200"
        if status_seen
        else "attempt=possibly_sent provider_status=None"
    )
    assert expected in line


def test_an_external_cancellation_is_captured_without_invented_usage(
    run, served, monkeypatch, tmp_path
):
    store = tmp_path / "capture"
    monkeypatch.setenv("LLM_PROVIDER_CAPTURE_DIR", str(store))
    served.provider.reply_with({"hang": True})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        caller.cancel()
        await cancelled_call(s, caller)

    run(scenario)
    assert capture.drain(5)
    (path,) = list(store.rglob("*.json"))
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["result"]["status"] == "cancelled"
    assert record["gateway"]["provider_attempt"] == "possibly_sent"
    assert record["provider_response"] is None
    assert "usage" not in record["result"]
    assert "usage_source" not in record["result"]


@pytest.mark.parametrize("watcher_first", [False, True])
def test_the_watcher_and_another_party_cancelling_together(
    run, served, caplog, monkeypatch, watcher_first
):
    served.provider.reply_with({"hang": True})
    answers = []
    real_ours = disconnect.Watch.ours

    def ours(self):
        fired = self.fired
        answer = real_ours(self)
        answers.append((fired, answer))
        return answer

    monkeypatch.setattr(disconnect.Watch, "ours", ours)

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        caller.disconnect()
        if watcher_first:
            await asyncio.sleep(0)  # the watcher runs and cancels; then another does
        caller.cancel()
        await cancelled_call(s, caller)
        await until(s.provider.client_gone.is_set)

    run(scenario)
    assert answers == [(True, False)]  # both asked, so it is not the watcher's alone
    assert len(served.provider.requests) == 1
    line = only_finalization(caplog)
    assert "outcome=cancelled " in line
    assert "attempt=possibly_sent" in line


@pytest.mark.parametrize(("status", "outcome"), [(200, "ok"), (429, "provider_error")])
def test_a_cancellation_arriving_as_the_exchange_completes(
    run, served, caplog, monkeypatch, status, outcome
):
    """The request to cancel is made as the exchange returns, so it is delivered at
    the next suspension: while the handler is finishing."""
    served.provider.reply_with({"status": status, "json": completion()})
    real_exchange = transport.exchange

    async def exchange(*args, **kwargs):
        try:
            return await real_exchange(*args, **kwargs)
        finally:
            handler = asyncio.current_task()
            assert handler is not None
            handler.cancel()

    monkeypatch.setattr(transport, "exchange", exchange)

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await cancelled_call(s, caller)

    run(scenario)
    assert f"outcome={outcome} " in only_finalization(caplog)


@pytest.mark.parametrize("delay", [0, 0.05, 0.09, 0.1, 0.11, 0.2])
def test_completion_racing_an_external_cancellation_finalizes_once(
    run, served, caplog, delay
):
    served.provider.reply_with({"delay": 0.1, "json": completion()})

    async def scenario(s):
        caller = Caller(app, s.pin())
        caller.start()
        await until(received(s))
        await asyncio.sleep(delay)
        caller.cancel()  # does nothing if the call has already ended
        assert caller.task is not None
        try:
            await asyncio.wait_for(caller.task, 3)
        except asyncio.CancelledError:
            pass

    run(scenario)
    assert len(served.provider.requests) == 1
    only_finalization(caplog)
