"""A mock upstream for the investigation gate tests (runs inside a container).

It plays the orchestrator, the model gateway or the investigation runtime. It
records every request it receives as one JSON line on stdout, so a test can ask
exactly what reached the upstream (and how many times). Behaviour is chosen per
request by the `X-Mock-Mode` header, which the gate passes through unchanged:

  (none)           200 JSON echo
  slow:<seconds>   wait, noticing a client that has gone away, then answer
  reset            close the connection without answering
  status:<code>    answer with that status
  big:<bytes>      answer with that many bytes
  trickle:<n>:<s>  answer in n chunks, one every s seconds

If MOCK_CAPABILITIES is set it is the body of `GET /v1/capabilities`.

If MOCK_TOKEN is set the mock behaves like an authenticated service: a request
without `Authorization: Bearer <MOCK_TOKEN>` gets 401 (the gate never supplies
or replaces a credential, so this is what a missing one looks like). Everything
here is synthetic. Standard library only.
"""

import hashlib
import json
import os
import select
import socket
import sys
import time
from typing import Any
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = os.environ.get("MOCK_NAME", "mock")
PORT = int(os.environ.get("MOCK_PORT", "8000"))
TOKEN = os.environ.get("MOCK_TOKEN", "")
SOURCE_CANARY = os.environ.get("MOCK_BODY_CANARY", "")
CAPABILITIES = os.environ.get("MOCK_CAPABILITIES", "")


def emit(**event):
    print(json.dumps({"mock": NAME, **event}), flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    # Connection-level evidence (#543). These events are extra: tests count only
    # `request`, `done` and `client_closed`. They carry the peer address and a
    # clock reading, never a header or a body.
    def setup(self):
        super().setup()
        emit(
            ev="accepted",
            peer=f"{self.client_address[0]}:{self.client_address[1]}",
            t=round(time.time(), 4),
        )

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except Exception as exc:
            emit(ev="error", kind=type(exc).__name__, t=round(time.time(), 4))
            raise
        else:
            if not self.raw_requestline:
                emit(ev="no_request", t=round(time.time(), 4))

    def finish(self):
        emit(ev="finished", t=round(time.time(), 4))
        super().finish()

    def _closed(self):
        """True once the peer has closed its side."""
        readable, _, _ = select.select([self.connection], [], [], 0)
        if not readable:
            return False
        try:
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def _send(self, status, body, content_type="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        emit(
            ev="request",
            method=self.command,
            target=self.path,
            headers=headers,
            body_len=len(body),
            body_sha=hashlib.sha256(body).hexdigest(),
        )
        mode = headers.get("x-mock-mode", "")
        if TOKEN and headers.get("authorization") != f"Bearer {TOKEN}":
            return self._send(401, b'{"error":"unauthorized"}')
        if mode == "reset":
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if mode.startswith("slow:") and self._wait(float(mode.split(":")[1])):
            return
        if mode.startswith("status:"):
            return self._send(int(mode.split(":")[1]), b'{"error":"forced"}')
        if mode.startswith("big:"):
            return self._big(int(mode.split(":")[1]))
        if mode.startswith("trickle:"):
            _, count, interval = mode.split(":")
            return self._trickle(int(count), float(interval))

        if CAPABILITIES and self.path == "/v1/capabilities":
            return self._send(200, CAPABILITIES.encode())

        payload = {"mock": NAME, "target": self.path, "method": self.command}
        if SOURCE_CANARY:
            payload["source"] = f"def secret():\n    return '{SOURCE_CANARY}'\n"
        self._send(200, json.dumps(payload).encode())
        emit(ev="done", target=self.path)

    def _wait(self, seconds):
        """Wait, noticing a caller that has gone away. True if it did."""
        end = time.time() + seconds
        while time.time() < end:
            if self._closed():
                emit(ev="client_closed", target=self.path)
                self.close_connection = True
                return True
            time.sleep(0.05)
        return False

    def _big(self, size):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        chunk = b"b" * 65536
        sent = 0
        while sent < size:
            piece = chunk[: min(len(chunk), size - sent)]
            self.wfile.write(piece)
            sent += len(piece)

    def _trickle(self, count, interval):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(count))
        self.end_headers()
        for _ in range(count):
            self.wfile.write(b"t")
            self.wfile.flush()
            time.sleep(interval)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = handle_any
    do_HEAD = handle_any


if __name__ == "__main__":
    # Bind first: `listening` means the port accepts connections (#543).
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    emit(ev="listening", port=PORT, t=round(time.time(), 4))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
