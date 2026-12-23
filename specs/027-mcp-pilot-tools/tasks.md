---

description: "Task list for the read-only MCP pilot (MCP-1)"
---

# Tasks: Read-only MCP Pilot (MCP-1)

**Input**: Design documents from `/specs/027-mcp-pilot-tools/`

**Tracking Issue**: #571 (parent #570)
**Spec**: `specs/027-mcp-pilot-tools/spec.md`
**Plan**: `specs/027-mcp-pilot-tools/plan.md`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/tools.md

**Tests**: REQUIRED (Constitution Principle VIII). Every implementation task is
preceded by, or paired with, the test task that names the behaviour. No evaluation
evidence is needed (Principle III does not apply).

**Organization**: by user story. Layout and internal structure under
`mcp_server/src/foundry_mcp/` are the implementer's to adjust; the paths below follow
`plan.md`.

## Constitution compliance

Plan passed its Constitution Check (Principle II reading accepted 2026-12-22). No task
crosses a service or database boundary, changes identity, embedding or retrieval, or
adds a Foundry endpoint. If implementation finds that one of the five tools needs a
change to the product API, **stop and return for a design decision** (the handoff's
rule), do not change the contract here.

## Format: `[ID] [P?] [Story] Description`

- **[P]** may run in parallel (different files, no dependency on an unfinished task).
- Paths are relative to the repository root. Never `git add` a directory; never
  `uv sync` in `ingestion_service`; `uv lock`/`uv sync` inside `mcp_server/` only.

## Notes for the implementer (concerns and choices, for review)

1. **Text form doubles the payload.** Clients that ignore structured content read the
   text block, which duplicates the structured form on the wire. FR-024 counts both. T035
   measures real 200-line reads and decides the text form's shape, never the evidence
   budget (research R2).
2. **Failures are returned, not raised.** In SDK 2.x an unhandled exception is masked and
   logged by the SDK. Every failure is an explicit error result built by the adapter
   (FR-026, FR-029; research R1, R9).
3. **Stale answers leak the unapproved generation under two keys.** `current_generation_id`
   (product routes) and `generation_id` (errors passed up from source reads). The failure
   builder is an allow-list for that reason (R9). T010 tests both keys and an unknown key.
4. **Fake Foundry can drift from the real one.** T018 checks the fake against the
   published OpenAPI artifact, and T043 runs the same cases against a real local Foundry
   with a synthetic repository (operator-run, needs the stack up).
5. **Real-client checks are the operator's.** Discovery is possible without a model
   (`claude mcp list` shows connection status; the tools are seen in Claude Code's `/mcp` view and Codex's app-server `mcpServerStatus/list`; `codex mcp list` shows configuration only), but calling a tool through
   a client drives a hosted model. T040 and T041 are the operator's and T041 is authorized separately; a client not
   exercised is reported as untested (SC-007).
6. **Snapshot equivalence** (evaluation-protocol section 2) is evaluation tooling, not
   part of the adapter. It is tracked as optional Phase 9 and does not gate this pilot.

---

## Phase 0: Gates (no code)

- [X] T001 Owner confirmed on 2026-12-23: spec 027 accepted; ADR-061 accepted; evaluation-protocol.md section 7A frozen (with the inconclusive rule and the parity-versus-improvement clarification; 7B deferred); the Principle II reading; SDK selection (`mcp` 2.4.1). Recorded in the PR for #571.
- [X] T002 Branch `feature/571-mcp-pilot` from the merged spec PR on `main`. Record the base commit and confirm `frontend/openapi/product.openapi.json` is still product API 0.11.0 (hash recorded in `mcp_server/tests/contract/PRODUCT_API.sha256`).

**Checkpoint**: implementation starts only after T001.

## Phase 1: Setup

