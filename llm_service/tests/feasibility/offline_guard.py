"""Refuse every network connection except to a test's own mock endpoints.

Installed once and never removed, so it also covers the library's background
threads after a test has finished. It therefore needs its own pytest process.

It sees Python sockets and asyncio connections. It cannot see networking done
by native code.
"""

import asyncio.proactor_events
import asyncio.selector_events
import socket
import threading
from typing import Any

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
MOCK_PORTS: set[int] = set()
REFUSED: list[tuple[str, int]] = []

_local = threading.local()
_installed = False


def _check(host: Any, port: Any) -> None:
    if host in LOOPBACK and port in MOCK_PORTS:
        return
    REFUSED.append((str(host), port))
    raise ConnectionRefusedError("offline test: not a mock endpoint")


def _check_socket(sock: socket.socket, address: Any) -> None:
    internet = sock.family in (socket.AF_INET, socket.AF_INET6)
    if internet and not getattr(_local, "pairing", False):
        _check(address[0], address[1])


def install() -> None:
    global _installed
    if _installed:
        return
    _installed = True

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    lookup, pair = socket.getaddrinfo, socket.socketpair

    def guarded_connect(sock, address):
        _check_socket(sock, address)
        return connect(sock, address)

    def guarded_connect_ex(sock, address):
        _check_socket(sock, address)
        return connect_ex(sock, address)

    def guarded_lookup(host, port, *args, **kwargs):
        if host is not None and host not in LOOPBACK:
            REFUSED.append((str(host), port))
            raise socket.gaierror("offline test: not a mock endpoint")
        return lookup(host, port, *args, **kwargs)

    def own_pair(*args, **kwargs):
        # on Windows the event loop wakes itself over a loopback connection
        _local.pairing = True
        try:
            return pair(*args, **kwargs)
        finally:
            _local.pairing = False

    setattr(socket.socket, "connect", guarded_connect)
    setattr(socket.socket, "connect_ex", guarded_connect_ex)
    setattr(socket, "getaddrinfo", guarded_lookup)
    setattr(socket, "socketpair", own_pair)

    for loop_class in (
        asyncio.selector_events.BaseSelectorEventLoop,
        asyncio.proactor_events.BaseProactorEventLoop,
    ):
        original = loop_class.sock_connect

        async def guarded_sock_connect(loop, sock, address, _original=original):
            _check_socket(sock, address)
            return await _original(loop, sock, address)

        setattr(loop_class, "sock_connect", guarded_sock_connect)
