"""No tool call changes the store (spec 031 FR-001, SC-S1)."""

from __future__ import annotations

import pytest
from store_runtime import ALL_TOOLS, arguments, entry

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def snapshot(directory):
    return {
        p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()
    }


async def run_everything(runtime):
    """Every tool, succeeding and failing."""
    async with runtime.session() as client:
        for tool in ALL_TOOLS:
            for name in ("a", "b", "c"):
                await client.call_tool(tool, arguments(tool, name))
            await client.call_tool(tool, {})


@pytest.mark.parametrize(
    "entries",
    [
        [entry("a"), entry("b", capabilities=["content"])],
        [entry("a", state="revoked", revoked_at="2026-12-25T00:00:00Z")],
        [],
    ],
    ids=["approved", "revoked", "empty"],
)
async def test_the_store_directory_is_untouched(runtime, entries):
    runtime.set(*entries)
    before = snapshot(runtime.path.parent)
    await run_everything(runtime)
    assert snapshot(runtime.path.parent) == before


async def test_a_missing_store_is_not_created(runtime):
    await run_everything(runtime)
    assert list(runtime.path.parent.iterdir()) == []
