"""#505: request, context and reply content stay out of the service's logs.

The app runs under uvicorn in a subprocess against a local mock provider whose
error replies echo the request and its credential headers, the way a real
provider or proxy can. Marker strings are then searched for in everything the
process wrote and in everything it replied. One run also sets every library
switch that dumps requests; the service must ignore them.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

SERVICE = Path(__file__).resolve().parents[2]

QUESTION = "MARKQUESTION7f3a"
CONTEXT = "MARKCONTEXT9b21"
REPLY = "MARKREPLY4c8e"
CHUNK = "MARKCHUNK51dd"
SECRET = "sk-test-MARKSECRET0123456789"
# No recognisable key format: only the configuration says these are secrets.
HEADER_SECRET = "MARKSECRETheader4417zz"
ENV_SECRET = "MARKSECRETenvvar9902qq"
DUMP_SWITCHES = {
    "LITELLM_LOG": "DEBUG",
    "OPENAI_LOG": "debug",
    "LITELLM_PRINT_STANDARD_LOGGING_PAYLOAD": "1",
}
CONTENT_MARKERS = (QUESTION, CONTEXT, REPLY, CHUNK)


class MockProvider(BaseHTTPRequestHandler):
    """Ollama, OpenAI-compatible and ingestion-service replies. A model name
    containing e<status> or "slow" selects the failure."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/v1/chunks/"):
            return self._send(200, {"chunks": [f"{CHUNK} some document text"]})
        # the native evidence route checks the version and the runner's window
        if self.path == "/api/version":
            return self._send(200, {"version": "0.32.1"})
        loaded = [
            {"name": f"{name}:latest", "context_length": 8192, "digest": "a" * 64}
            for name in ("probe", "e400")
        ]
        self._send(200, {"models": loaded})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.loads(raw or b"{}")
        if self.path == "/v1/summary":
            return self._send(200, {})
        if self.path == "/api/show":
            return self._send(200, {"model_info": {
                "tokenizer.ggml.model": "gpt2", "tokenizer.ggml.pre": "qwen2"}})
        if body.get("_debug_render_only"):
            return self._send(200, {
                "done": False,
                "_debug_info": {"rendered_template": body["prompt"]}})
        model = str(body.get("model", ""))
        echo = (
            f"rejected request: {raw.decode()} {self.headers.get('authorization')}"
            f" {self.headers.get('x-gateway-token')}"
        )
        for status in (400, 500):
            if f"e{status}" in model:
                return self._send(status, {"error": {"message": echo}})
        if "slow" in model:
            time.sleep(2.5)
        if self.path.endswith("/api/generate"):
            return self._send(200, {
                "model": model, "created_at": "2026-01-01T00:00:00Z",
                "response": f"{REPLY} answer", "done": True,
                "prompt_eval_count": 5, "eval_count": 2,
            })
        self._send(200, {
            "id": "c1", "object": "chat.completion", "created": 1, "model": model,
            "service_tier": "default",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": f"{REPLY} answer"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        })

    def _send(self, status, data):
        payload = json.dumps(data).encode()
        try:
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionError):
            pass  # the timeout case: the caller already left


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _drive(client: httpx.Client) -> dict:
    """Every path the acceptance criteria name; returns the responses."""
    ask = {"context": CONTEXT, "query": QUESTION}
    no_fallback = {**ask, "settings": {"allow_fallback": False}}
    short = {**ask, "settings": {"timeout_seconds": 1, "allow_fallback": False}}
    calls = {
        "ollama ok": ("box/probe", ask, {}),
        "compatible ok": ("compat/probe", ask, {}),
        "ollama 400": ("box/e400", no_fallback, {}),
        "compatible 400": ("compat/e400", no_fallback, {}),
        "compatible 500": ("compat/e500", no_fallback, {}),
        "ollama timeout": ("box/slow", short, {}),
        "fallback": ("primary", ask, {}),
        "all failed": ("doomed", ask, {}),
        "captured": ("compat/probe", ask, {"X-LLM-Capture": "true"}),
        "captured error": ("compat/e400", no_fallback, {"X-LLM-Capture": "true"}),
        "env key 400": ("envkey", no_fallback, {}),
    }
    responses = {
        name: client.post(
            "/generate", params={"model": model}, json=payload, headers=headers
        )
        for name, (model, payload, headers) in calls.items()
    }
    # Product Ask with Ollama evidence passages takes the native route.
    capacity = {"X-RAG-Capacity": "compatibility", "X-RAG-Output-Reserve": "256"}
    native = {**ask, "evidence_passages": [CONTEXT]}
    for name, model in (("native ok", "box/probe"), ("native 400", "box/e400")):
        responses[name] = client.post(
            "/generate", params={"model": model}, json=native, headers=capacity
        )
    responses["summarize"] = client.post(f"/v1/summarize/{uuid4()}")
    responses["summarize error"] = client.post(
        f"/v1/summarize/{uuid4()}", params={"model": "compat/e400"}
    )
    return responses


@pytest.fixture(scope="module", params=["INFO", "DEBUG", "DUMP-SWITCHES"])
def run(request, tmp_path_factory):
    """One server run per application log level, and one with every library
    dump switch set."""
    dumping = request.param == "DUMP-SWITCHES"
    work = tmp_path_factory.mktemp(f"logs-{request.param}")
    mock = ThreadingHTTPServer(("127.0.0.1", 0), MockProvider)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{mock.server_port}"

    (work / "models.yaml").write_text(
        f"""
models:
  summarize:
    model: ollama/probe
    api_base: {base}
  primary:
    model: ollama/e500
    api_base: {base}
  backup:
    model: ollama/probe2
    api_base: {base}
  doomed:
    model: ollama/e400
    api_base: {base}
  envkey:
    model: openai/e400env
    api_base: {base}/v1
endpoints:
  box:
    provider: ollama
    api_base: {base}
  compat:
    provider: openai
    api_base: {base}/v1
    api_key: {SECRET}
    extra_headers:
      X-Gateway-Token: {HEADER_SECRET}
fallbacks:
  primary: [backup]
""",
        encoding="utf-8",
    )
    env = {
        k: v for k, v in os.environ.items()
        if k not in (*DUMP_SWITCHES, "LLM_PROVIDER_CAPTURE_DIR")
    }
    if dumping:
        env.update(DUMP_SWITCHES)
    env.update(
        PYTHONPATH=os.pathsep.join([str(SERVICE), str(SERVICE.parent)]),
        PYTHONUNBUFFERED="1",
        PYTHONIOENCODING="utf-8",
        LOG_LEVEL="DEBUG" if dumping else request.param,
        OPENAI_API_KEY=ENV_SECRET,
        LITELLM_MODE="PRODUCTION",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        MODELS_CONFIG_PATH=str(work / "models.yaml"),
        MODEL_POLICY_PATH=str(work / "policy.json"),
        OLLAMA_BASE_URL=base,
        RETRY_BACKOFF_BASE_SECONDS="0.01",
        LLM_PROVIDER_CAPTURE_RUNTIME_DIR=str(work / "capture"),
    )
    port = _free_port()
    log_path = work / "service.log"
    with open(log_path, "wb") as log:
        server = subprocess.Popen(
            [sys.executable, str(SERVICE / "tests" / "log_privacy_server.py"),
             str(port), base],
            cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False
            ) as client:
                deadline = time.monotonic() + 90
                while True:
                    try:
                        client.get("/health").raise_for_status()
                        break
                    except httpx.TransportError:
                        if server.poll() is not None or time.monotonic() > deadline:
                            pytest.fail(log_path.read_text("utf-8", "replace"))
                        time.sleep(0.3)
                responses = _drive(client)
            time.sleep(1.5)  # capture records are written in the background
        finally:
            server.terminate()
            server.wait(timeout=20)
            mock.shutdown()
            mock.server_close()

    captures = "".join(
        p.read_text("utf-8") for p in (work / "capture").rglob("*.json")
    )
    return {
        "dumping": dumping,
        "log": log_path.read_text("utf-8", "replace"),
        "responses": responses,
        "captures": captures,
    }


def _lines_with(log: str, marker: str) -> list[str]:
    return [line[:200] for line in log.splitlines() if marker in line]


def test_every_scenario_ran_as_intended(run):
    statuses = {name: r.status_code for name, r in run["responses"].items()}

    assert statuses == {
        "ollama ok": 200, "compatible ok": 200, "ollama 400": 503,
        "compatible 400": 503, "compatible 500": 503, "ollama timeout": 503,
        "fallback": 200, "all failed": 503, "captured": 200,
        "captured error": 503, "summarize": 200, "summarize error": 500,
        "native ok": 200, "native 400": 503, "env key 400": 503,
    }, run["responses"]["native ok"].text
    assert run["responses"]["fallback"].json()["fallback_from"] == "ollama/e500"
    native = run["responses"]["native ok"].json()
    assert native["effective"]["route"] == "ollama_native"


@pytest.mark.parametrize("marker", CONTENT_MARKERS)
def test_content_never_reaches_the_logs(run, marker):
    assert _lines_with(run["log"], marker) == []


def test_credentials_never_reach_the_logs(run):
    assert _lines_with(run["log"], "MARKSECRET") == []


def test_credentials_never_reach_the_caller(run):
    """A provider that echoes a credential must not hand it back to callers."""
    leaked = [n for n, r in run["responses"].items() if "MARKSECRET" in r.text]

    assert leaked == []


def test_ignored_dump_switches_are_reported(run):
    reported = [name for name in DUMP_SWITCHES if f"{name} is ignored" in run["log"]]

    assert reported == (list(DUMP_SWITCHES) if run["dumping"] else [])


def test_failures_are_still_diagnosable(run):
    log = run["log"]

    for expected in ("ollama/e400", "openai/e500", "BadRequestError",
                     "InternalServerError", "status=400", "status=500"):
        assert expected in log, expected


def test_opt_in_capture_still_records_content_without_the_secret(run):
    assert QUESTION in run["captures"] and CONTEXT in run["captures"]
    assert REPLY in run["captures"]
    assert "MARKSECRET" not in run["captures"]


def test_responses_are_unchanged(run):
    ok = run["responses"]["ollama ok"].json()
    assert ok["response"] == f"{REPLY} answer"
    assert ok["usage"]["total_tokens"] == 7

    failed = run["responses"]["compatible 400"].json()
    assert failed["attempted_models"] == ["openai/e400"]
    # The caller still gets the provider's own message, minus the credentials.
    assert "rejected request" in failed["error"]
    assert "<redacted>" in failed["error"]


def test_importing_the_app_does_not_configure_logging(tmp_path):
    """Logging is set up when the service starts, not by import side effects."""
    code = (
        "import logging\n"
        "import src.api.v1.main\n"
        "root = logging.getLogger()\n"
        "print(len(root.handlers), root.level == logging.WARNING)\n"
    )
    env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join([str(SERVICE), str(SERVICE.parent)]),
        LITELLM_MODE="PRODUCTION",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
    )

    result = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, env=env,
        capture_output=True, text=True, timeout=120,
    )

    assert result.stdout.split() == ["0", "True"], result.stdout + result.stderr
