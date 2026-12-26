---

description: "Phase 0a tasks for the MCP approval lifecycle"
---

# Tasks: MCP Approval Lifecycle, Phase 0a

**Input**: [spec.md](spec.md), [plan.md](plan.md), [data-model.md](data-model.md)

**Tracking Issue**: #604

**Phase 0a delivers**: the store, its strict schema and locking, live
enforcement, effective scope, tool classification and the two new codes. It
delivers **no command** that writes the store. 0b adds commands, confirmation,
audit and `doctor`; 0c adds installation, defaults and the release. Nothing is
released until all three are done and Phase 0 is verified as a whole.

**Tests**: required (Constitution VIII). Each test task precedes its
implementation task and must fail first.

## Constitution Compliance

No service, database, product API, identity, retrieval or embedding change. All
work is in `mcp_server/` plus one CI job. ADR-061 and ADR-063 govern.

## Implementation boundaries

- **May change**: `mcp_server/`, `.github/workflows/ci.yml`, `specs/031-*`.
- **May not change**: any Foundry service, `shared/`, `migrations/`,
  `frontend/openapi/`, `README.md` files (0c), `mcp==2.4.1`, or the dependency
  list. Locking and permissions use the standard library.
- **Legacy behaviour is untouched until 0c.** The store is used only when
  `--store PATH` is passed. With `--approval` or `FOUNDRY_MCP_APPROVAL` the
  adapter behaves as today, with eight tools; with neither it still refuses to
  start. The pilot runs from a source checkout, so merging 0a must not change it.
- **The ninth tool is registered only in store mode** until 0c (FR-033).
- **No writer is reachable by a user.** `store.py` has write functions for tests
  and for 0b, and no tool or entry point calls them.
- No real approval record, store or client configuration is created on any
  machine. Tests use temporary directories and `tests/fake_foundry.py`.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add job `mcp-server-windows` to `.github/workflows/ci.yml` on `windows-latest`, running `uv run --locked pytest tests/unit/test_host.py tests/unit/test_store.py -q` in `mcp_server` (brought forward from 0c so platform code is never unverified; the full Windows run stays in 0c)
- [X] T002 [P] Extend `mcp_server/tests/fake_foundry.py` so one `FakeFoundry` serves several repositories, each with its own id, current generation, files and readiness; existing single-repository behaviour and existing tests unchanged
- [X] T003 [P] Add `store_data()` and `store_entry()` builders to `mcp_server/tests/store_helpers.py`, following [data-model.md](data-model.md)

## Phase 2: Foundational (blocks all stories)

- [X] T004 Write `mcp_server/tests/unit/test_host.py`: default store path under `XDG_CONFIG_HOME` and `LOCALAPPDATA`; explicit path wins; a lock held by another process times out; atomic replace never exposes partial content to a concurrent reader; on POSIX a store writable by group or others, or owned by another user, is unsafe (FR-010, FR-013, FR-014, FR-016, FR-082)
- [X] T005 Implement `mcp_server/src/foundry_mcp/host.py`: the only module with platform branches (paths, bounded exclusive lock with `fcntl` or `msvcrt`, write-flush-rename with bounded retry on Windows, permission check) until T004 passes on Linux and Windows
- [X] T006 Write `mcp_server/tests/unit/test_store.py`: a table with one case per invalid input (unknown, missing and wrong-typed field at both levels; duplicate alias, former alias or repository; unsupported or newer schema version; bad origin, UUID, capability set, empty client list, `revoked_at` mismatch; truncated JSON; missing, unreadable or unsafe file), each rejecting the whole store; writer adds one revision and sets `last_change_id`; a change is abandoned if the affected entry differs from the one expected; changing the origin revokes every entry; an alias is never given to a second repository (FR-011, FR-012, FR-014, FR-015, FR-017, FR-018, FR-081, SC-S4)
- [X] T007 Implement `mcp_server/src/foundry_mcp/store.py`: strict parse per data-model.md, `read_store()` with bounded local retry only, and `write_store()` under the lock, until T006 passes
- [X] T008 [P] Write `mcp_server/tests/unit/test_registry.py`: every tool the server registers has exactly one class in the registry and every registry name is registered, in both modes; an unclassified tool is refused at dispatch (FR-030, FR-031)
- [X] T009 Implement `mcp_server/src/foundry_mcp/registry.py` with the classes `approval_status`, `content` and `structure` exactly as the FR-031 table, and make `_respond` in `mcp_server/src/foundry_mcp/server.py` take the tool name and refuse a name without a class (FR-030 to FR-032)
- [X] T010 [P] Write `mcp_server/tests/unit/test_scope.py`: effective scope over state, alias restriction and client binding, including a client that reports no name; a restricted or unbound entry is indistinguishable from an absent one (FR-040, FR-041, FR-044)
- [X] T011 Implement `mcp_server/src/foundry_mcp/scope.py` (pure functions over a parsed store, a restriction and a client name) until T010 passes
- [X] T012 Add `approval_revoked` and `approvals_invalid` with fixed message and recovery text to `mcp_server/src/foundry_mcp/errors.py`, with cases in `mcp_server/tests/unit/test_errors.py`; recovery text holds no identifier and only an alias passed by the caller of the builder (FR-050, FR-054)

