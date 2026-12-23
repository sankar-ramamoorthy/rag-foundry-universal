from mcp import Client

from fake_foundry import GEN_ID, REPO_ID

PIN = {"repo_id": REPO_ID, "generation_id": GEN_ID}


async def call(server, name, args=None):
    async with Client(server) as client:
        return await client.call_tool(name, args or {})


def ok(result):
    assert result.is_error is False, result.structured_content
    return result.structured_content


def failed(result):
    assert result.is_error is True
    return result.structured_content
