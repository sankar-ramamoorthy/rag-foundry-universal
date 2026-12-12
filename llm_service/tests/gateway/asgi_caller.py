"""A caller that talks to the ASGI app directly, so a test decides exactly when the
request body arrives and when the caller goes away (spec 022, slice 6).

``TestClient`` cannot disconnect mid-call. This driver feeds ``receive`` from a queue
and records everything the app ``send``s.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

from tests.gateway.conftest import CALLER_TOKEN

URL = "/v1/chat/completions"


def scope(body: bytes, pin: str, extra: Optional[List[tuple]] = None) -> Dict[str, Any]:
    headers = [
        (b"host", b"testserver"),
        (b"authorization", f"Bearer {CALLER_TOKEN}".encode()),
        (b"x-foundry-pin", pin.encode()),
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    headers += extra or []
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "path": URL,
        "raw_path": URL.encode(),
        "query_string": b"",
        "headers": headers,
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
        "scheme": "http",
    }


class Caller:
    """One call. ``start`` runs the app as a task; the test then pushes messages."""

    def __init__(
        self, app, pin: str, payload: Optional[Dict[str, Any]] = None, extra=None
    ):
        payload = payload or {"messages": [{"role": "user", "content": "hello"}]}
        self.body = json.dumps(payload).encode()
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: List[Dict[str, Any]] = []
        self._app = app
        self._scope = scope(self.body, pin, extra)
        self.task: Optional[asyncio.Task] = None

    async def receive(self) -> Dict[str, Any]:
        return await self.inbox.get()

    async def send(self, message: Dict[str, Any]) -> None:
        self.sent.append(message)

    def start(self, *, disconnect_at_once: bool = False) -> None:
        self.inbox.put_nowait(
            {"type": "http.request", "body": self.body, "more_body": False}
        )
        if disconnect_at_once:
            self.disconnect()
        self.task = asyncio.get_running_loop().create_task(
            self._app(self._scope, self.receive, self.send)
        )

    def disconnect(self) -> None:
        self.inbox.put_nowait({"type": "http.disconnect"})

    def cancel(self) -> None:
        """Cancel the handler's task, as something other than the caller would."""
        assert self.task is not None
        self.task.cancel()

    async def finished(self, within: float = 5.0) -> None:
        assert self.task is not None
        await asyncio.wait_for(asyncio.shield(self.task), within)

    @property
    def status(self) -> Optional[int]:
        for message in self.sent:
            if message["type"] == "http.response.start":
                return message["status"]
        return None

    @property
    def reply(self) -> Dict[str, Any]:
        raw = b"".join(
            m.get("body", b"") for m in self.sent if m["type"] == "http.response.body"
        )
        return json.loads(raw) if raw else {}


async def until(condition, within: float = 5.0, step: float = 0.01) -> None:
    """Wait for a barrier; the failure message is the test's, not a hang."""
    loop = asyncio.get_running_loop()
    end = loop.time() + within
    while not condition():
        assert loop.time() < end, "barrier not reached"
        await asyncio.sleep(step)
