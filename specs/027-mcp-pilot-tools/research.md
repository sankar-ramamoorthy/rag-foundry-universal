# Research: Read-only MCP Pilot

Verified against package metadata and the repository at commit `0e86ce2` on
2026-12-22. Nothing was installed into the repository.

## R1. Which MCP SDK release

**Facts (from the wheels' metadata):**

| Release | Requires Python | Protocol constant | Notable dependencies |
|---|---|---|---|
| `mcp 1.30.0` | >=3.10 | `2025-11-25` | `httpx>=0.27.1,<1.0`, `pydantic>=2.11` |
| `mcp 2.4.1` (latest) | >=3.11 | not read | `httpx2`, `mcp-types==2.4.1`, `pydantic>=2.12`, OpenTelemetry |

Both are official, marked production/stable, and both support structured output,
tool annotations such as `readOnlyHint`, and stdio.
`mcp.shared.memory.create_connected_server_and_client_session` exists in 1.30.0 for
in-memory tests.

**Decision (provisional)**: lock `mcp==1.30.0`. It is the last of the 1.x line, its
`FastMCP` server API and in-memory test helper are known, and it needs no extra
package set. 2.x is a new major version with a different package split, and I have
not evaluated its API changes.

**Revisit trigger**: if a target client cannot discover or call the tools under 1.30.0,
or if 1.x stops receiving fixes, evaluate 2.x in a spike and record the outcome.

**To verify at the start of implementation**: the exact Claude Code and Codex versions
(this machine has Claude Code 2.1.353 and codex-cli 0.178.0), and that each negotiates
the protocol version the pinned SDK speaks.

## R2. Structured output and the text form

MCP clients differ in whether they read `structuredContent`. The SDK serialises a
structured result into a text block as well, for older clients. That duplicates the
payload on the wire.

**Decision**: measure the total budget over everything sent (spec FR-024). Design the
text form as the same JSON, unmodified, unless measurement in the first fixtures shows
the doubling makes a legitimate 200-line read impossible within 64 KiB; then the plan
changes the shape of the text form, never the evidence budget.

Rough arithmetic to be replaced by measurement: 200 lines at about 120 bytes is 24 KB
of text; JSON escaping adds some; doubled it approaches the 64 KiB total.

## R3. Where the origin and approval live

The approval record is a file the operator owns, outside the repository. Path comes
from an environment variable or a command-line argument, with no default. The
origin is a field in the record. Nothing in code or in the repository names an
address. `scripts/check_private_addresses.py` already enforces that for code.

## R4. How to detect a re-ingestion

`GET /v1/product/repos/{id}/readiness` returns the current ready generation. Reads
with an old `generation_id` return 409 `stale`. The adapter therefore:
- checks readiness at open, to say whether the approved generation is current;
- treats any `stale` as "approval superseded" and **removes** `current_generation_id`
  from the error before returning it, because that id is not approved (spec FR-013).

## R5. Upstream validation

The product responses carry `repo_id`, `generation_id`, `path`, `returned_text_sha256`
and an envelope. The adapter compares each to the request and recomputes the digest
over the returned text (UTF-8). A mismatch is "invalid upstream data". The nullable
`text_sha256` (whole-file digest) is passed through, not recomputed, because the
adapter does not hold the whole file.

## R6. Findings from the spec's cases

- A read of an empty file with explicit bounds returns `invalid_range` (416) from
  the product API; the adapter reports it as is.
- The `files` route pages by path order with an opaque cursor bound to pattern and
  generation; the adapter additionally binds the cursor to the repository and tool,
  and refuses a cursor from another scope before any request.
- `locate` is not part of the pilot, so the "paths only" limitation does not need
  tool text; `find_files` states that it finds files, not symbols.

## R7. CI

`llm_service` already runs `uv sync --locked` and `uv run --locked pytest` as separate
steps in `ci.yml`. A `mcp-server` job copies that shape. Root `ruff check .` covers the
new package. `pyright` is not in CI.

## R8. Open items for the owner

1. Confirm the Principle II reading (ADR-061).
2. Freeze the evaluation protocol rows before implementation tasks begin.
3. Name the first approved generation and review the httpx checkout for credentials
   before any hosted client is pointed at it.
