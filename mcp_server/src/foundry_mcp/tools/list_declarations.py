"""list_declarations: the declarations Foundry recorded for one file (via
/declarations)."""

from __future__ import annotations

from ..models import Declarations, dump, parse
from ..validation import (
    DECLARATIONS_DEFAULT,
    DECLARATIONS_MAX,
    check_envelope,
    check_identity,
    check_path,
    invalid_upstream,
    require_limit,
    require_path,
    unwrap_cursor,
    wrap_cursor,
)
from .common import Deps, Outcome, authorize, pin

TOOL = "list_declarations"

DESCRIPTION = (
    "List the declarations (functions, classes, methods and similar) Foundry "
    "recorded for ONE file, by its exact path. Each has an ordinal, a qualified "
    "name, a kind, the ordinal of its owner when it has one, and line numbers "
    "that may be null. Read `coverage` and `reason` before drawing a conclusion: "
    "partial or unavailable coverage is NOT proof that a file has no declarations. "
    "(`scope` here is Foundry's declaration scope, not the repository pin.) It "
    "does not search by name across files. `limit` defaults to 20 (maximum 64); "
    "pass `next_cursor` back as `cursor` to continue."
)


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    path: object,
    limit: object = None,
    cursor: object = None,
) -> Outcome:
    repo, gen = authorize(deps, repo_id, generation_id)
    file_path = require_path(path)
    size = require_limit(limit, DECLARATIONS_DEFAULT, DECLARATIONS_MAX)
    filters = {"path": file_path}
    upstream_cursor = unwrap_cursor(cursor, TOOL, repo, gen, filters)
    upstream = await deps.client.get(
        repo,
        "declarations",
        {
            "generation_id": gen,
            "path": file_path,
            "limit": size,
            "cursor": upstream_cursor,
        },
    )
    body = dump(parse(Declarations, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    check_path(body, file_path)
    occurrences = body["occurrences"]
    if len(occurrences) > size:
        raise invalid_upstream()
    # An inventory that says it has nothing cannot list or continue (FR-082).
    if body["coverage"] in ("verified_empty", "unavailable") and (
        occurrences or body["next_cursor"] is not None
    ):
        raise invalid_upstream()
    out = {
        **body,
        "next_cursor": wrap_cursor(TOOL, repo, gen, filters, body["next_cursor"]),
        "pin": pin(deps),
    }
    return Outcome(out, occurrences, "Use a smaller limit.")
