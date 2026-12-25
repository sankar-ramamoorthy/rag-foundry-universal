"""Recording pass-through between the gate and the orchestrator.

Test equipment only: it keeps header values, the test passes included.
"""

import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        headers = {
            k: v
            for k, v in self.headers.items()
            if k.lower() not in ("host", "connection")
        }
        c = http.client.HTTPConnection("rag_orchestrator", 8000, timeout=60)
        c.request(self.command, self.path, body or None, headers)
        r = c.getresponse()
        raw = r.read()
        with LOCK, open("/data/tap.jsonl", "a") as f:
            f.write(
                json.dumps(
                    {
                        "t": time.time(),
                        "method": self.command,
                        "path": self.path,
                        "pass": self.headers.get("X-Foundry-Evidence-Pass"),
                        "agent": self.headers.get("User-Agent"),
                        "status": r.status,
                        "response": raw[:400].decode("utf-8", "replace"),
                    }
                )
                + "\n"
            )
        self.send_response(r.status)
        self.send_header(
            "Content-Type", r.getheader("Content-Type", "application/json")
        )
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
