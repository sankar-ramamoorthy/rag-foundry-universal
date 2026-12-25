"""Every tool has exactly one disclosure class (spec 031 FR-030 to FR-033)."""

from __future__ import annotations

import pytest
from mcp import Client
from store_helpers import ORIGIN, store_data, store_entry, write_data

from fake_foundry import GEN_ID, REPO_ID
from foundry_mcp import registry
from foundry_mcp.client import ProductClient
from foundry_mcp.registry import ToolClass
from foundry_mcp.server import build_store_server

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

# The FR-031 table.
FR_031 = {
    "open_repository": ToolClass.APPROVAL_STATUS,
    "list_approved_repositories": ToolClass.APPROVAL_STATUS,
    "orient_repository": ToolClass.CONTENT,
    "find_files": ToolClass.CONTENT,
    "list_declarations": ToolClass.CONTENT,
    "read_source": ToolClass.CONTENT,
    "find_symbols": ToolClass.STRUCTURE,
    "get_relationships": ToolClass.STRUCTURE,
    "trace_symbol": ToolClass.STRUCTURE,
}


@pytest.fixture
def store_server(tmp_path, fake):
    path = write_data(
        tmp_path / "approvals.json",
        store_data(store_entry(capabilities=["content", "structure"])),
    )
    return build_store_server(
        path,
        client_factory=lambda origin: ProductClient(
            origin, transport=fake.transport()
        ),
    )


async def names(server):
    async with Client(server) as client:
        return {tool.name for tool in (await client.list_tools()).tools}


def test_the_classes_are_the_fr_031_table():
    assert registry.TOOL_CLASSES == FR_031
    assert ORIGIN  # the helpers and the fake share one origin


async def test_a_store_server_offers_exactly_the_classified_tools(store_server):
    assert await names(store_server) == set(FR_031)


async def test_a_legacy_server_offers_all_of_them_but_the_listing(server):
    assert await names(server) == set(FR_031) - {"list_approved_repositories"}


@pytest.mark.parametrize("fixture", ["server", "store_server"])
async def test_an_unclassified_tool_is_refused_at_dispatch(
    request, fixture, fake, monkeypatch
):
    target = request.getfixturevalue(fixture)
    monkeypatch.delitem(registry.TOOL_CLASSES, "read_source")
    async with Client(target) as client:
        result = await client.call_tool(
            "read_source",
            {"repo_id": REPO_ID, "generation_id": GEN_ID, "path": "Case.py"},
        )
    assert result.is_error and result.structured_content["code"] == "denied"
    assert fake.requests == []