**Checkpoint**: store, scope and classification work without the server.

## Phase 3: User Story 1 - Configure once, approve by name (P1)

**Goal**: a running adapter serves a newly stored approval on the next call.
**Independent test**: start with an empty store, write an entry, read, no restart.

- [X] T013 [US1] Write `mcp_server/tests/integration/test_store_enforcement.py`: empty store starts, offers nine tools and denies every evidence tool with no upstream request and a recovery naming the approve command; an entry written while the server runs is served on the next call; each call reads the store once before any request; `--store` with `--approval` is a startup error (FR-020, FR-021, FR-091)
- [X] T014 [US1] In `mcp_server/src/foundry_mcp/__main__.py` add `--store PATH` and `--alias NAME` (repeatable; empty is a startup error), keeping today's behaviour otherwise (FR-041, FR-043, FR-090)
- [X] T015 [US1] Introduce a per-call authorisation in `mcp_server/src/foundry_mcp/tools/common.py` with two sources, legacy record and store: it reads the store, reads the client name from `ctx.request_context.session.client_params`, applies scope, checks generation and capability, and returns a grant that `pin()` uses. Legacy mode returns today's codes. Replace `require_structural_approval` in `mcp_server/src/foundry_mcp/tools/find_symbols.py` and `trace_symbol.py` and `get_relationships.py` with the same check, keeping the structural message (FR-020 to FR-023, FR-031, FR-093)
- [X] T016 [US1] Build one `ProductClient` per store origin in `mcp_server/src/foundry_mcp/server.py`, replacing it when the stored origin changes (FR-015)

**Checkpoint**: one stored repository is served live.

## Phase 4: User Story 2 - Switch without restarting (P1)

**Goal**: several repositories in one session, discoverable within scope.
**Independent test**: read A, B, C, A in one session.

- [X] T017 [P] [US2] Write `mcp_server/tests/integration/test_switching.py`: A, B, C, A in one session with no restart and every pin matching its repository (SC-U3); a cursor from A is refused on B (FR-022); `open_repository` without alias opens the only entry and asks for the listing when there are several (FR-043)
- [X] T018 [P] [US2] Write `mcp_server/tests/integration/test_discovery.py`: the listing returns only alias, repository, generation, commit and capabilities of entries in scope, makes no upstream request, pages at 20 with maximum 50 under the existing budgets, and refuses a cursor after the store revision or scope changes; with a registration restricted to one of two aliases, every one of the nine tools answers for the other exactly as for a never-approved one; the same for an unbound client (FR-040 to FR-042, FR-044, FR-045, SC-S2, SC-S7)
- [X] T019 [US2] Implement `mcp_server/src/foundry_mcp/tools/list_approved_repositories.py` and register it in `server.py` in store mode only (FR-040, FR-045)
- [X] T020 [US2] Resolve aliases against effective scope in `mcp_server/src/foundry_mcp/tools/open_repository.py`, and remember per process which aliases were served and at which first generation (FR-043, FR-052)

**Checkpoint**: SC-U3 and SC-S7 hold.

## Phase 5: User Story 3 - Renew after re-ingestion (P1)

**Goal**: an old snapshot is refused, never redirected.
**Independent test**: advance the fake's generation, then change the entry.

