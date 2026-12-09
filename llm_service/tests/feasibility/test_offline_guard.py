"""The feasibility tests may reach their mock endpoints and nothing else."""

import asyncio
import socket

import httpx
import pytest


@pytest.fixture
def bystander():
    """A real listener that is not one of the test's mocks."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    server.settimeout(0.3)
    yield server
    server.close()


def nobody_connected(server):
    try:
        server.accept()
    except TimeoutError:
        return True
    return False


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
