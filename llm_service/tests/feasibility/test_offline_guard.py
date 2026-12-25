"""The feasibility tests may reach their mock endpoints and nothing else."""

import asyncio
import socket

import httpx
import offline_guard
import pytest


def listen_outside_the_mocks():
    """Listen on a port no mock has used.

    A mock's port stays allowed after the mock closes, and the system may give
    it out again.
    """
    skipped = []  # held open so the same port is not offered twice
    try:
        while True:
            server = socket.socket()
            server.bind(("127.0.0.1", 0))
            if server.getsockname()[1] not in offline_guard.MOCK_PORTS:
                server.listen()
                server.settimeout(0.3)
                return server
            skipped.append(server)
    finally:
        for taken in skipped:
            taken.close()


@pytest.fixture
def bystander():
    """A real listener that is not one of the test's mocks."""
    server = listen_outside_the_mocks()
    yield server
    server.close()


def nobody_connected(server):
    try:
        server.accept()
    except TimeoutError:
        return True
    return False


def test_bystander_is_never_on_a_mock_port(monkeypatch):
    offered = []

    class FirstOneIsAMock(set):
        def __contains__(self, port):
            offered.append(port)
            return len(offered) == 1

    monkeypatch.setattr(offline_guard, "MOCK_PORTS", FirstOneIsAMock())

    with listen_outside_the_mocks() as server:
        assert server.getsockname()[1] == offered[1] != offered[0]


def test_sync_connection_to_another_port_is_refused(bystander):
    with socket.socket() as client, pytest.raises(ConnectionRefusedError):
        client.connect(bystander.getsockname())
    assert nobody_connected(bystander)


async def test_async_connection_to_another_port_is_refused(bystander):
    port = bystander.getsockname()[1]
    async with httpx.AsyncClient(timeout=2) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"http://127.0.0.1:{port}/")
    assert nobody_connected(bystander)


async def test_stream_connection_to_another_port_is_refused(bystander):
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_connection(*bystander.getsockname())
    assert nobody_connected(bystander)


def test_other_hosts_are_not_resolved():
    with pytest.raises(OSError):
        socket.getaddrinfo("provider.invalid", 443)