- [X] T003 Create the package: `mcp_server/pyproject.toml` (Python `>=3.12`; `mcp==2.4.1`, `httpx`, `pydantic`; dev `pytest`, `anyio`), `uv lock` inside `mcp_server/`, `mcp_server/README.md` skeleton, `src/foundry_mcp/__init__.py`, `__main__.py`.
- [X] T004 [P] CI job `mcp-server` in `.github/workflows/ci.yml` modelled on the `llm_service` steps (`uv sync --locked`, `uv run --locked pytest`). It must be a required check once green.
- [X] T005 [P] `mcp_server/tests/conftest.py`: fake Foundry over `httpx.MockTransport` that records method, path and query of every request and can inject stale, error, malformed and slow responses; pytest markers `unit`, `contract`, `integration`.
- [X] T006 [P] Synthetic fixture repository in `mcp_server/tests/fixtures/`: nested `pkg/_transports/` files, duplicate file names in different folders, names differing only in case, a withheld file with each reason, a file over 500 lines (for 494-571), an empty file, escaped-Unicode text, a single very long line, a declaration whose owner is on another page, a file with no inventory.
- [X] T007 Confirm the new package passes root `ruff check .` and `scripts/check_private_addresses.py` unchanged.

## Phase 2: Foundational (blocks all stories)

- [X] T008 Tests for the approval record in `mcp_server/tests/unit/test_config.py`: every required field missing or malformed stops start-up and names what is missing; path comes from an environment variable or argument with no default; origin has no path, query, credentials or fragment; UUIDs canonicalised.
- [X] T009 `config.py`: load and validate the approval record (data-model.md).
- [X] T010 Tests for failure construction in `tests/unit/test_errors.py`: fixed adapter messages; `upstream_code` preserved alongside the adapter `code`; allow-listed details only; `current_generation_id`, `generation_id`, `expected_generation_id`, upstream `message`, paths and an unknown key are all dropped; `resource_limit` keeps its numbers; withheld `reason` kept only if in the closed set; a failure never contains source text.
- [X] T011 `errors.py`: build failures from the allow-list; return explicit error results with structured content.
- [X] T012 [P] Tests for input validation in `tests/unit/test_validation.py`: UUIDs, path rules (no absolute, drive, dot segments, backslash, NUL), glob, line bounds, limits, cursor binding to pin, tool and filters.
- [X] T013 [P] `validation.py`: inputs, continuation wrapping, upstream identity (repo, generation, path, envelope) and returned-text digest checks.
- [X] T014 [P] Tests for budgets in `tests/unit/test_budget.py`: UTF-8 bytes of the final serialized result; evidence versus total; structured plus every text block counted together; refusal reports limit, measured size and how to ask for less; nothing clipped; escaped Unicode round-trips with matching digest; a single huge line.
- [X] T015 [P] `budget.py`.
- [X] T016 Tests for the product client in `tests/unit/test_client.py`: one fixed origin; GET only; redirects not followed and a 3xx is `invalid_upstream`; no client-supplied header or URL; per-request time limit; cancellation ends the request; no retry (request count).
- [X] T017 `client.py`: one function per product route.
- [X] T018 [P] Contract tests in `tests/contract/test_product_contract.py`: the five routes exist as GET with the parameters used, and the response fields the adapter reads exist in `frontend/openapi/product.openapi.json`; the fake's bodies validate against the artifact's schemas; fail on drift (compare `PRODUCT_API.sha256`).
- [X] T019 `server.py`: `MCPServer` skeleton, lifecycle, read-only annotations, logging to stderr only. Tests in `tests/integration/test_stdio.py`: a stdio subprocess writes only protocol messages to stdout; logs never contain a path, source text, secret or cursor (planted values).

**Checkpoint**: foundation ready.

## Phase 3: User Story 1 - explore and read exact source (P1) MVP

- [X] T020 [US1] Tests in `tests/integration/test_tools_navigation.py` for the five tools through the in-memory `Client`: defaults and caps (20/50, 20/64, start 1, end start+79, max 200 lines); both line bounds always sent upstream; nullable fields and envelope preserved (readiness carries none, none invented); `source_kind` and digests returned; `next_start_line` and `next_cursor`; original-case paths; nested `pkg/_transports/` found by a recursive glob; duplicate file names; names differing only by case; owner on another page; no inventory and unsupported language reported as `unavailable`, never as empty; an empty-file read reports `invalid_range` as Foundry does.
- [X] T021 [P] [US1] `tools/open_repository.py` (readiness; approved generation and `still_current`).
- [X] T022 [P] [US1] `tools/orient_repository.py`.
- [X] T023 [P] [US1] `tools/find_files.py` (description states `*` within one component, `**` recursive only as a whole component, and that it finds files, not symbols).
- [X] T024 [P] [US1] `tools/list_declarations.py`.
- [X] T025 [US1] `tools/read_source.py` (explicit bounds; digest recomputed).
- [X] T026 [US1] Tests for the citation cases: a range across two pages versus a one-line gap between pages; a direct `494-571` reread returns exactly those 78 lines with matching digest.
- [X] T027 [US1] Test that each tool description contains its limitation sentence (fixture test).

