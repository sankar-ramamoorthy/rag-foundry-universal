# Implementation Plan: MCP Approval Lifecycle

**Spec**: [spec.md](spec.md) | **Issue**: #604 | **Status**: draft; no task list
until the spec and ADR-063 are reviewed.

## Phases and gates

| Phase | Delivers | Entry gate | Exit evidence |
|---|---|---|---|
| Review | spec 031, ADR-063, OD1 to OD4 | now | owner acceptance |
| 0a | store, strict schema, locking, live enforcement, classification, new codes; legacy mode unchanged | review | SC-S1 to S6 tests |
| 0b | command line, confirmation, audit, `doctor` | 0a | SC-U5, U6 |
| 0c | versioned release, `install`, Windows CI, migration notes, README | 0b | SC-U1 to U4 walkthroughs on both platforms |
| 1 | approval inside the session | #605 GO, own spec | human-answer evidence per client |
| 2 | approval management in the Foundry UI | own spec and ADR; authentication for approval writes (#208) | own criteria |
| 3 | follow new generations, opt-in | spec 026 released and verified, and a separate ADR | own criteria |

0a to 0c are separate pull requests. Nothing is released to users before 0c, so
there is no half-migrated state.

## Design notes for planning

- Code stays in `mcp_server/`. New modules: store, platform (paths, lock,
  permissions), audit, command line, capability registry. `tools/common.authorize`
  becomes the single snapshot-based check.
- Tests precede each slice: table-driven invalid stores, two-writer and
  kill-during-write tests, a registry test that enumerates the server's tools,
  and a test that runs every tool and asserts the store and log are untouched.
- Release: a tag per adapter version, installed with `uv tool install` from the
  repository subdirectory. To verify during planning: lockfile handling for tool
  installs, and Windows console entry points over stdio.
- Compatibility: how `doctor` learns the served product API version is to be
  settled. If it needs a new route, that is a Foundry change to raise first.
- Rollback: reinstall the previous version and pass the old `--approval` file,
  which migration never modifies.

## Constitution check

- II, VII: no database or service change; ADRs referenced, not restated.
- III: not applicable. VIII: tests first.
- VI: issue #604. The milestone proposed in the roadmap conflicts with VI and is
  raised there.

## Risks

| Risk | Handling |
|---|---|
| An agent with a shell grants itself access | OD1; stated limit; audit record |
| Text in one approved repository steers reading of another | FR-041 restriction; destination per entry |
| Windows rename fails while a reader holds the file | bounded retry, Windows CI |
| Friction returns through confirmation fatigue after ingestion | show what changed; Phase 3 |
