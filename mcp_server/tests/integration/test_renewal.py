"""After re-ingestion, an old snapshot is refused, never redirected (spec 031
FR-021, FR-023, FR-024, FR-050, FR-051, SC-S3)."""

from __future__ import annotations

import json

import httpx
import pytest
from store_runtime import EVIDENCE_TOOLS, PINS, arguments, entry

from fake_foundry import NEW_GEN_ID, REPO_ID
from helpers import failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

NEW_COMMIT = "b" * 40


def move_on(fake):
    fake.current_generation = NEW_GEN_ID
    fake.overrides["readiness"] = httpx.Response(
        200,
        json={
            "repo_id": REPO_ID,
            "generation_id": NEW_GEN_ID,
            "commit_sha": NEW_COMMIT,
            "status": "ready",
            "ingested_at": None,
            "is_incremental": False,
        },
    )


async def test_open_reports_it_and_names_the_renewal_command(runtime):
    runtime.set(entry("a"))
    move_on(runtime.fake)
    async with runtime.session() as client:
        body = ok(await client.call_tool("open_repository", {"alias": "a"}))
    assert body["still_current"] is False
    assert "foundry-mcp approve a`" in body["next_step"]
    assert body["pin"]["generation_id"] == PINS["a"]["generation_id"]
    dumped = json.dumps(body)
    assert NEW_GEN_ID not in dumped and NEW_COMMIT not in dumped


async def test_a_stale_read_says_to_open_again_not_to_restart(runtime):
    runtime.set(entry("a"))
    move_on(runtime.fake)
    async with runtime.session() as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "approval_superseded"
    assert "open_repository" in body["recovery"]
    assert "restart the adapter" not in body["recovery"]
    assert NEW_GEN_ID not in json.dumps(body)


@pytest.mark.parametrize("tool", EVIDENCE_TOOLS)
async def test_after_renewal_the_old_pair_is_refused_with_no_request(runtime, tool):
    runtime.set(entry("a"))
    async with runtime.session() as client:
        first = ok(await client.call_tool("open_repository", {"alias": "a"}))
        assert first["changed_since_first_open"] is False
        runtime.fake.current_generation = NEW_GEN_ID
        runtime.set(entry("a", generation_id=NEW_GEN_ID), revision=2)
        before = len(runtime.fake.requests)
        body = failed(await client.call_tool(tool, arguments(tool)))
        assert body["code"] == "approval_superseded"
        assert NEW_GEN_ID not in json.dumps(body)
        assert len(runtime.fake.requests) == before
        again = ok(await client.call_tool("open_repository", {"alias": "a"}))
        assert again["changed_since_first_open"] is True
        assert again["pin"]["generation_id"] == NEW_GEN_ID
        new = {**arguments(tool), "generation_id": NEW_GEN_ID}
        assert ok(await client.call_tool(tool, new))["pin"]["generation_id"] == (
            NEW_GEN_ID
        )


async def test_no_ready_generation_is_reported_at_open(runtime):
    runtime.set(entry("a"))
    runtime.fake.overrides["readiness"] = runtime.fake.error(
        503, "unavailable", details={"generation_status": "building"}
    )
    async with runtime.session() as client:
        body = failed(await client.call_tool("open_repository", {"alias": "a"}))
    assert body["code"] == "upstream" and body["upstream_code"] == "unavailable"
    assert "foundry-mcp revoke a`" in body["recovery"]
    assert "Wait" in body["recovery"]
