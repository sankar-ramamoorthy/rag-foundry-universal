"""Several repositories in one session (spec 031 FR-022, FR-043, SC-U3)."""

from __future__ import annotations

import pytest
from store_runtime import PINS, arguments, entry

from helpers import failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_one_session_reads_a_b_c_and_a_again(runtime):
    runtime.set(entry("a"), entry("b"), entry("c"))
    async with runtime.session() as client:
        for name in ("a", "b", "c", "a"):
            opened = ok(await client.call_tool("open_repository", {"alias": name}))
            assert opened["alias"] == name and opened["still_current"] is True
            read = ok(
                await client.call_tool("read_source", arguments("read_source", name))
            )
            for body in (opened, read):
                assert body["pin"]["repo_id"] == PINS[name]["repo_id"]
                assert body["pin"]["generation_id"] == PINS[name]["generation_id"]
            assert PINS[name]["repo_id"] in runtime.fake.requests[-1].path


async def test_a_cursor_from_one_repository_is_refused_on_another(runtime):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        args = {**arguments("find_files"), "limit": 1}
        cursor = ok(await client.call_tool("find_files", args))["next_cursor"]
        before = len(runtime.fake.requests)
        other = {**arguments("find_files", "b"), "limit": 1, "cursor": cursor}
        body = failed(await client.call_tool("find_files", other))
    assert body["code"] == "invalid_request"
    assert len(runtime.fake.requests) == before


async def test_open_without_an_alias_opens_the_only_entry(runtime):
    runtime.set(entry("b"))
    async with runtime.session() as client:
        opened = ok(await client.call_tool("open_repository", {}))
    assert opened["alias"] == "b"


async def test_open_without_an_alias_points_to_the_listing_when_several(runtime):
    runtime.set(entry("a"), entry("b"))
    async with runtime.session() as client:
        body = failed(await client.call_tool("open_repository", {}))
    assert body["code"] == "invalid_request"
    assert "list_approved_repositories" in body["message"]
    assert runtime.fake.requests == []
