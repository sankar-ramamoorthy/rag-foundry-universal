"""Server assembly: read-only tools, results always built here (spec 027, 028).

Every tool returns an explicit CallToolResult. A failure is a result with
``is_error`` set and the structured failure built by ``errors``; an exception is
never allowed to reach the SDK, which would reword and log it (research R1).
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import CallToolResult, ToolAnnotations

from . import budget, registry
from .client import ProductClient
from .config import ApprovalRecord
from .errors import ToolFailure, build_failure, to_result
from .registry import ToolClass
from .tools import (
    find_files,
    find_symbols,
    get_relationships,
    list_approved_repositories,
    list_declarations,
    open_repository,
    orient_repository,
    read_source,
    trace_symbol,
)
from .tools.common import Deps, Outcome, StoreDeps, StoreSession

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


# The authority of one call: the class of the tool decides what it needs.
Authority = Callable[[Context, ToolClass], Any]


def _internal_error() -> CallToolResult:
    return to_result(
        build_failure(
            "upstream",
            message="The adapter hit an internal error.",
            recovery="Report this to the operator; do not retry automatically.",
        )
    )


def _refused(payload: dict[str, Any]) -> CallToolResult:
    # Only the code is logged: never a path, text, secret or cursor (FR-028).
    log.warning("tool failure: %s", payload.get("code"))
    return to_result(payload)


async def _respond(
    tool: str,
    ctx: Context,
    authority: Authority,
    call: Callable[[Any], Awaitable[Outcome]],
) -> CallToolResult:
    """The single dispatch point of every tool (spec 031 FR-030)."""
    needs = registry.TOOL_CLASSES.get(tool)
    if needs is None:
        return _refused(
            build_failure(
                "denied",
                message="This tool has no disclosure class, so it is refused.",
                recovery="Report this to the operator.",
            )
        )
    deps = None
    try:
        deps = authority(ctx, needs)
        outcome = await call(deps)
        structured = {**outcome.body, "ok": True}
        fewer = outcome.fewer
        result = budget.enforce(
            structured,
            outcome.evidence,
            outcome.ask_less,
            _request_id(ctx),
            None
            if fewer is None
            else lambda n: (lambda s, e: ({**s, "ok": True}, e))(*fewer(n)),
            outcome.records,
            outcome.knob,
            outcome.floor,
        )
    except ToolFailure as failure:
        payload = failure.payload
        result = _refused(payload if deps is None else deps.adapt(tool, payload))
    except Exception:  # an adapter bug must not leak detail or reach the SDK
        log.exception("unexpected adapter error")
        result = _internal_error()
    if deps is None:
        return result
    # The last step before the result leaves (spec 031 FR-025).
    try:
        deps.recheck()
    except ToolFailure as failure:
        return _refused(failure.payload)
    except Exception:
        log.exception("unexpected adapter error")
        return _internal_error()
    return result


def build_server(
    approval: ApprovalRecord, client: ProductClient | None = None
) -> MCPServer:
    """A server for the approval record read at start (spec 027)."""
    base = Deps(
        approval=approval, client=client or ProductClient(approval.foundry_origin)
    )
    mcp = MCPServer("foundry-mcp")
    _register(
        mcp,
        lambda ctx, needs: replace(base, needs=needs),
        open_repository.DESCRIPTION,
    )
    return mcp


def _client_name(ctx: Context) -> str | None:
    """The name the client reports for itself. It authenticates nothing."""
    params = ctx.request_context.session.client_params
    info = None if params is None else params.client_info
    return None if info is None else info.name


def build_store_server(
    path: Path,
    restriction: frozenset[str] | None = None,
    client_factory: Callable[[str], ProductClient] = ProductClient,
) -> MCPServer:
    """A server for the approval store, read on every call (spec 031)."""
    clients: dict[str, ProductClient] = {}

    def client_for(origin: str) -> ProductClient:
        if origin not in clients:
            # One origin at a time. A call in flight keeps its own reference.
            clients.clear()
            clients[origin] = client_factory(origin)
        return clients[origin]

    session = StoreSession(path, restriction, client_for)

    def authority(ctx: Context, needs: ToolClass) -> StoreDeps:
        return StoreDeps(session, session.read(), _client_name(ctx), needs)

    mcp = MCPServer("foundry-mcp")
    _register(mcp, authority, open_repository.STORE_DESCRIPTION)

    @mcp.tool(
        name="list_approved_repositories",
        description=list_approved_repositories.DESCRIPTION,
        annotations=_READ_ONLY,
    )
    async def list_approved_repositories_tool(
        ctx: Context, limit: int | None = None, cursor: str | None = None
    ) -> CallToolResult:
        return await _respond(
            "list_approved_repositories",
            ctx,
            authority,
            lambda deps: list_approved_repositories.run(deps, limit, cursor),
        )

    return mcp


def _register(mcp: MCPServer, authority: Authority, open_description: str) -> None:
    """The eight tools both kinds of server offer."""

    @mcp.tool(
        name="open_repository",
        description=open_description,
        annotations=_READ_ONLY,
    )
    async def open_repository_tool(
        ctx: Context, alias: str | None = None
    ) -> CallToolResult:
        return await _respond(
            "open_repository",
            ctx,
            authority,
            lambda deps: open_repository.run(deps, alias),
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
            "orient_repository",
            ctx,
            authority,
            lambda deps: orient_repository.run(deps, repo_id, generation_id),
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
            "find_files",
            ctx,
            authority,
            lambda deps: find_files.run(
                deps, repo_id, generation_id, glob, limit, cursor
            ),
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
            "list_declarations",
            ctx,
            authority,
            lambda deps: list_declarations.run(
                deps, repo_id, generation_id, path, limit, cursor
            ),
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
            "read_source",
            ctx,
            authority,
            lambda deps: read_source.run(
                deps, repo_id, generation_id, path, start_line, end_line
            ),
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
            "find_symbols",
            ctx,
            authority,
            lambda deps: find_symbols.run(
                deps, repo_id, generation_id, query, path, limit, cursor
            ),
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
            "get_relationships",
            ctx,
            authority,
            lambda deps: get_relationships.run(
                deps,
                repo_id,
                generation_id,
                canonical_id,
                direction,
                relation_types,
                limit,
                cursor,
            ),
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
            "trace_symbol",
            ctx,
            authority,
            lambda deps: trace_symbol.run(
                deps,
                repo_id,
                generation_id,
                canonical_id,
                direction,
                relation_types,
                max_depth,
                max_nodes,
            ),
        )


def configure_logging() -> None:
    """Logs go to stderr only; stdout is the protocol channel (FR-028)."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
