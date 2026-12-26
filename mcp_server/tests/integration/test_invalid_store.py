"""A damaged store denies everything and says nothing of its content (spec 031
FR-017, FR-054, SC-S4)."""

from __future__ import annotations

import json
import logging
import sys

import pytest
from store_helpers import INVALID_STORES, store_data, store_entry, write_data, write_raw
from store_runtime import ALL_TOOLS, arguments

from helpers import failed

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

PLANTED = "PLANTED_STORE_CONTENT_77d2"


async def assert_all_refused(runtime, caplog):
    with caplog.at_level(logging.DEBUG, logger="foundry_mcp"):
        async with runtime.session() as client:
            for tool in ALL_TOOLS:
                body = failed(await client.call_tool(tool, arguments(tool)))
                assert body["code"] == "approvals_invalid", tool
                assert PLANTED not in json.dumps(body)
    assert runtime.fake.requests == []
    assert PLANTED not in caplog.text


@pytest.mark.parametrize("data", INVALID_STORES.values(), ids=INVALID_STORES.keys())
async def test_every_invalid_store_refuses_every_tool(runtime, caplog, data):
    write_data(runtime.path, data)
    await assert_all_refused(runtime, caplog)


@pytest.mark.parametrize(
    "content",
    [PLANTED, "{", json.dumps(store_data(store_entry()))[:-5]],
    ids=["not json", "open brace", "truncated"],
)
async def test_unparsable_content_refuses_every_tool(runtime, caplog, content):
    write_raw(runtime.path, content)
    await assert_all_refused(runtime, caplog)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
async def test_a_store_others_can_write_refuses_every_tool(runtime, caplog):
    runtime.set(store_entry(disclosure_destination=PLANTED))
    runtime.path.chmod(0o666)
    await assert_all_refused(runtime, caplog)


async def test_a_store_that_is_a_directory_refuses_every_tool(runtime, caplog):
    runtime.path.mkdir()
    await assert_all_refused(runtime, caplog)