- [X] T021 [US3] Write `mcp_server/tests/integration/test_renewal.py`: after the fake moves on, open reports `still_current: false` with the renewal command and no identifier or commit of the new generation; after the entry is renewed, calls with the old pair get `approval_superseded` and no upstream request, and open says the approved generation changed since this session first opened it; a repository with no ready generation is reported at open as `upstream` with `upstream_code` `unavailable` (FR-021, FR-023, FR-024, FR-050, FR-051, SC-S3)
- [X] T022 [US3] Implement those results in `mcp_server/src/foundry_mcp/tools/common.py` and `open_repository.py` until T021 passes

**Checkpoint**: no call obtains an unapproved generation.

## Phase 6: User Story 4 - Revoke and diagnose (P2)

**Goal**: revocation and damage deny. The commands themselves are 0b.
**Independent test**: change or damage the store while the server runs.

- [X] T023 [P] [US4] Write `mcp_server/tests/integration/test_revocation.py`: a revoked entry is refused on the next call; `approval_revoked` only to a caller presenting its identifiers or an alias already served, within restriction and binding, otherwise `denied`; while an upstream request is held open, revoking, narrowing or renewing the entry discards that result, for a success and for an upstream failure (FR-025, FR-052, SC-S3)
- [X] T024 [P] [US4] Write `mcp_server/tests/integration/test_invalid_store.py`: each invalid store from T006 makes every one of the nine tools answer `approvals_invalid` or deny, with no upstream request and no store content in the message or log (FR-017, FR-054, SC-S4)
- [X] T025 [US4] Implement the revoked handling and the final re-check before a result is returned, in `mcp_server/src/foundry_mcp/server.py` and `tools/common.py`, until T023 and T024 pass (FR-025, FR-026)

## Phase 7: Cross-cutting

- [X] T026 [P] Write `mcp_server/tests/integration/test_no_writes.py`: run every tool, successfully and failing, and assert the store directory's names, bytes and modification times are unchanged (FR-001, SC-S1)
- [X] T027 [P] Write `mcp_server/tests/integration/test_failure_table.py`: one test per row of the FR-050 table, asserting code, `upstream_code` and next step, and that no failure carries an unapproved identifier or commit (FR-050, FR-054, SC-U6)
- [X] T028 [P] Add a `--store` stdio session to `mcp_server/tests/integration/test_stdio.py` as a new test: nine tools, nothing planted in the log (spec 027 FR-028)
- [X] T029 Run `uv run --locked pytest tests -q` and confirm that no existing test was edited (`git diff origin/main -- mcp_server/tests` shows only new tests, new helpers, T002 and T028), then record in this file the counts and the Windows job result (SC-S5)

## Traceability

| Requirement | Test | Tasks |
|---|---|---|
| FR-001 | `test_no_writes.py` | T026 |
| FR-010, FR-013, FR-016, FR-082 | `test_host.py` | T004, T005 |
| FR-011, FR-012, FR-081 | `test_store.py` | T006, T007 |
| FR-014, FR-015, FR-018 | `test_store.py` (writer rules) | T006, T007, T016 |
| FR-017 | `test_store.py`, `test_invalid_store.py` | T006, T024 |
| FR-020, FR-021 | `test_store_enforcement.py` | T013, T015 |
| FR-022, FR-023 | `test_switching.py` | T017, T015 |
| FR-024 | `test_renewal.py` | T021, T022 |
| FR-025 | `test_revocation.py` | T023, T025 |
| FR-026 (delivered evidence) | wording only; no behaviour to test in 0a | 0b |
| FR-030, FR-031, FR-032 | `test_registry.py` | T008, T009 |
| FR-033 (nine tools, store mode) | `test_store_enforcement.py`, `test_stdio.py` | T013, T019, T028 |
| FR-040, FR-041, FR-042, FR-044, FR-045 | `test_scope.py`, `test_discovery.py` | T010, T011, T018, T019 |
| FR-043 | `test_switching.py` | T017, T020 |
| FR-050, FR-051 | `test_failure_table.py`, `test_renewal.py` | T027, T021 |
| FR-052 | `test_revocation.py` | T023, T025 |
| FR-054 | `test_errors.py`, `test_failure_table.py` | T012, T027 |
| FR-090 | every existing test, unedited | T029 |
| FR-091 (both forms is an error) | `test_store_enforcement.py` | T013, T014 |
| FR-093 | existing contract, budget and validation tests | T029 |

