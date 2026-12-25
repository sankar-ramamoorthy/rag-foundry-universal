"""Mock Ollama: embeddings and chat. Test equipment; records every request."""

import collections
import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = "/data/model_requests.jsonl"
LOCK = threading.Lock()
RELEASE = set()


def vec(text):
    h = hashlib.sha256(text.encode()).digest()
    return [((h[i % 32] + i) % 97) / 97.0 + 0.001 for i in range(1024)]


STEPS = ("locate", "find_source", "read_source", "finish")
CALLS = collections.Counter()


def decide(prompt):
    """The next action of a run, by how many calls its question has made.

    The runtime reads ORIENT itself before the first call. So the script uses
    only the markers in the question and the actions offered to any model; it
    does not parse the runtime's prompt. The read it cites is the fourth thing
    the run holds (number 3), after ORIENT and the two searches.
    """
    nonce = re.search(r"T060\[([0-9a-f]+)\]", prompt).group(1)
    path = "app.py"
    with LOCK:
        step = STEPS[min(CALLS[nonce], len(STEPS) - 1)]
        CALLS[nonce] += 1
    if step == "locate":
        return step, {"query": path}
    if step == "find_source":
        return step, {"pattern": "*.py"}
    if step == "read_source":
        return step, {"path": path}
    return step, {
        "findings": [
            {
                "statement": "Mock finding about " + path,
                "citations": [{"read": 3, "start_line": 1, "end_line": 5}],
            }
        ]
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, body, status=200):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def record(self, body):
        with LOCK, open(LOG, "a") as f:
            f.write(
                json.dumps(
                    {
                        "t": time.time(),
                        "method": self.command,
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": body,
                    }
                )
                + "\n"
            )

    def do_GET(self):
        self.record(None)
        if self.path == "/api/tags":
            m = {
                "name": "mock-model:latest",
                "model": "mock-model:latest",
                "digest": "a" * 64,
                "size": 1,
                "details": {},
            }
            return self.send({"models": [m]})
        if self.path == "/api/ps":
            return self.send({"models": []})
        if self.path.startswith("/release/"):
            RELEASE.add(self.path.rsplit("/", 1)[1])
            return self.send({"ok": True})
        if self.path == "/api/version":
            return self.send({"version": "0.0.0-mock"})
        self.send({"error": "no"}, 404)

    def do_POST(self):
        body = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
        )
        self.record(body)
        if self.path == "/api/show":
            return self.send(
                {
                    "capabilities": ["completion", "tools"],
                    "model_info": {},
                    "details": {},
                    "parameters": "",
                }
            )
        if self.path == "/api/embed":
            items = (
                body["input"] if isinstance(body["input"], list) else [body["input"]]
            )
            if any("SLOWEMBED" in x for x in items):
                time.sleep(25)
            return self.send({"embeddings": [vec(x) for x in items]})
        if self.path == "/api/embeddings":
            return self.send({"embedding": vec(body.get("prompt", ""))})
        if self.path == "/api/chat":
            prompt = body["messages"][-1]["content"]
            name, args = decide(prompt)
            hold = re.search(r"hold=([a-z0-9]+)@([a-z_]+)", prompt)
            if hold and hold.group(2) == name:
                for _ in range(1200):
                    if hold.group(1) in RELEASE:
                        break
                    time.sleep(0.1)
            if body.get("tools"):
                msg = {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": name, "arguments": args}}],
                }
            else:
                action = {name: args} if name == "finish" else {"tool": name, **args}
                msg = {"role": "assistant", "content": json.dumps(action)}
            return self.send(
                {
                    "model": body["model"],
                    "message": msg,
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 100,
                    "eval_count": 10,
                }
            )
        self.send({"error": "no"}, 404)


ThreadingHTTPServer(("0.0.0.0", 11434), Handler).serve_forever()
