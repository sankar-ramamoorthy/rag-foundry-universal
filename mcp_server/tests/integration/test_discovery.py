"""What can be discovered, and what cannot (spec 031 FR-040 to FR-045, SC-S2,
SC-S7)."""

from __future__ import annotations

import json
import uuid

import pytest
from store_runtime import ALL_TOOLS, PINS, arguments, entry

from helpers import failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def many(count):
    return [
        entry(
            "a",
            alias=f"r{i:02}",
            repo_id=str(uuid.UUID(int=i + 1, version=4)),
        )
        for i in range(count)
    ]


async def listing(client, **args):
    return ok(await client.call_tool("list_approved_repositories", args))


async def test_the_listing_gives_five_facts_per_entry_in_scope(runtime):
    runtime.set(
        entry("a"),
        entry("b", state="revoked", revoked_at="2026-12-25T00:00:00Z"),
        entry("c", clients=["codex"]),
    )
    async with runtime.session() as client:
        body = await listing(client)
    assert body["repositories"] == [
        {
            "alias": "a",
            **PINS["a"],
            "commit_sha": entry("a")["commit_sha"],
            "capabilities": ["content", "structure"],
        }
    ]
    assert set(body) == {"ok", "repositories", "next_cursor"}
    assert "local test client only" not in json.dumps(body)
    assert runtime.fake.requests == []


async def test_the_listing_pages_at_20_with_a_maximum_of_50(runtime):
    runtime.set(*many(55))
    async with runtime.session() as client:
        first = await listing(client)
        assert len(first["repositories"]) == 20
        second = await listing(client, cursor=first["next_cursor"])
        assert second["repositories"][0]["alias"] == "r20"
        big = await listing(client, limit=50)
        assert len(big["repositories"]) == 50
        last = await listing(client, limit=50, cursor=big["next_cursor"])
        assert len(last["repositories"]) == 5 and last["next_cursor"] is None
        over = failed(
            await client.call_tool("list_approved_repositories", {"limit": 51})
        )
        assert over["code"] == "invalid_request"
    assert runtime.fake.requests == []


async def test_a_cursor_is_refused_after_the_store_changes(runtime):
    runtime.set(*many(25), revision=1)
    async with runtime.session() as client:
        cursor = (await listing(client))["next_cursor"]
        runtime.set(*many(25), revision=2)
        body = failed(
            await client.call_tool("list_approved_repositories", {"cursor": cursor})
        )
    assert body["code"] == "invalid_request"


async def test_a_cursor_is_refused_in_a_different_scope(runtime):
    entries = many(25)
    entries[0]["clients"] = ["codex"]
    runtime.set(*entries)
    async with runtime.session(client_name="codex") as client:
        cursor = (await listing(client))["next_cursor"]
    async with runtime.session(client_name="claude-code") as client:
        body = failed(
            await client.call_tool("list_approved_repositories", {"cursor": cursor})
        )
    assert body["code"] == "invalid_request"


async def answers(runtime, restriction):
    """What all nine tools say when asked about repository b."""
    out = {}
    async with runtime.session(restriction) as client:
        for tool in ALL_TOOLS:
            result = await client.call_tool(tool, arguments(tool, "b"))
            out[tool] = (result.is_error, result.structured_content)
    return out


@pytest.mark.parametrize("how", ["restricted", "unbound"])
async def test_an_entry_outside_scope_is_answered_like_a_never_approved_one(
    runtime, how
):
    if how == "restricted":
        restriction, hidden = frozenset({"a"}), entry("b")
    else:
        restriction, hidden = None, entry("b", clients=["codex"])
    runtime.set(entry("a"), hidden)
    with_hidden = await answers(runtime, restriction)
    runtime.set(entry("a"))
    without = await answers(runtime, restriction)
    assert with_hidden == without
    listed = with_hidden.pop("list_approved_repositories")[1]
    assert [r["alias"] for r in listed["repositories"]] == ["a"]
    assert all(is_error for is_error, _ in with_hidden.values())
    assert all(body["code"] == "denied" for _, body in with_hidden.values())
    assert runtime.fake.requests == []


async def test_a_restriction_naming_an_unknown_alias_serves_nothing(runtime):
    runtime.set(entry("a"))
    async with runtime.session(frozenset({"zz"})) as client:
        assert (await listing(client))["repositories"] == []
        body = failed(await client.call_tool("read_source", arguments("read_source")))
    assert body["code"] == "denied"
