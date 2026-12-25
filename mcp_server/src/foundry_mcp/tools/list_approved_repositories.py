"""list_approved_repositories: the approvals in this registration's scope, and
nothing else (spec 031 FR-040, FR-045). It makes no upstream request."""

from __future__ import annotations

from typing import Any

from ..store import Entry
from ..validation import invalid_request, require_limit, unwrap_cursor, wrap_cursor
from .common import Outcome, StoreDeps

TOOL = "list_approved_repositories"
LIST_DEFAULT, LIST_MAX = 20, 50

DESCRIPTION = (
    "List the repositories approved for this client: alias, repository id, "
    "approved generation id, source commit when known, and capabilities "
    "(`content`, and `structure` when repository-wide symbol and relationship "
    "tools are approved). Use `open_repository` with the alias before reading. "
    "`limit` defaults to 20 (maximum 50); pass `next_cursor` back as `cursor`."
)


def _record(entry: Entry) -> dict[str, Any]:
    return {
        "alias": entry.alias,
        "repo_id": entry.repo_id,
        "generation_id": entry.generation_id,
        "commit_sha": entry.commit_sha,
        "capabilities": list(entry.capabilities),
    }


async def run(
    deps: StoreDeps, limit: object = None, cursor: object = None
) -> Outcome:
    size = require_limit(limit, LIST_DEFAULT, LIST_MAX)
    entries = sorted(deps.scope(), key=lambda e: e.alias)
    # A continuation holds only while the store and the scope are what they were.
    bound = {
        "revision": deps.snapshot.revision,
        "scope": [e.alias for e in entries],
    }
    position = unwrap_cursor(cursor, TOOL, "", "", bound)
    if position is not None and not position.isdecimal():
        raise invalid_request("cursor is not a continuation from this adapter.")
    start = int(position or 0)

    def body(count: int) -> dict[str, Any]:
        more = start + count < len(entries)
        following = str(start + count) if more else None
        return {
            "repositories": [_record(e) for e in entries[start : start + count]],
            "next_cursor": wrap_cursor(TOOL, "", "", bound, following),
        }

    out = body(size)
    records = out["repositories"]
    for entry in entries[start : start + size]:
        deps.session.served[entry.alias] = entry.repo_id

    def fewer(count: int) -> tuple[dict[str, Any], Any]:
        smaller = body(count)
        return smaller, smaller["repositories"]

    return Outcome(out, records, "Use a smaller limit.", fewer, len(records))
