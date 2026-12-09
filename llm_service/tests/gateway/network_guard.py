"""A per-test guard: any socket connection or name lookup is recorded and refused.

The control plane makes no network request at all, so a test fails if the guard
saw even one. This is the function-scoped version of the guard in
``tests/feasibility``; that one is process-wide and needs its own process.
"""

import asyncio.proactor_events
import asyncio.selector_events
import socket
import threading
from typing import Any, List, Tuple

import pytest

_local = threading.local()


class Guard:
    def __init__(self) -> None:
        self.attempts: List[Tuple[str, Any]] = []

    def refuse(self, what: str, target: Any) -> None:
        self.attempts.append((what, target))
        raise ConnectionRefusedError("offline test: no network is allowed")


def _internet(sock: socket.socket) -> bool:
    return sock.family in (socket.AF_INET, socket.AF_INET6)


def install(monkeypatch: pytest.MonkeyPatch) -> Guard:
    guard = Guard()
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    pair = socket.socketpair

    def guarded_connect(sock, address):
        if _internet(sock) and not getattr(_local, "pairing", False):
            guard.refuse("connect", address)
        return connect(sock, address)

    def guarded_connect_ex(sock, address):
        if _internet(sock) and not getattr(_local, "pairing", False):
            guard.refuse("connect_ex", address)
        return connect_ex(sock, address)

    def guarded_lookup(host, *args, **kwargs):
        guard.refuse("getaddrinfo", host)

    def own_pair(*args, **kwargs):
        # on Windows the event loop wakes itself over a loopback connection
        _local.pairing = True
        try:
            return pair(*args, **kwargs)
        finally:
            _local.pairing = False

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", guarded_lookup)
    monkeypatch.setattr(socket, "socketpair", own_pair)

    for loop_class in (
        asyncio.selector_events.BaseSelectorEventLoop,
        asyncio.proactor_events.BaseProactorEventLoop,
    ):
        original = loop_class.sock_connect

        async def guarded_sock_connect(loop, sock, address, _original=original):
            if _internet(sock) and not getattr(_local, "pairing", False):
                guard.refuse("sock_connect", address)
            return await _original(loop, sock, address)

        monkeypatch.setattr(loop_class, "sock_connect", guarded_sock_connect)
    return guard
