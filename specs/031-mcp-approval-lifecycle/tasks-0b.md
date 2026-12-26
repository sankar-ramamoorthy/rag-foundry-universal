---
description: "Phase 0b tasks for the MCP approval lifecycle"
---

# Tasks: MCP Approval Lifecycle, Phase 0b

**Input**: [spec.md](spec.md), [plan.md](plan.md), [data-model.md](data-model.md)

**Tracking Issue**: #604

**Phase 0b delivers**: the commands `approve`, `list`, `revoke`, `import`,
`doctor` and `history`; typed confirmation; the audit log; and the writer
ordering between them. `install`, default client binding, the versioned release
and the README are 0c. Nothing is released until 0c is done and Phase 0 is
verified as a whole.

**Tests**: required (Constitution VIII). Each slice is written test-first.

## Implementation boundaries

- **May change**: `mcp_server/`, `specs/031-*`, and the files the
  `mcp-server-windows` job runs.
- **May not change**: any Foundry service, `shared/`, `migrations/`,
  `frontend/openapi/`, `README.md` files (0c), `mcp==2.4.1`, or the dependency
  list.
- **Server behaviour is unchanged.** `--approval` and `--store` start the server
  as in 0a. A command is recognised only as the first argument.
- **No MCP tool writes** (FR-001). Only the command line imports the writer.
- Commands read Foundry only through existing product API `GET` routes.
- No real approval record, store or client configuration is created on any
  machine. Tests use temporary directories and `tests/fake_foundry.py`.

## Tasks

- [X] T001 Tests for the audit log in `mcp_server/tests/unit/test_audit.py`: record fields and nothing else (FR-060), owner-only file, truncated final line tolerated and reported, settling an intent as `applied`, `not_applied` or `unknown` (FR-062)
- [X] T002 Implement `mcp_server/src/foundry_mcp/audit.py`, with the append in `host.py` (FR-082)
- [X] T003 Tests for the writer in `mcp_server/tests/unit/test_changes.py`: order of FR-061, abandonment on a changed entry or generation (FR-014), failed replace recorded `not_applied`, unwritable audit refusing a grant and allowing a revocation (FR-063), origin change revoking every entry (FR-015), a killed writer (SC-S6)
- [X] T004 Implement `mcp_server/src/foundry_mcp/changes.py`, sharing the entry rules of `store.put_entry`
- [X] T005 Tests for what needs confirmation in `mcp_server/tests/unit/test_grants.py`: each widening of FR-002, narrowing and revoking needing none (FR-003), removal of a client binding (FR-046), renewal keeping the binding (FR-044, SC-S8)
- [X] T006 Implement `mcp_server/src/foundry_mcp/grants.py` (pure decisions)
- [X] T007 Tests for the commands in `mcp_server/tests/integration/test_cli.py`: summary fields (FR-070), ambiguous name refused, confirmation only from a terminal, no flag, variable or pipe supplying it (FR-002), `list`, `revoke` notice (FR-026), `import` leaving the file unchanged (FR-091), `history` never showing an unsettled intent as a grant, server entry points unchanged
- [X] T008 Implement `mcp_server/src/foundry_mcp/cli.py` and `lookup.py`, and dispatch from `__main__.py`
- [X] T009 Tests for `doctor` in `mcp_server/tests/integration/test_doctor.py`: each check of FR-053, no unapproved generation or commit printed, restriction and client view, legacy unknown fields (ruling OD3)
- [X] T010 Implement `mcp_server/src/foundry_mcp/doctor.py`
- [X] T011 Test in `mcp_server/tests/integration/test_revoke_running.py` that a running server refuses the next call after `revoke` returns (SC-U5)
- [X] T012 Run the whole `mcp_server` suite; record the counts and the Linux and Windows job results here

## Traceability

| Requirement | Test |
|---|---|
| FR-001 | `test_no_writes.py` (0a), `test_cli.py` |
| FR-002 to FR-004, FR-046 | `test_grants.py`, `test_cli.py` |
| FR-014, FR-015 | `test_changes.py` |
| FR-018, FR-044 | `test_grants.py`, `test_changes.py` |
| FR-025, SC-U5 | `test_revoke_running.py` |
| FR-026, FR-070, FR-090, FR-091 | `test_cli.py` |
| FR-053 | `test_doctor.py` |
| FR-054 | `test_doctor.py`, `test_cli.py` |
| FR-060 to FR-064 | `test_audit.py`, `test_changes.py` |
| SC-S6 | `test_changes.py` |
| SC-S8 | `test_grants.py`, `test_cli.py` |

`install` (FR-071) and FR-044's default binding are 0c.

## Completion criteria

1. T001 to T012 are checked and every named test passes.
2. All CI jobs pass on the pull request's head, including `mcp-server-windows`.
3. No existing test function was edited.
4. Nothing outside the "May change" list differs from the 0a branch.

## Choices made where the documents left room

- **`--repo REPO_ID`** resolves an ambiguous name. FR-070 says an ambiguous name
  is refused; without this the user could not proceed.
- **An approval name is accepted as the name** given to `approve`, because
  recovery messages name approvals (FR-054).
- **Renaming** an approval needs confirmation: a registration restricted by
  alias could start serving it.
- **Clients**: with no `install` yet, a first approval must say `--client` or
  `--any-client`. Default binding is 0c.
- **First use** needs `--origin`; nothing is assumed about where Foundry is.
- **Served product API version** is not determined by `doctor`; it checks that
  answers have the expected form. See the plan's note on 0c.
- **Confirmation** needs both input and output to be a terminal, and the
  approval's name typed in full.

## Implementation record (2026-12-26)

- Linux: `uv run --locked pytest tests -q` in `mcp_server`: 995 passed, 12
  skipped (0a: 926).
- Windows Server 2025 at `90ec4be`: the host, store, audit and writer tests,
  118 passed, 8 skipped. The command tests run on Windows from 0c.
- No existing test function was edited. `fake_foundry.py` gained a
  repository-list route and configurable gaps.
- The commands were driven in a real pseudo-terminal against the fake server over
  local HTTP. Not verified against a real Foundry.
