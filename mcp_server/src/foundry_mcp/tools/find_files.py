"""find_files: list files matching a glob (via /files)."""

from __future__ import annotations

from ..validation import (
    FIND_FILES_DEFAULT,
    FIND_FILES_MAX,
    check_envelope,
    check_identity,
    invalid_upstream,
    require_glob,
    require_limit,
    returned_path_ok,
    unwrap_cursor,
    wrap_cursor,
)
from .common import Deps, Outcome, authorize, pin

TOOL = "find_files"

DESCRIPTION = (
    "Find files in the approved repository by path pattern. This finds FILES, not "
    "symbols: it does not search file contents or look up a function or class "
    "name. In the glob, `*` matches within one path component and `**` is "
    "recursive only as a complete component (for example `pkg/**/*.py`; `a**b` is "
    "not recursive). Paths keep their original case. Each file shows whether its "
    "source is available, the reason when it is not, and its line count when "
    "known. `limit` defaults to 20 (maximum 50); pass `next_cursor` back as "
    "`cursor` to continue the same search."
)


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    glob: object,
    limit: object = None,
    cursor: object = None,
) -> Outcome:
    repo, gen = authorize(deps, repo_id, generation_id)
    pattern = require_glob(glob)
    size = require_limit(limit, FIND_FILES_DEFAULT, FIND_FILES_MAX)
    filters = {"glob": pattern}
    upstream_cursor = unwrap_cursor(cursor, TOOL, repo, gen, filters)
    body = await deps.client.get(
        repo,
        "files",
        {
            "generation_id": gen,
            "pattern": pattern,
            "limit": size,
            "cursor": upstream_cursor,
        },
    )
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    files = body.get("files")
    if not isinstance(files, list) or len(files) > size:
        raise invalid_upstream()
    for item in files:
        if not isinstance(item, dict) or not returned_path_ok(item.get("path")):
            raise invalid_upstream()
    next_cursor = body.get("next_cursor")
    if next_cursor is not None and not isinstance(next_cursor, str):
        raise invalid_upstream()
    out = {
        **body,
        "pin": pin(deps),
        "next_cursor": wrap_cursor(TOOL, repo, gen, filters, next_cursor),
    }
    return Outcome(out, files, "Use a smaller limit or a narrower glob.")
