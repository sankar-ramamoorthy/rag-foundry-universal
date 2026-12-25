"""Live enforcement from the approval store (spec 031 FR-020, FR-021, FR-033,
FR-041, FR-043, FR-090, FR-091; tasks T013)."""

from __future__ import annotations

import pytest
from store_runtime import (
    ALL_TOOLS,
    EVIDENCE_TOOLS,
    GEN_B,
    PINS,
    arguments,
    entry,
)
from test_stdio import run_cli

from foundry_mcp import store

from helpers import failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_with_no_store_every_evidence_tool_denies_and_names_the_command(
    runtime,
):
    async with runtime.session() as client:
        assert {t.name for t in (await client.list_tools()).tools} == set(ALL_TOOLS)
        for tool in ALL_TOOLS:
            body = failed(await client.call_tool(tool, arguments(tool)))
            assert body["code"] == "approvals_invalid", tool
            assert "foundry-mcp approve" in body["recovery"], tool
    assert runtime.fake.requests == []


async def test_an_empty_store_denies_every_evidence_tool_with_no_request(runtime):
    runtime.set()
    async with runtime.session() as client:
        for tool in (*EVIDENCE_TOOLS, "open_repository"):
            body = failed(await client.call_tool(tool, arguments(tool)))
            assert body["code"] == "denied", tool
            assert "foundry-mcp approve" in body["recovery"], tool
        listed = ok(await client.call_tool("list_approved_repositories", {}))
    assert listed["repositories"] == []
    assert runtime.fake.requests == []


async def test_an_entry_written_while_running_is_served_on_the_next_call(runtime):
    runtime.set()
    async with runtime.session() as client:
        read = arguments("read_source")
        assert failed(await client.call_tool("read_source", read))["code"] == "denied"
        runtime.set(entry("a"))
        body = ok(await client.call_tool("read_source", read))
    assert body["pin"]["repo_id"] == PINS["a"]["repo_id"]


@pytest.mark.parametrize("tool", EVIDENCE_TOOLS)
async def test_every_evidence_tool_serves_a_stored_approval(runtime, tool):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        for name in ("a", "b"):
            body = ok(await client.call_tool(tool, arguments(tool, name)))
            assert body["pin"]["generation_id"] == PINS[name]["generation_id"]


@pytest.mark.parametrize("tool", EVIDENCE_TOOLS)
async def test_anything_but_an_approved_pair_is_denied_before_any_request(
    runtime, tool
):
    runtime.set(entry("a"))
    async with runtime.session() as client:
        args = {**arguments(tool), "repo_id": PINS["b"]["repo_id"]}
        assert failed(await client.call_tool(tool, args))["code"] == "denied"
        args = {**arguments(tool), "repo_id": "not-a-uuid"}
        assert failed(await client.call_tool(tool, args))["code"] == "invalid_request"
    assert runtime.fake.requests == []


async def test_the_store_is_read_before_the_request_and_again_before_the_result(
    runtime, monkeypatch
):
    runtime.set(entry("a"))
    events: list[str] = []
    real_read, real_route = store.read_store, runtime.fake.route

    def read(path):
        events.append("read")
        return real_read(path)

    def route(*args):
        events.append("request")
        return real_route(*args)

    monkeypatch.setattr(store, "read_store", read)
    monkeypatch.setattr(runtime.fake, "route", route)
    async with runtime.session() as client:
        ok(await client.call_tool("read_source", arguments("read_source")))
    assert events == ["read", "request", "read"]


async def test_structure_needs_the_capability(runtime):
    runtime.set(entry("a", capabilities=["content"]), entry("b"))
    async with runtime.session() as client:
        for tool in ("find_symbols", "get_relationships", "trace_symbol"):
            body = failed(await client.call_tool(tool, arguments(tool)))
            assert body["code"] == "denied", tool
            assert body["message"].startswith("Structural metadata"), tool
            assert "foundry-mcp approve a`" in body["recovery"], tool
        assert runtime.fake.requests == []
        ok(await client.call_tool("find_symbols", arguments("find_symbols", "b")))


async def test_binding_is_applied_in_the_legacy_protocol_mode_too(runtime):
    runtime.set(entry("a", clients=["claude-code"]))
    async with runtime.session(mode="legacy") as client:
        ok(await client.call_tool("read_source", arguments("read_source")))
    async with runtime.session(client_name="other", mode="legacy") as client:
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "denied"


async def test_a_changed_origin_is_used_from_the_next_call(runtime):
    origins: list[str] = []
    runtime.set(entry("a"))
    from foundry_mcp.client import ProductClient
    from foundry_mcp.server import build_store_server
    from mcp import Client

    def factory(origin):
        origins.append(origin)
        return ProductClient(origin, transport=runtime.fake.transport())

    async with Client(
        build_store_server(runtime.path, client_factory=factory)
    ) as client:
        read = arguments("read_source")
        ok(await client.call_tool("read_source", read))
        ok(await client.call_tool("read_source", read))
        runtime.set(entry("a", generation_id=GEN_B), foundry_origin="http://b.test")
        runtime.fake.current_generation = GEN_B
        ok(await client.call_tool("read_source", {**read, "generation_id": GEN_B}))
    assert origins == ["http://foundry.test", "http://b.test"]


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (["--store", "s.json", "--approval", "a.json"], {}),
        (["--store", "s.json"], {"FOUNDRY_MCP_APPROVAL": "a.json"}),
        (["--store", ""], {}),
        (["--store", "s.json", "--alias", ""], {}),
        (["--alias", "a"], {"FOUNDRY_MCP_APPROVAL": "a.json"}),
    ],
    ids=["both flags", "store and env", "empty store", "empty alias", "alias only"],
)
def test_conflicting_or_empty_options_stop_the_start(args, env):
    result = run_cli(*args, env_extra=env)
    assert result.returncode == 2, result.stderr
    assert "foundry-mcp" in result.stderr and result.stdout == ""