## Phase 4: User Story 2 - a change of generation stops the work (P1)

- [X] T028 [US2] Tests in `tests/integration/test_generation.py`: Foundry turns the generation over between two calls (both error shapes from research R9: product `stale` and source-read `GENERATION_MISMATCH`); the call stops with `approval_superseded` and `upstream_code: stale`; the unapproved generation id appears nowhere in the result; no result from the new generation under the old pin; the adapter never switches; a continuation used with another repository, generation, glob or path is refused before any request.
- [X] T029 [US2] Common generation guard used by every tool; supersession handling in `errors.py`/`server.py`.

## Phase 5: User Story 3 - only the approved repository and generation (P1)

- [X] T030 [US3] Tests in `tests/integration/test_authorization.py`: an unapproved repository or generation is `denied` before any upstream request (the fake records zero), with a message that does not say whether it exists; no tool lists repositories; the registered input schemas contain no URL, header, origin or local path parameter; withheld files stay withheld with Foundry's reason and nothing is read around them.
- [X] T031 [US3] Tests that the recorded upstream requests across the whole suite are only the five GET routes, and that no write, generation, embedding, provider, Ask, Investigate, model, settings, ingestion or gateway route is ever requested (the AC-34 pattern, applied to the adapter).
- [X] T032 [US3] Implement the approval check and denial path; startup refusal for an incomplete record (with T009).

## Phase 6: User Story 4 - bounded, never clipped (P2)

- [X] T033 [US4] Tests in `tests/integration/test_budgets.py`: a range over the evidence budget, a full page over the total, a single huge line and escaped Unicode; each returns whole or `budget_exceeded` with the numbers; no part of the source and no row dropped.
- [X] T034 [US4] Wire `budget.py` into every tool result.
- [X] T035 [US4] Measure real 200-line reads from the fixture (structured plus text) and record the result and the chosen text-form shape in `research.md` (R2). Do not lower the 24 KiB evidence budget.

## Phase 7: User Story 5 - failures reported faithfully and safely (P2)

- [X] T036 [US5] Tests in `tests/integration/test_failures.py`: each product error code; framework validation versus transport errors; a withheld file that Foundry reports like an outage is not described as one; malformed body; mismatched identifier, path or envelope; wrong digest; slow upstream; cancellation; no automatic retry (request count).
- [X] T037 [US5] Implement mapping and the time and cancellation handling in `client.py` and `errors.py`.

## Phase 8: User Story 6 - interoperability with both target clients (P2)

- [X] T038 [US6] `mcp_server/README.md`: exact setup for Claude Code and for Codex (approval record path, command, no network defaults), the approval record format, and what the operator must review first.
- [X] T039 [US6] Model-free client-side reference: the SDK client lists and calls all five tools in `tests/integration` (in memory, against the fake) and lists and calls over a real stdio subprocess in `tests/integration/test_stdio.py` (against an unreachable origin, so calls return `transport_error`). A stdio run against a live HTTP fake is part of T043.
- [X] T040 [US6] (operator) Discovery check with each real client, without a model, against a locally configured server. Run 2026-12-23 on Linux with a synthetic approval: Claude Code 2.1.357 (`claude mcp list` connectivity, then `/mcp` discovery, operator-observed) and Codex 0.179.0 (app-server `mcpServerStatus/list`, independently verified, wire captured). Both discovered all five tools. **Discovery only**: no tool was called, so SC-001 stays open for T041. `codex mcp list` shows config only. See [the report](/DOCS/test_results/2026-12-23-571-t040-discovery.md).
- [ ] T041 [US6] (operator, separately authorized) One call to each tool through Claude Code, then through Codex. Record client version, model destination approved, calls and results. A client not exercised is reported as untested.
  Progress 2026-12-23: Claude Code half run once on httpx (7 calls, correct cited answer); see [the report](/DOCS/test_results/2026-12-23-571-t041-claude-code-httpx-timeout.md). The Codex half is conducted separately by the owner; T041 stays open until it is recorded.

