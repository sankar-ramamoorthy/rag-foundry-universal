"""SC-U5: the command line revokes while the server runs."""

import asyncio

import pytest

from store_runtime import arguments, entry

from cli_helpers import Commands

pytestmark = pytest.mark.anyio


async def test_the_call_after_revoke_returns_is_refused(runtime, fake, tmp_path):
    runtime.set(entry("a"))
    commands = Commands(tmp_path, fake)
    assert commands.path == runtime.path
    async with runtime.session() as client:
        first = await client.call_tool("read_source", arguments("read_source"))
        assert first.structured_content["ok"]
        assert await asyncio.to_thread(commands.run, "revoke", "a") == 0
        second = await client.call_tool("read_source", arguments("read_source"))
    assert second.structured_content["code"] == "approval_revoked"
