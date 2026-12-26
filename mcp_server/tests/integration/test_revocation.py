"""Revocation, and changes while a request is in flight (spec 031 FR-025,
FR-026, FR-052, SC-S3)."""

from __future__ import annotations

import json

import pytest
from store_runtime import (
    ALL_TOOLS,
    EVIDENCE_TOOLS,
    GEN_B,
    ROUTES,
    arguments,
    entry,
)
from store_helpers import write_raw

from helpers import failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

GONE = {"state": "revoked", "revoked_at": "2026-12-25T00:00:00Z"}


def revoke(runtime):
    runtime.set(entry("a", **GONE), entry("b"), revision=2)


@pytest.mark.parametrize("tool", EVIDENCE_TOOLS)
async def test_the_next_call_after_revocation_is_refused(runtime, tool):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        ok(await client.call_tool(tool, arguments(tool)))
        revoke(runtime)
        before = len(runtime.fake.requests)
        body = failed(await client.call_tool(tool, arguments(tool)))
    assert body["code"] == "approval_revoked"
    assert "foundry-mcp approve a`" in body["recovery"]
    assert len(runtime.fake.requests) == before


async def test_only_the_holder_of_the_identifiers_is_told(runtime):
    revoke(runtime)
    async with runtime.session() as client:
        args = {**arguments("read_source"), "generation_id": GEN_B}
        assert failed(await client.call_tool("read_source", args))["code"] == "denied"
        # Never served in this process: its alias tells nothing.
        body = failed(await client.call_tool("open_repository", {"alias": "a"}))
        assert body["code"] == "denied"
        body = failed(await client.call_tool("open_repository", {"alias": "nobody"}))
        assert body["code"] == "denied"


async def test_an_alias_this_process_served_is_told_it_was_revoked(runtime):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        ok(await client.call_tool("open_repository", {"alias": "a"}))
        revoke(runtime)
        body = failed(await client.call_tool("open_repository", {"alias": "a"}))
    assert body["code"] == "approval_revoked"
    assert "foundry-mcp approve a`" in body["recovery"]


@pytest.mark.parametrize("how", ["restriction", "binding"])
async def test_a_revoked_entry_outside_scope_is_only_denied(runtime, how):
    restriction = frozenset({"b"}) if how == "restriction" else None
    bound = ["codex"] if how == "binding" else None
    runtime.set(entry("a", clients=bound, **GONE), entry("b"))
    async with runtime.session(restriction) as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "denied"


def changes(runtime):
    """Each way the entry can change during a call, and the refusal expected."""
    return {
        "revoke": (lambda: revoke(runtime), "approval_revoked"),
        "renew": (
            lambda: runtime.set(entry("a", generation_id=GEN_B), revision=2),
            "approval_superseded",
        ),
        "narrow": (
            lambda: runtime.set(entry("a", capabilities=["content"]), revision=2),
            "denied",
        ),
        "unbind": (
            lambda: runtime.set(entry("a", clients=["codex"]), revision=2),
            "denied",
        ),
        "remove": (lambda: runtime.set(revision=2), "denied"),
        "move origin": (
            lambda: runtime.set(entry("a"), foundry_origin="http://b.test"),
            "denied",
        ),
        "break": (lambda: write_raw(runtime.path, "{"), "approvals_invalid"),
    }


CHANGES = ["revoke", "renew", "narrow", "unbind", "remove", "move origin", "break"]


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("tool", sorted(ROUTES))
async def test_a_change_during_the_request_discards_the_result(runtime, tool, change):
    make, code = changes(runtime)[change]
    if change == "narrow" and tool in ("find_symbols", "get_relationships"):
        code = "denied"
    runtime.set(entry("a"))
    runtime.during(ROUTES[tool], make)
    async with runtime.session() as client:
        body = failed(await client.call_tool(tool, arguments(tool)))
    assert body["code"] == code
    fields = {"ok", "code", "upstream_code", "message", "recovery", "details"}
    assert set(body) == fields
    assert GEN_B not in json.dumps(body)


async def test_widening_during_the_request_discards_the_result_too(runtime):
    runtime.set(entry("a", capabilities=["content"]))
    runtime.during("source", lambda: runtime.set(entry("a"), revision=2))
    async with runtime.session() as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "denied"


@pytest.mark.parametrize("change", ["revoke", "renew"])
async def test_an_upstream_failure_is_discarded_too(runtime, change):
    make, code = changes(runtime)[change]
    runtime.set(entry("a"))
    runtime.during("source", make, answer=runtime.fake.error(404, "not_found"))
    async with runtime.session() as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == code


async def test_an_unrelated_change_does_not_discard_the_result(runtime):
    runtime.set(entry("a"), entry("b"))
    runtime.during(
        "source",
        lambda: runtime.set(entry("a"), entry("b", **GONE), revision=2),
    )
    async with runtime.session() as client:
        ok(await client.call_tool("read_source", arguments("read_source")))


async def test_every_tool_is_refused_for_a_revoked_entry(runtime):
    runtime.set(entry("a", **GONE))
    async with runtime.session() as client:
        for tool in ALL_TOOLS:
            result = await client.call_tool(tool, arguments(tool))
            if tool == "list_approved_repositories":
                assert ok(result)["repositories"] == []
            else:
                assert failed(result)["code"] in ("denied", "approval_revoked")
    assert runtime.fake.requests == []


async def test_an_alias_never_given_out_is_not_named(runtime):
    """FR-054: the identifiers alone do not earn the alias."""
    runtime.set(entry("a", alias="quiet-name", **GONE))
    async with runtime.session() as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "approval_revoked"
    assert "foundry-mcp approve <name>`" in body["recovery"]
    assert "quiet-name" not in json.dumps(body)


@pytest.mark.parametrize("how", ["listed", "read"])
async def test_an_alias_given_out_by_listing_or_reading_is_named(runtime, how):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        if how == "listed":
            ok(await client.call_tool("list_approved_repositories", {}))
        else:
            ok(await client.call_tool("read_source", arguments("read_source")))
        revoke(runtime)
        body = failed(await client.call_tool("open_repository", {"alias": "a"}))
    assert body["code"] == "approval_revoked"
    assert "foundry-mcp approve a`" in body["recovery"]


async def test_reading_is_not_opening(runtime):
    runtime.set(entry("a"))
    async with runtime.session() as client:
        ok(await client.call_tool("read_source", arguments("read_source")))
        runtime.set(entry("a", generation_id=GEN_B), revision=2)
        runtime.fake.current_generation = GEN_B
        opened = ok(await client.call_tool("open_repository", {"alias": "a"}))
    assert opened["changed_since_first_open"] is False
