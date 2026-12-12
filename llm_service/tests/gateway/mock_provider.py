"""A scripted OpenAI-compatible provider on the loopback interface.

It records every request it receives and answers from a script, so a test can say
exactly how many requests reached the provider and what they carried. It speaks
plain HTTP on an ephemeral port of 127.0.0.1; the per-test network guard allows
that one address and refuses every other connection.

A step is a dictionary. Keys: ``status`` (default 200), ``json`` or ``body``,
``headers``, ``gzip`` (compress the body), ``encoding`` (the Content-Encoding to
claim), ``delay`` (wait before the status line), ``trickle`` (a list of
``(bytes, seconds)`` sent after the headers), ``close`` (hang up after reading the
request), ``hang`` (read the request, then say nothing until the client goes),
``redirect`` (a 307 to another path on this server), ``no_length`` (leave out
Content-Length, so the body ends when the connection does) and ``raw`` (write
these bytes to the socket as they are, then hang up).
"""

from __future__ import annotations

import gzip
import json
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

Step = Dict[str, Any]


def completion(
    content: Optional[str] = "synthetic answer",
    *,
    tool_calls: Optional[List[Dict[str, Any]]] = None,
    finish: Optional[str] = "stop",
    usage: Optional[Dict[str, Any]] = None,
    message_extra: Optional[Dict[str, Any]] = None,
    drop_usage: bool = False,
    drop_finish: bool = False,
) -> Dict[str, Any]:
    """An OpenAI-style chat completion body."""
    message: Dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    message.update(message_extra or {})
    choice: Dict[str, Any] = {"index": 0, "message": message}
    if not drop_finish:
        choice["finish_reason"] = finish
    body: Dict[str, Any] = {
        "id": "provider-id-1",
        "object": "chat.completion",
        "created": 0,
        "model": "mock-model",
        "choices": [choice],
    }
    if not drop_usage:
        body["usage"] = (
            usage
            if usage is not None
            else {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
        )
    return body


def tool_call(name: str = "read_file", arguments: str = '{"path":"a"}', ident="call_1"):
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


class MockProvider(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.requests: List[Dict[str, Any]] = []
        self.script: List[Step] = []
        self.default: Step = {"json": completion()}
        self.client_gone = threading.Event()
        self.release = threading.Event()
        self._lock = threading.Lock()

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def reply_with(self, *steps: Step) -> None:
        """The next replies, in order; the last one repeats."""
        self.script = list(steps)

    def next_step(self) -> Step:
        with self._lock:
            if len(self.script) > 1:
                return self.script.pop(0)
            return self.script[0] if self.script else self.default

    def bodies(self) -> List[Any]:
        return [r["json"] for r in self.requests]

    def stop(self) -> None:
        self.release.set()
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: MockProvider  # pyright: ignore[reportIncompatibleVariableOverride]
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002 - the base class's name
        pass

    def _record(self) -> None:
        length = int(self.headers.get("content-length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        self.server.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "header_names": list(self.headers.keys()),
                "raw": raw,
                "json": parsed,
            }
        )

    def do_GET(self):
        self._record()
        self._send(404, b"{}")

    def do_POST(self):
        self._record()
        step = self.server.next_step()
        if step.get("close"):
            self._hang_up()
        elif "raw" in step:
            self._write_raw(step["raw"])
        elif step.get("hang"):
            self._wait_for_the_client_to_go()
        elif not self.server.release.wait(step.get("delay", 0)):
            self._answer(step)

    def _hang_up(self):
        self.close_connection = True
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _write_raw(self, data):
        try:
            self.connection.sendall(data)
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.close_connection = True

    def _wait_for_the_client_to_go(self):
        while not self.server.release.is_set():
            readable, _, _ = select.select([self.connection], [], [], 0.05)
            if readable:
                try:
                    gone = not self.connection.recv(1, socket.MSG_PEEK)
                except OSError:
                    gone = True
                if gone:
                    self.server.client_gone.set()
                    break
        self.close_connection = True

    def _pause(self, seconds):
        """Wait, but stop early when the server is released or the client has gone
        (which is recorded in ``client_gone``). True means stop sending."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.server.release.is_set():
                return True
            readable, _, _ = select.select([self.connection], [], [], 0.05)
            if readable:
                try:
                    gone = not self.connection.recv(1, socket.MSG_PEEK)
                except OSError:
                    gone = True
                if gone:
                    self.server.client_gone.set()
                    self.close_connection = True
                    return True
        return False

    def _answer(self, step):
        if step.get("redirect"):
            return self._send(307, b"", {"Location": step["redirect"]})
        payload = step.get("body")
        if payload is None:
            payload = json.dumps(step.get("json", {"error": "synthetic"})).encode()
        headers = dict(step.get("headers", {}))
        if step.get("gzip"):
            payload = gzip.compress(payload)
            headers["Content-Encoding"] = "gzip"
        if step.get("encoding"):
            headers["Content-Encoding"] = step["encoding"]
        self._send(
            step.get("status", 200),
            payload,
            headers,
            step.get("trickle"),
            length=not step.get("no_length"),
        )

    def _send(self, status, payload, headers=None, trickle=None, length=True):
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            extra = sum(len(chunk) for chunk, _ in (trickle or []))
            if length:
                self.send_header("Content-Length", str(len(payload) + extra))
            else:
                self.send_header("Connection", "close")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(payload)
            self.wfile.flush()
            for chunk, wait in trickle or []:
                if self._pause(wait):
                    return
                self.wfile.write(chunk)
                self.wfile.flush()
            self.close_connection = True
        except OSError:
            self.close_connection = True
