# Research: Read-only MCP Pilot

Verified against package metadata and the repository at commit `0e86ce2` on
2026-12-22. Nothing was installed into the repository.

## R1. Which MCP SDK release

**Owner direction (2026-12-22):** prefer the official stable 2.x line; select and lock
the exact release after a small compatibility check; falling back to 1.30.0 is
acceptable with documented evidence.

**Facts (wheel metadata, installed in a scratch environment outside the repository):**

| Release | Requires Python | Latest protocol | Notable dependencies |
|---|---|---|---|
| `mcp 2.4.1` (latest) | >=3.11 | `2026-07-28` (negotiates down; default `2025-03-26`) | `mcp-types==2.4.1`, `httpx2` (Tom Christie, github.com/pydantic/httpx2), `pydantic>=2.12`, OpenTelemetry API |
| `mcp 1.30.0` (last 1.x) | >=3.10 | `2025-11-25` | `httpx>=0.27.1,<1.0`, `pydantic>=2.11` |

**Compatibility check, run 2026-12-22 on Python 3.12.0 / Windows (scratch only):**

- A `mcp 2.4.1` stdio server (`MCPServer`, read-only tool annotations, structured
  output) was called by a **1.30.0 client** over stdio. Initialization negotiated
  `2025-11-25`, both tools were listed with `readOnlyHint` and an output schema, a
  structured call round-tripped `é€😀` exactly in both the structured and text blocks
  (checked by equality, not by eye), and an `isError` result came back.
  The same script against a 1.30.0 server gave the same results.
- The 2.x in-memory `Client(server)` call worked. This replaces 1.x's
  `create_connected_server_and_client_session` for tests.
- `httpx` 0.29 and the SDK's `httpx2` install side by side without conflict.
- 2.x masks an unhandled tool exception as `Error executing tool <name>` and logs it;
  1.x includes the exception text. Either way the adapter should **return** an explicit
  `CallToolResult(is_error=True, structured_content=...)` for every failure, which
  works in 2.x as written and keeps wording and logging under our control.

**Decision: lock the `mcp` 2.x line, release `2.4.1`, exact version pinned by `uv.lock`.**
The adapter keeps using `httpx` (as the rest of this repository does) and does not
depend on the SDK's internal HTTP client.

**Not verified, and why:** that Claude Code 2.1.353 and codex-cli 0.178.0 (the versions
on this machine) discover and call the tools. Doing so means adding the server to their
configuration and driving a model, which is outside this instruction (no hosted
inference). It is tasks T040 and T041 for the operator, with the SDK-level negotiation result
above as the expectation: a 2.x server answered a 2025-11-25 client.

**Update 2026-12-23 (T040):** Claude Code 2.1.357 and Codex 0.179.0 each discovered all five tools
under 2.4.1 with no model, both at protocol 2026-07-28 (discovery only; calls are T041). The pin
fallback was not needed. See the [T040 report](/DOCS/test_results/2026-12-23-571-t040-discovery.md).

**Fallback:** if either client cannot discover or call the tools under 2.4.1, pin
`mcp==1.30.0`, record the client output as the evidence, and keep the tool code behind
a thin registration module so the change is a few lines (names differ: `MCPServer` and
`Client` in 2.x, `FastMCP` and `ClientSession` in 1.x).

**Supply chain note:** 2.x adds `httpx2` and `mcp-types` to the lock. Review the lock
diff at each upgrade.

## R2. Structured output and the text form

MCP clients differ in whether they read `structuredContent`. The SDK serialises a
structured result into a text block as well, for older clients. That duplicates the
payload on the wire.

**Decision**: measure the total budget over everything sent (spec FR-024). Design the
text form as the same JSON, unmodified, unless measurement in the first fixtures shows
the doubling makes a legitimate 200-line read impossible within 64 KiB; then the plan
changes the shape of the text form, never the evidence budget.

**Measured (2026-12-23, `mcp_server`, T035; re-measured after the review of PR #574).**
The first measurement counted the structured form and the text block separately and
undercounted: the text block is the structured JSON carried *as a string inside the
response message*, so every quote, backslash and newline in it is escaped a second time on
the wire. The total budget is now measured on the complete JSON-RPC response exactly as the
SDK's stdio transport writes it (`budget.wire_size`), and a test compares that measure with
the real bytes of a real stdio process. The measure uses the real id of the request being
answered (JSON-RPC ids may be integers or strings of any length) and is at most 40 bytes above
the truth. 200-line reads, evidence = the serialized text:

| Content (200 lines) | Width | Evidence bytes | Outcome |
|---|---|---|---|
| plain | 60 | 12,402 | fits, 26,535 on the wire |
| plain | 100 | 20,402 | fits, 42,535 |
| plain | 120 | 24,402 | fits, 50,535 |
| plain | 125 | 25,402 | refused: evidence over 24,576 |
| quotes only | 60 | 24,402 | **refused: total, 74,535 over 65,536** (the review's case) |

For ordinary text the **evidence budget binds first** (about 120 characters per line over
200 lines). For escape-heavy text (many quotes or backslashes) the **total** binds first,
because the doubled form is escaped twice; such a read is refused with the measured size and
told to ask for fewer lines. **Decision: keep the text form as the same JSON, and keep both
budgets as specified.** A possible later improvement, not made here, is a text form that
carries the source unescaped; it would change the contract and needs the owner.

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
  and refuses a cursor from another pin before any request.
- `locate` is not part of the pilot, so the "paths only" limitation does not need
  tool text; `find_files` states that it finds files, not symbols.

## R7. CI

`llm_service` already runs `uv sync --locked` and `uv run --locked pytest` as separate
steps in `ci.yml`. A `mcp-server` job copies that shape. Root `ruff check .` covers the
new package. `pyright` is not in CI.

## R8. Open items for the owner

1. Confirm the Principle II reading (ADR-061).
2. Confirm the evaluation protocol's experimental design (section 7A) before implementation begins; section 7B can wait.
3. Name the first approved generation and review the httpx checkout for credentials
   before any hosted client is pointed at it.

## R9. What Foundry's errors carry (verified at `0e86ce2`)

- Source reads that hit a generation change raise `GENERATION_MISMATCH` with
  `expected_generation_id` and **`generation_id` set to the actual current generation**
  (`ingestion_service/src/core/source_navigation.py`, around line 222).
- The product API's own stale errors (`orient`, `ask`, `investigate`) carry
  **`current_generation_id`** instead (`product_routes._stale`).
- `_from_ingestion_body` copies the ingestion `details` dict into the product error
  unchanged, so a stale answer through `files`, `declarations` or `source` exposes the
  current, unapproved generation under the key `generation_id`.

So there are two shapes, and stripping only `current_generation_id` would leave a leak.
The adapter builds failures from an allow-list instead of filtering a deny-list
(data-model.md, ToolFailure).

## R10. Snapshot equivalence facts (verified at `0e86ce2`)

- `text_sha256` is the SHA-256 of the UTF-8 bytes of the stored text and is returned
  only when one response holds the complete file; a paged read returns only
  `returned_text_sha256` for that page.
- A whole-file read of more than 128 KiB is refused (`READ_TOO_LARGE`), so large files
  can only be verified page by page.
- Files Foundry does not hold as text (credentials, secret names, links, not text,
  too large) are listed as unavailable with a reason, and files outside indexed
  coverage (for example dot-directories and unsupported types) are not listed.
These facts drive the equivalence procedure in `evaluation-protocol.md` section 2.
