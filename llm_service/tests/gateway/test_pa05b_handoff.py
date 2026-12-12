"""The PA-05b caller's decision table, exercised against the real gateway with mocks
(spec 022, slice 6, task S6-4).

This is a reference model of what a runtime does with the evidence, written only to
show that the evidence the gateway gives is enough to decide, and that capture never
takes part in the decision. It is not PeriAgent's code and attests nothing about it.
"""

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pytest

from src.api.v1.main import app
from tests.gateway import capture_matrix as matrix
from tests.gateway.asgi_caller import Caller
from tests.gateway.test_capture import CAPTURE_DIR, cap  # noqa: F401  (a fixture)

RELEASE = "release_reservation"
RETAIN = "retain_reservation"
RECONCILE = "reconcile_from_authoritative_usage"


@dataclass
class Evidence:
    """What the caller itself knows. ``reply`` is None when it got no gateway reply:
    a local timeout, a cancellation, a dropped connection."""

    reply: Optional[Dict[str, Any]]


def decide(evidence: Evidence) -> str:
    """The table. Capture is not an input, by construction."""
    if evidence.reply is None:
        return RETAIN  # possibly_sent: a closed socket proves nothing about cost
    foundry = evidence.reply.get("foundry") or {}
    attempt = foundry.get("provider_attempt")
    if attempt == "not_sent":
        return RELEASE
    if attempt == "response_received":
        usage = foundry.get("usage") or {}
        return RECONCILE if usage.get("source") == "provider" else RETAIN
    return RETAIN  # possibly_sent, or anything not understood


def run_turns(replies: List[Optional[Dict[str, Any]]], cancel_after: Optional[int]):
    """A runtime loop: it executes the tool calls a reply asks for, unless the run
    was cancelled, in which case a late reply is discarded and nothing more is sent."""
    executed, sent = [], 0
    for index, reply in enumerate(replies):
        cancelled = cancel_after is not None and index >= cancel_after
        if cancelled:
            break  # no further turn is scheduled
        sent += 1
        if reply is None:
            break
        calls = reply["choices"][0]["message"].get("tool_calls") or []
        executed += [c["function"]["name"] for c in calls]
    return sent, executed


def test_pre_send_refusal_releases_the_reservation(run, served, cap):  # noqa: F811
    async def go(s):
        caller = Caller(app, "not-a-pin", matrix.HELLO)
        caller.start()
        await caller.finished()
        return caller

    refused = run(go)
    assert refused.reply["foundry"]["provider_attempt"] == "not_sent"
    assert decide(Evidence(refused.reply)) == RELEASE
    assert served.provider.requests == []


def test_a_refused_connection_releases_the_reservation(run, served, cap):  # noqa: F811
    response = run(lambda s: matrix.run(s, "openai", "refused", cap))
    assert response.reply["foundry"]["provider_attempt"] == "not_sent"
    assert decide(Evidence(response.reply)) == RELEASE


def test_an_ambiguous_disconnect_retains_the_reservation(run, served, cap):  # noqa: F811
    response = run(lambda s: matrix.run(s, "openai", "cancelled", cap))
    assert len(response.requests) == 1  # the provider did receive it
    # The caller left, so it has no reply; its own evidence is "no reply".
    assert decide(Evidence(None)) == RETAIN
    # The gateway knows more (possibly_sent) but the departed caller never sees it.
    assert response.reply["foundry"]["provider_attempt"] == "possibly_sent"


def test_a_provider_error_is_a_response_but_not_zero_cost(run, served, cap):  # noqa: F811
    response = run(lambda s: matrix.run(s, "openai", "500", cap))
    assert response.reply["foundry"]["provider_attempt"] == "response_received"
    assert response.reply["foundry"]["provider_status"] == 500
    assert decide(Evidence(response.reply)) == RETAIN  # usage unknown


def test_native_ollama_usage_is_unknown_even_with_both_counts(run, served, cap):  # noqa: F811
    response = run(lambda s: matrix.run(s, "ollama", "success", cap))
    usage = response.reply["foundry"]["usage"]
    assert usage["source"] == "unknown"  # the Slice 4 rule stands
    assert (usage["input_tokens"], usage["output_tokens"]) == (11, 7)
    assert "usage" not in response.reply  # never a top-level usage
    assert decide(Evidence(response.reply)) == RETAIN


def test_authoritative_usage_reconciles(run, served, cap):  # noqa: F811
    response = run(lambda s: matrix.run(s, "openai", "success", cap))
    assert response.reply["foundry"]["usage"]["source"] == "provider"
    assert decide(Evidence(response.reply)) == RECONCILE


@pytest.mark.parametrize("scenario", ["success", "500", "cancelled", "refused"])
def test_capture_never_decides_accounting(run, served, cap, scenario):  # noqa: F811
    """The decision is the same with capture off, on, failing or stalled."""

    async def go(s):
        off = await matrix.run(s, "openai", scenario, cap)
        cap.monkeypatch.setenv(CAPTURE_DIR, str(cap.global_dir / "file-not-dir"))
        (cap.global_dir).mkdir(parents=True, exist_ok=True)
        (cap.global_dir / "file-not-dir").write_text("capture storage is broken")
        broken = await matrix.run(s, "openai", scenario, cap)
        return off, broken

    off, broken = run(go)
    seen = lambda r: None if scenario == "cancelled" else r.reply  # noqa: E731
    assert decide(Evidence(seen(off))) == decide(Evidence(seen(broken)))


def test_cancellation_prevents_the_next_turn_and_late_tool_execution():
    call = {"choices": [{"message": {"tool_calls": [{"function": {"name": "t"}}]}}]}
    sent, executed = run_turns([call, call, call], cancel_after=None)
    assert (sent, executed) == (3, ["t", "t", "t"])
    sent, executed = run_turns([call, call, call], cancel_after=1)
    assert (sent, executed) == (1, ["t"])  # the late reply's tool call is not run
    sent, executed = run_turns([call, call], cancel_after=0)
    assert (sent, executed) == (0, [])


def test_a_missing_reply_retains_and_nothing_is_retried(run, served, cap):  # noqa: F811
    served.provider.reply_with({"close": True})  # hang-up after the request

    async def go(s):
        caller = Caller(app, s.pin(cap.aliases["openai"]), matrix.HELLO)
        caller.start()
        await caller.finished(within=5)
        await asyncio.sleep(0.1)
        return caller

    caller = run(go)
    assert len(served.provider.requests) == 1  # no retry, no fallback
    assert caller.reply["foundry"]["provider_attempt"] == "possibly_sent"
    assert decide(Evidence(None)) == RETAIN
    assert json.dumps(caller.reply)  # and a caller that gets this reply also retains
    assert decide(Evidence(caller.reply)) == RETAIN
