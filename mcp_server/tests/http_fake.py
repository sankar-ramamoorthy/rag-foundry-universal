"""The fake Foundry behind a real local HTTP socket (127.0.0.1, an ephemeral port).

For tests that must exercise the real HTTP client and the real stdio server process
instead of ``httpx.MockTransport``. Nothing outside the machine is contacted.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from fake_foundry import FakeFoundry


def _handler_for(fake: FakeFoundry) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            host = self.headers.get("Host", "127.0.0.1")
            response = fake.serve(httpx.Request("GET", f"http://{host}{self.path}"))
            body = response.content
            self.send_response(response.status_code)
            for name, value in response.headers.items():
                if name.lower() not in {"content-length", "transfer-encoding"}:
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - quiet
            pass

    return Handler


@contextmanager
def serve_over_http(fake: FakeFoundry) -> Iterator[str]:
    """Yield the origin (``http://127.0.0.1:PORT``) of a running fake."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(fake))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
