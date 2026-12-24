---
title: "MCP-1 pilot (#571): completion report"
date: 2026-12-23
type: test_result
status: current
summary: "MCP-1 passed offline, isolated live and real-client checks. Both Claude Code and Codex used all five tools."
tags: [mcp, ag1, verification]
related:
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[ADR-061](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md)"
---

# MCP-1 pilot: completion report

Issue #571 (parent #570), Phase 6 A, roadmap AG1. Package: `mcp_server/`. Product API
0.11.0 (artifact SHA-256 prefix `67ee80de3ece`). First report at `3249fe0`; revised after
the independent review of PR #574 (four findings, all confirmed and fixed).

## Review findings and what was done

| # | Finding | Cause | Fix | Regression evidence |
|---|---|---|---|---|
| 1 | FR-024 undercounts the response: an escape-heavy read gave 73,023 bytes against 65,536 | the structured form and the text block were measured separately; the text block is the same JSON carried as a *string inside the message*, so its quotes, backslashes and newlines are escaped again on the wire | the total is the complete JSON-RPC response as the SDK writes it (`budget.wire_size`, same call and options as the stdio transport, worst-case request id) | unit test where the old measure accepted and the true size is over; stdio test comparing the measure with the real line (39,159 bytes real, 39,201 measured); a 200-line quote-heavy read (evidence 24,402) is now refused at 74,535 |
| 2 | The fake served `source_kind="source"` and `representation="exact"`, which the API cannot | the contract test checked field names and presence, not types, enums or constants | the fake validates every body it serves against the artifact's JSON Schemas and was corrected; the validator is shown to reject 12 bad shapes; the adapter's models are compared with the artifact (fields, required, nullability, enums, constants) | `tests/contract/test_product_contract.py` |
| 3 | An upstream `pin` could overwrite the approved pin; missing evidence fields could pass | bodies were passed through as dicts and merged with the adapter's fields | strict per-route models (`foundry_mcp.models`): only declared fields pass, adapter-owned fields are written last, missing or wrongly typed or out-of-enum fields are `invalid_upstream` | `tests/integration/test_upstream_validation.py` (72 cases: every required field of every route and nested object, derived from the artifact, plus wrong types, enums and constants) |
| 4 | A valid 3,306-character upstream cursor became a 4,588-character token the adapter then refused | the token embedded the filters and had a 4,096 cap shared with Foundry's cursor | the token binds filters by digest, so its size does not depend on them; an upstream cursor must be at most 4,096 URL-safe characters (Foundry's own cap); a token is never issued unless the adapter can consume it | the 3,306 case, the largest cursor with the largest filters, refusal at issue, and an end-to-end continuation |

## Second-pass finding: the request id (review of `de3687f`)

JSON-RPC lets a client choose an integer **or string** request id of any length, and the id
is part of the response. The first fix assumed a worst-case 19-digit integer, which
undercounts a longer string id: a real stdio run with a 64-character string id measured
65,557 bytes on the wire against 65,534 calculated (over the 65,536 limit). The fix is narrow
and exact: the tools receive the SDK's request context, the budget measures the response
with **the real id of the request it answers** (`budget.wire_size(result, request_id)`), and
the context parameter is not part of any tool's input schema. Regression evidence: unit tests
that the id's bytes are counted and that a result at the limit for a small id is refused for a
64-character or 5,000-character string id; and real stdio runs with ids `7`, `"5"`, a
64-character and a 5,000-character string, each sized to the limit for that id, asserting the
actual line is within 64 KiB and the measure is at most 40 bytes above it (the slack is a
default-valued field the dump counts and the transport omits). Run against the previous
behavior (mutation), three of those wire tests fail.

## What was verified

`cd mcp_server && uv run --locked pytest tests -q`: **301 passed, 12 skipped** (the skips
are the live tests, which need a running Foundry). `ruff check .` and
`scripts/check_private_addresses.py` pass; pyright reports **0 errors** on `mcp_server`
with its own interpreter (the repo-wide hook baseline is #520 and the commit used the
owner-approved one-time skip).

## T043: isolated live run (2026-12-23)

An isolated stack on this machine: a scratch database created inside the *stopped test*
Postgres container (`ingestion-db-test`, port 5433), migrated to head; the vector store,
ingestion and orchestrator services run as host processes on private ports; the local
Ollama embedder; a synthetic 13-file git repository outside the project tree (nested
`_transports`-style directories, duplicate file names, a 300-line file, Unicode, a
`.env`, a file holding a token-shaped string). `ingestion-db` (5434) was not touched. After
the run the processes were stopped, the scratch database dropped and the test container
stopped.

Results: **11 passed** against the real product API: open, orient, nested and paged
`find_files` (no duplicates across pages), `list_declarations` coverage, and `read_source`
for five files **equal to the checkout** (a range in the middle, a continuation to the end
with `total_lines`, escaped and real Unicode through the whole stack, quotes), the
digest, and denial of another generation. Then a **real re-ingest** produced a new
generation and the stale test passed: all four evidence tools returned
`approval_superseded` with `upstream_code: stale`, and no generation identifier other than
the approved one appeared anywhere in any result. The real stale bodies had the two shapes
the allow-list was built for (`orient`: `current_generation_id`; `files`, `declarations`,
`source`: `generation_id` plus `expected_generation_id`).

### Observed on the real Foundry (not visible to the fake)

- **Stored text has LF line endings** even when the checkout has CRLF (observed on files
  written with CRLF). The snapshot-equivalence procedure in the frozen evaluation protocol
  (section 2, step 4) says to characterise this; it is now characterised: compare after
  CRLF to LF. The frozen protocol was **not** edited; this goes into its next dated version.
- **`.env` was not listed** at all (outside indexed coverage, or hidden); the 12 other files
  were `available`.
- **A code file containing a token-shaped string (`pkg/fake_token.py`) was listed as
  available and readable.** Credential screening for source code is not built (#548, parked),
  so the adapter will serve such a file; the README tells the operator to review the checkout
  first. This is the known gap, now demonstrated through the adapter, not a new defect.
- `ProductSource.source_kind` came back as `code` / `documentation`, and `representation`
  as `stored_source`, matching the artifact.

## Real clients (T040 and T041, 2026-12-23)

[Model-free discovery](/DOCS/test_results/2026-12-23-571-t040-discovery.md)
passed for Claude Code 2.1.357 and Codex 0.179.0. The owner then authorized
each hosted investigation separately. Both clients discovered and called
all five tools on the same HTTPX generation with the same prompt (SC-001).
Both cited the correct class and fields. Each report includes the setup,
tool results and a separate check against the pinned checkout.

| Client | Hosted destination | Successful calls |
|---|---|---|
| [Claude Code 2.1.357](/DOCS/test_results/2026-12-23-571-t041-claude-code-httpx-timeout.md) | Anthropic `claude-sonnet-5-6` | 7 of 7 |
| [Codex CLI 0.180.0](/DOCS/test_results/2026-12-23-571-t041-codex-httpx-timeout.md) | OpenAI `gpt-6.3-astra` | 5 of 5 |

## Limits

- Only T041 used hosted inference. T043 used a local embedder and a synthetic repository.
- **No claim of benefit to an agent.** MCP-1 is an interoperability and evidence pilot; the
  AG1 improvement gate is MCP-4.
- Optional T042 (snapshot-equivalence tooling) is not built.
- The live tests are not in CI (they need a running stack); they are documented in
  `mcp_server/README.md` and skip without it.