## Phase 9: Evaluation support (optional, after the pilot; not gating)

- [ ] T042 [P] Snapshot-equivalence check per evaluation-protocol section 2 as `scripts/check_snapshot_equivalence.py` with tests against a fake: commit, enumeration, stored-text rules characterised on a fixture (line endings, BOM, final newline), whole-file and paged comparison, unavailable and outside-coverage classification.
- [X] T043 Same cases as the fake, against a real local Foundry holding a synthetic repository: `tests/integration/test_live_foundry.py` (marker `live`, skipped without `FOUNDRY_MCP_LIVE_APPROVAL`). Run 2026-12-23 against an isolated stack (scratch database in the stopped test Postgres container, three services as host processes on private ports, synthetic repository, local embedder), then torn down. 11 passed; with a real re-ingest, the stale case passed. See the completion report.

## Review follow-up (PR #574, Codex review at `3249fe0`)

- [X] R1 Budget: measure the complete JSON-RPC response as sent (`budget.wire_size`), not each form alone; regression tests in `tests/unit/test_budget.py` and a real-bytes check over stdio in `tests/integration/test_wire.py`.
- [X] R2 Contract: the fake validates every body it serves against the artifact's JSON Schemas (types, enums, constants, required, nesting) and was corrected (`source_kind`, `representation`, declaration `coverage`); the validator is shown to reject bad values; the adapter's models are checked against the artifact (`tests/contract`).
- [X] R3 Upstream validation: strict per-route models (`foundry_mcp.models`); unknown upstream fields are dropped so none can occupy `pin` or `ok`; missing required fields, wrong types, enums and constants are `invalid_upstream`; tests in `tests/integration/test_upstream_validation.py`.
- [X] R5 Request id (second review pass): the budget measures the real request id (integer or string of any length), not an assumed worst-case integer; unit and real-stdio regression tests including a 64-character and a 5,000-character string id.
- [X] R4 Continuations: tokens bind filters by digest (size independent of them), carry an upstream cursor of at most 4,096 URL-safe characters, and are never issued unless consumable; regression tests for the 3,306-character case and the largest sizes.

## Phase 10: Polish and completion

- [X] T044 Documentation: `DOCS/status.md` (MCP pilot state), `DOCS/audit/07-Roadmap.md` AG1 line (pointer to spec 027), `DOCS/index.md` entry, ADR-061 status, README mention only if the product description changes (README accuracy policy).
- [X] T045 Run all suites and `ruff check .`; the existing CI jobs stay green; the product OpenAPI artifact is unchanged.
- [X] T046 Completion report under `DOCS/test_results/`: client versions, setup, commands, results, outstanding risks, commit and CI run, and any untested client stated plainly.
- [ ] T047 Open the implementation PR (issue #571); merge only on green CI on the current head.

---

## Dependencies and order

- Phase 0 gates everything. Phase 1 then Phase 2 (T009 depends on T008, and so on in test-then-code pairs).
- US1 (Phase 3) is the MVP and needs Phase 2. US2, US3, US4 and US5 each need US1's tools but are independent of one another. US6 needs the tools; T040 and T041 need the operator.
- T020 before T021-T025; T026 and T027 after T025.
- Parallel: T004, T005, T006; T012-T015; T021-T024.

## MVP scope

Phases 0 to 3: the five tools working end to end against the fake, with the foundation's validation, budgets and failure construction. Phases 4 to 7 complete the guarantees that make it safe to point at a real repository. Do not point it at a real repository (T043, T040, T041) before Phases 4 and 5 pass.

## Not in this task list

MCP-2 and later increments, any Foundry endpoint, any evaluation run, any hosted inference.
