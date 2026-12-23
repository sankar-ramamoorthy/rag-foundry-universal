"""The real adapter process, speaking raw JSON-RPC over stdio, against the fake
Foundry on a real local HTTP socket.

This measures what actually crosses the pipe, byte for byte, so the size budget is
tested against the wire and not against the adapter's own idea of its output
(review of PR #574, finding 1).
"""

import json
import queue
import subprocess
import sys
import threading

import pytest
from http_fake import serve_over_http
from mcp.types import CallToolResult

from fake_foundry import GEN_ID, REPO_ID, FakeFile, FakeFoundry, approval_data
from foundry_mcp.budget import TOTAL_BUDGET, wire_size

pytestmark = pytest.mark.integration

ARGS = {"repo_id": REPO_ID, "generation_id": GEN_ID}


class Rpc:
    """A minimal line-delimited JSON-RPC client over a child process."""

    fake: FakeFoundry

    def __init__(self, proc: subprocess.Popen[bytes]) -> None:
        self.proc = proc
        self.lines: queue.Queue[bytes] = queue.Queue()
        self.next_id = 1
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in iter(self.proc.stdout.readline, b""):
            self.lines.put(line)

    def send(self, message: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def request(
        self, method: str, params: dict, rid: int | str | None = None
    ) -> tuple[bytes, dict]:
        if rid is None:
            rid = self.next_id
            self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            raw = self.lines.get(timeout=30)
            message = json.loads(raw)
            if message.get("id") == rid:
                return raw, message


@pytest.fixture
def rpc(tmp_path):
    fake = FakeFoundry()
    with serve_over_http(fake) as origin:
        approval = tmp_path / "approval.json"
        approval.write_text(
            json.dumps(approval_data(foundry_origin=origin)), encoding="utf-8"
        )
        proc = subprocess.Popen(
            [sys.executable, "-m", "foundry_mcp", "--approval", str(approval)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        client = Rpc(proc)
        client.fake = fake
        client.request(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "wire-test", "version": "0"},
            },
        )
        client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        try:
            yield client
        finally:
            assert proc.stdin is not None
            proc.stdin.close()
            proc.wait(timeout=15)


def call(
    rpc: Rpc, name: str, args: dict, rid: int | str | None = None
) -> tuple[bytes, dict]:
    return rpc.request("tools/call", {"name": name, "arguments": args}, rid)


def escape_heavy(lines: int, quotes_per_line: int) -> FakeFile:
    return FakeFile("".join('"' * quotes_per_line + "\n" for _ in range(lines)))


def test_an_accepted_escape_heavy_read_is_within_budget_on_the_wire(rpc):
    rpc.fake.files["q.py"] = escape_heavy(200, 30)
    raw, message = call(
        rpc, "read_source", {**ARGS, "path": "q.py", "start_line": 1, "end_line": 200}
    )
    result = message["result"]
    assert result["isError"] is False
    assert len(raw) <= TOTAL_BUDGET
    # the adapter's measure is the real size, never below it
    measured = wire_size(CallToolResult.model_validate(result))
    # slack: the measure uses a 19-digit worst-case request id
    assert len(raw) <= measured <= len(raw) + 64, (len(raw), measured)


def test_an_escape_heavy_read_that_would_exceed_the_wire_limit_is_refused(rpc):
    """The case from the review: each form alone looks small, the response as sent is
    over 64 KiB (the review measured 73,023 bytes). It must be refused, with numbers,
    and what is sent in place of it must be small."""
    rpc.fake.files["q.py"] = escape_heavy(200, 60)
    raw, message = call(
        rpc, "read_source", {**ARGS, "path": "q.py", "start_line": 1, "end_line": 200}
    )
    result = message["result"]
    assert result["isError"] is True
    details = result["structuredContent"]["details"]
    assert details["budget"] == "total"
    assert details["measured_bytes"] > TOTAL_BUDGET
    assert len(raw) < 4096  # the refusal itself is small
    assert "text" not in result["structuredContent"]  # nothing clipped, nothing leaked
    # asking for less works and fits on the wire
    raw2, message2 = call(
        rpc, "read_source", {**ARGS, "path": "q.py", "start_line": 1, "end_line": 100}
    )
    assert message2["result"]["isError"] is False and len(raw2) <= TOTAL_BUDGET


def test_real_http_end_to_end_all_five_tools(rpc):
    """A real client over a real socket: every tool answers, and Foundry saw only the
    five GET routes."""
    _, opened = call(rpc, "open_repository", {})
    assert opened["result"]["structuredContent"]["still_current"] is True
    for name, args in [
        ("orient_repository", {}),
        ("find_files", {"glob": "httpx/**/*.py"}),
        ("list_declarations", {"path": "httpx/_client.py"}),
        ("read_source", {"path": "README.md"}),
    ]:
        _, message = call(rpc, name, {**ARGS, **args})
        assert message["result"]["isError"] is False, (name, message)
    routes = {r.path.rsplit("/", 1)[-1] for r in rpc.fake.requests}
    assert routes == {"readiness", "orient", "files", "declarations", "source"}
    assert {r.method for r in rpc.fake.requests} == {"GET"}


QUOTE_LINE = 100


def quote_file(quotes: int) -> FakeFile:
    full, rest = divmod(quotes, QUOTE_LINE)
    lines = ['"' * QUOTE_LINE] * full + (['"' * rest] if rest else [])
    return FakeFile("".join(line + "\n" for line in lines))


def largest_accepted(rpc: Rpc, request_id) -> int:
    """Calibrate over the real process: the most quotes a read may hold and be
    accepted for this request id."""
    low, high = 0, 11_000
    while low < high:
        mid = (low + high + 1) // 2
        rpc.fake.files["q.py"] = quote_file(mid)
        _, message = call(
            rpc,
            "read_source",
            {**ARGS, "path": "q.py", "start_line": 1, "end_line": 200},
            request_id,
        )
        if message["result"]["isError"]:
            high = mid - 1
        else:
            low = mid
    return low


def read_quotes(rpc: Rpc, request_id) -> tuple[bytes, dict]:
    return call(
        rpc,
        "read_source",
        {**ARGS, "path": "q.py", "start_line": 1, "end_line": 200},
        request_id,
    )


@pytest.mark.parametrize("request_id", [7, "5", "x" * 64, "r" * 5000])
def test_the_request_id_never_pushes_an_accepted_response_over_the_limit(
    rpc, request_id
):
    """Regression (review of PR #574, second pass): with the file sized to the limit for
    each id, every accepted response is within 64 KiB as actually sent, and the
    adapter's measure is the real size plus only a few bytes of slack."""
    n = largest_accepted(rpc, request_id)
    assert n > 0
    rpc.fake.files["q.py"] = quote_file(n)
    raw, message = read_quotes(rpc, request_id)
    result = message["result"]
    assert result["isError"] is False
    assert len(raw) <= TOTAL_BUDGET, len(raw)
    measured = wire_size(CallToolResult.model_validate(result), request_id)
    assert len(raw) <= measured <= len(raw) + 40, (len(raw), measured)
    # one more quote line's worth is refused, with the measured size over the limit
    rpc.fake.files["q.py"] = quote_file(n + QUOTE_LINE)
    raw2, message2 = read_quotes(rpc, request_id)
    assert message2["result"]["isError"] is True
    assert message2["result"]["structuredContent"]["details"]["budget"] == "total"


def test_the_review_case_a_long_string_id_where_a_small_id_still_fits(rpc):
    n = largest_accepted(rpc, 1)
    rpc.fake.files["q.py"] = quote_file(n)
    raw_small, small = read_quotes(rpc, 1)
    assert small["result"]["isError"] is False and len(raw_small) <= TOTAL_BUDGET
    raw_long, long_ = read_quotes(rpc, "x" * 64)
    # the same read with a 64-character string id would be over the limit on the wire,
    # so it must be refused rather than sent
    assert long_["result"]["isError"] is True
    assert len(raw_long) < 4096
