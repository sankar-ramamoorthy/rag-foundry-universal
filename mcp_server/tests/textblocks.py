"""Reading the text blocks of a tool result with the type narrowed."""

from mcp.types import CallToolResult, TextContent


def texts(result: CallToolResult) -> list[str]:
    out = []
    for block in result.content:
        assert isinstance(block, TextContent)
        out.append(block.text)
    return out
