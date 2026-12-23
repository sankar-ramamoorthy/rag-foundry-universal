"""read_source: exact source text for a line range (via /source)."""

from __future__ import annotations

from ..models import Source, dump, parse
from ..validation import (
    check_envelope,
    check_identity,
    check_path,
    invalid_upstream,
    require_lines,
    require_path,
    sha256_text,
)
from .common import Deps, Outcome, authorize, pin

DESCRIPTION = (
    "Read the exact, unmodified text of one file from the approved repository, "
    "one-based inclusive lines. `start_line` defaults to 1 and `end_line` to "
    "start_line + 79; a read is at most 200 lines. Returns the lines actually "
    "returned, the digests, `total_lines` when known, `complete_file`, and "
    "`next_start_line` to continue. Cite the returned range; do not quote lines "
    "that were not returned. Content Foundry withholds (credentials, secret "
    "files, unreadable types) stays withheld, with the reason it gave. It reads "
    "one file; it does not search."
)


async def run(
    deps: Deps,
    repo_id: object,
    generation_id: object,
    path: object,
    start_line: object = None,
    end_line: object = None,
) -> Outcome:
    repo, gen = authorize(deps, repo_id, generation_id)
    file_path = require_path(path)
    start, end = require_lines(start_line, end_line)
    upstream = await deps.client.get(
        repo,
        "source",
        {"generation_id": gen, "path": file_path, "start_line": start, "end_line": end},
    )
    body = dump(parse(Source, upstream))
    check_identity(body, repo, gen)
    check_envelope(body, repo, gen)
    check_path(body, file_path)
    text = body["text"]
    if sha256_text(text) != body["returned_text_sha256"]:
        raise invalid_upstream()
    if body["start_line"] != start:
        raise invalid_upstream()
    if body["end_line"] > end or body["end_line"] < body["start_line"] - 1:
        raise invalid_upstream()
    return Outcome(
        {**body, "pin": pin(deps)}, text, "Ask for fewer lines (a smaller end_line)."
    )
