"""Server assembly: read-only tools, results always built here (spec 027, 028).

Every tool returns an explicit CallToolResult. A failure is a result with
``is_error`` set and the structured failure built by ``errors``; an exception is
never allowed to reach the SDK, which would reword and log it (research R1).
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Awaitable, Callable

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import CallToolResult, ToolAnnotations

from . import budget
from .client import ProductClient
from .config import ApprovalRecord
from .errors import ToolFailure, build_failure, to_result
from .tools import (
    find_files,
    find_symbols,
    get_relationships,
    list_declarations,
    open_repository,
    orient_repository,
    read_source,
    trace_symbol,
)
from .tools.common import Deps, Outcome

log = logging.getLogger("foundry_mcp")

_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def _request_id(ctx: Context) -> int | str:
    """The raw id of the request being answered (an int or a string of any length).
    The response carries it, so the size budget must too."""
    rid = ctx.request_context.request_id
    return rid if isinstance(rid, (int, str)) else str(rid)


async def _respond(
    call: Callable[[], Awaitable[Outcome]], request_id: int | str
) -> CallToolResult:
    try:
        outcome = await call()
        structured = {**outcome.body, "ok": True}
        fewer = outcome.fewer
        return budget.enforce(
            structured,
            outcome.evidence,
            outcome.ask_less,
            request_id,
            None
            if fewer is None
            else lambda n: (lambda s, e: ({**s, "ok": True}, e))(*fewer(n)),
            outcome.records,
            outcome.knob,
            outcome.floor,
        )
    except ToolFailure as failure:
        # Only the code is logged: never a path, text, secret or cursor (FR-028).
        log.warning("tool failure: %s", failure.payload.get("code"))
        return to_result(failure.payload)
    except Exception:  # an adapter bug must not leak detail or reach the SDK
        log.exception("unexpected adapter error")
        return to_result(
            build_failure(
                "upstream",
                message="The adapter hit an internal error.",
                recovery="Report this to the operator; do not retry automatically.",
            )
        )


def build_server(
    approval: ApprovalRecord, client: ProductClient | None = None
) -> MCPServer:
    deps = Deps(
        approval=approval, client=client or ProductClient(approval.foundry_origin)
    )
    mcp = MCPServer("foundry-mcp")

    @mcp.tool(
        name="open_repository",
        description=open_repository.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def open_repository_tool(
        ctx: Context, alias: str | None = None
    ) -> CallToolResult:
        return await _respond(
            lambda: open_repository.run(deps, alias), _request_id(ctx)
        )

    @mcp.tool(
        name="orient_repository",
        description=orient_repository.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def orient_repository_tool(
        ctx: Context, repo_id: str, generation_id: str
    ) -> CallToolResult:
        return await _respond(
            lambda: orient_repository.run(deps, repo_id, generation_id),
            _request_id(ctx),
        )

    @mcp.tool(
        name="find_files", description=find_files.DESCRIPTION, annotations=_READ_ONLY
    )
    async def find_files_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        glob: str,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: find_files.run(deps, repo_id, generation_id, glob, limit, cursor),
            _request_id(ctx),
        )

    @mcp.tool(
        name="list_declarations",
        description=list_declarations.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def list_declarations_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        path: str,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: list_declarations.run(
                deps, repo_id, generation_id, path, limit, cursor
            ),
            _request_id(ctx),
        )

    @mcp.tool(
        name="read_source", description=read_source.DESCRIPTION, annotations=_READ_ONLY
    )
    async def read_source_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        path: str,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: read_source.run(
                deps, repo_id, generation_id, path, start_line, end_line
            ),
            _request_id(ctx),
        )

    @mcp.tool(
        name="find_symbols",
        description=find_symbols.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def find_symbols_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        query: str,
        path: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: find_symbols.run(
                deps, repo_id, generation_id, query, path, limit, cursor
            ),
            _request_id(ctx),
        )

    @mcp.tool(
        name="get_relationships",
        description=get_relationships.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def get_relationships_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        canonical_id: str,
        direction: str | None = None,
        relation_types: list[str] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: get_relationships.run(
                deps,
                repo_id,
                generation_id,
                canonical_id,
                direction,
                relation_types,
                limit,
                cursor,
            ),
            _request_id(ctx),
        )

    @mcp.tool(
        name="trace_symbol",
        description=trace_symbol.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def trace_symbol_tool(
        ctx: Context,
        repo_id: str,
        generation_id: str,
        canonical_id: str,
        direction: str | None = None,
        relation_types: list[str] | None = None,
        max_depth: int | None = None,
        max_nodes: int | None = None,
    ) -> CallToolResult:
        return await _respond(
            lambda: trace_symbol.run(
                deps,
                repo_id,
                generation_id,
                canonical_id,
                direction,
                relation_types,
                max_depth,
                max_nodes,
            ),
            _request_id(ctx),
        )

    return mcp


def configure_logging() -> None:
    """Logs go to stderr only; stdout is the protocol channel (FR-028)."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
