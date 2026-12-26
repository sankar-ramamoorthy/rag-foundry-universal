"""One test per row of the FR-050 table: the code, the upstream code, the next
step, and nothing unapproved (spec 031 FR-050, FR-054, SC-U6)."""

from __future__ import annotations

import json

import httpx
import pytest
from store_helpers import write_raw
from store_runtime import GEN_B, arguments, entry

from fake_foundry import NEW_GEN_ID
from helpers import failed

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def refusal(runtime, tool="read_source", code="", upstream=None, step=""):
    async with runtime.session() as client:
        body = failed(await client.call_tool(tool, arguments(tool)))
    assert (body["code"], body["upstream_code"]) == (code, upstream), body
    assert step in body["recovery"], body["recovery"]
    dumped = json.dumps(body)
    assert NEW_GEN_ID not in dumped and GEN_B not in dumped
    assert entry("a")["commit_sha"] not in dumped
    return body


async def test_no_approval_in_scope_says_to_approve(runtime):
    runtime.set(entry("b"))
    await refusal(runtime, code="denied", step="foundry-mcp approve <name>`")


async def test_missing_structure_says_to_widen(runtime):
    runtime.set(entry("a", capabilities=["content"]))
    body = await refusal(
        runtime, "find_symbols", code="denied", step="foundry-mcp approve a`"
    )
    assert body["message"].startswith("Structural metadata")


async def test_a_revoked_entry_says_to_approve_again(runtime):
    runtime.set(entry("a", state="revoked", revoked_at="2026-12-25T00:00:00Z"))
    await refusal(runtime, code="approval_revoked", step="approve it again")


async def test_an_unapproved_generation_says_to_open_and_renew(runtime):
    runtime.set(entry("a", generation_id=NEW_GEN_ID))
    await refusal(
        runtime, code="approval_superseded", step="still_current is false"
    )
    assert runtime.fake.requests == []


async def test_no_ready_generation_says_to_wait_or_revoke(runtime):
    runtime.set(entry("a"))
    runtime.fake.overrides["readiness"] = runtime.fake.error(
        503, "unavailable", details={"generation_status": "building"}
    )
    await refusal(
        runtime,
        "open_repository",
        code="upstream",
        upstream="unavailable",
        step="foundry-mcp revoke a`",
    )


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx.ConnectError("refused"), "transport_error"),
        (httpx.ReadTimeout("slow"), "timeout"),
    ],
    ids=["no connection", "no answer"],
)
async def test_no_answer_says_to_check_the_service(runtime, error, code):
    def raise_it(_request):
        raise error

    runtime.set(entry("a"))
    runtime.fake.overrides["source"] = raise_it
    step = "Foundry is running" if code == "transport_error" else "service"
    await refusal(runtime, code=code, step=step)


async def test_an_unusable_store_says_to_run_the_diagnostic(runtime):
    write_raw(runtime.path, "{")
    await refusal(runtime, code="approvals_invalid", step="foundry-mcp doctor")