| Criterion | Test | Tasks |
|---|---|---|
| SC-U3 | `test_switching.py` | T017 |
| SC-U6 | `test_failure_table.py` | T027 |
| SC-S1 | `test_no_writes.py` | T026 |
| SC-S2, SC-S7 | `test_discovery.py` | T018 |
| SC-S3 | `test_renewal.py`, `test_revocation.py` | T021, T023 |
| SC-S4 | `test_store.py`, `test_invalid_store.py` | T006, T024 |
| SC-S5 | existing suite | T029 |

**Not in 0a**: FR-002 to FR-004, FR-046, FR-053, FR-060 to FR-064, FR-070,
FR-091 `import`, SC-U5, SC-S6, SC-S8 (0b); FR-071, FR-080, FR-083, FR-044's
default binding, SC-U1, U2, U4, U7, U8, U9 (0c). FR-092 needs no work.

## Completion criteria

Phase 0a is complete when all of these hold:

1. T001 to T029 are checked, and every test named above exists and passes.
2. All required CI jobs pass on the pull request's head, including
   `mcp-server-windows`.
3. No existing test was edited, and legacy invocations behave as before
   (eight tools, same codes, refusal to start with no approval).
4. Nothing outside the "May change" list differs from `main`.
5. No user-reachable path writes the store.

Completion is not release. It activates no amendment to specs 027 or 028.

## Dependencies and order

Setup, then Foundational (T004 before T005, T006 before T007, and T005 before
T007), then US1. US2, US3 and US4 each need US1 and are otherwise independent.
T009 precedes T019. Phase 7 comes last.

**Parallel**: T002 and T003; T008 and T010; T017 and T018; T023 and T024; T026
to T028.

**First useful slice**: Phases 1 to 3.

## Verified before starting

- The client's reported name is readable during a tool call, through
  `ctx.request_context.session.client_params.client_info.name`, with `mcp==2.4.1`
  in current and legacy protocol modes. An SDK client that sets no name reports
  `mcp`. The names Claude Code and Codex report are **not yet observed**; 0c
  records them before binding by default.
- The existing adapter suite passes on `main`: 596 passed, 12 skipped.

## Implementation record (2026-12-25)

- Linux: `uv run --locked pytest tests -q` in `mcp_server`: 926 passed, 12
  skipped (before this work: 596 passed, 12 skipped).
- No existing test function was edited. Existing test files changed only by
  additions: `test_errors.py` (T012), `test_stdio.py` (T028), `conftest.py` (a
  `runtime` fixture) and `fake_foundry.py` (T002).
- Disabling the final re-check, client binding, the generation check or the
  unknown-field rule each made tests fail.
- **T001, 2026-12-26**: `mcp-server-windows` was added once the token had
  `workflow` scope, and passed on Windows Server 2025 at `4a50797`: `test_host.py`
  and `test_store.py`, 100 passed, 7 skipped (the POSIX-only tests). The same two
  files on Linux: 107 passed. All eight CI jobs passed on that commit.
- **T029, 2026-12-26**, after merging `main`: 926 passed, 12 skipped. The only
  changes to existing test files are T002, T012, T028 and the `runtime` fixture.
- **Owner ruling, 2026-12-25**: the Windows verification requirement stays. Once
  it passes, Phase 0a is completed and work proceeds toward Phase 0b.

### Choices made where the documents left room

The owner accepted the missing-store code and the FR-025 reading on 2026-12-25.

- **Missing store** denies with `approvals_invalid` (FR-017). Its next step
  names both `doctor` and `approve`, which covers a first run (user story 1). A
  valid store with no entries denies with `denied`.
- **"Already served" (FR-052, FR-054)** means an alias this process has listed
  or returned a result under. A caller who holds a revoked entry's identifiers
  but was never given its alias gets `approval_revoked` with `<name>`.
- **FR-025** discards a result when capabilities change in either direction, or
  the Foundry origin changes, not only when access narrows.
- A legacy server offers eight of the nine classified tools.
- In store mode `open_repository` adds `changed_since_first_open`, and
  `next_step` when `still_current` is false. Legacy results are unchanged.
