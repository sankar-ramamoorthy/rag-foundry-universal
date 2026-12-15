# Verification: Investigate V1

Spec: [spec.md](spec.md). Tasks: [tasks.md](tasks.md).

## Phase 1 (T101 to T105), 2026-12-14

Offline only. No service, model or deployment was contacted and nothing was
spent. The results apply to the commit that adds this file.

| Check | Result |
| --- | --- |
| `rag_orchestrator` pytest (root environment) | 809 passed, 1 skipped (live A/B harness, needs environment variables) |
| Investigation contract tests | 27 passed, 0 skipped |
| Frontend Vitest | 85 passed |
| `tsc --noEmit`, frontend build, `ruff check` | clean |
| Private contract check, 0.11.0-draft | compatible, with the cancel path as the one listed erratum; exits 2 when the file is absent |

The private check is `scripts/check_investigation_contract.py <file>`, run from
`rag_orchestrator/`. It pins the file's SHA-256. The file is kept outside this
repository.

### Pyright exception

The commit was made with `SKIP=pyright`, approved by the owner **for this
commit only**. No other hook was skipped. The hook checks the whole project and
already fails without this change (#520).

Compared with pyright 1.1.407 on two clean exports, the parent commit and the
staged tree, matching each diagnostic by file, severity, rule and message (line
numbers ignored):

| | Parent | Phase 1 |
| --- | --- | --- |
| Errors | 612 | 610 |
| Warnings | 0 | 0 |
| New diagnostics | | 0 |

The 2 removed errors were in the deleted
`tests/test_investigation_http_conformance.py`.

Four import lines carry `# pyright: ignore[reportMissingImports]`: three in the
checker script and one in `tests/test_investigation_contract.py`. Those modules
are found through `sys.path` entries added at run time, which pyright does not
follow. Removing the comments yields exactly those four diagnostics, and
`reportUnnecessaryTypeIgnoreComment` flags none. With the three paths given as
`extraPaths`, the checker, the contract test and the test bodies have no errors,
so the unresolved imports hide none.

### Not verified

- The real investigation service, any model, gateway or network path.
- The new UI states in a real browser; they are tested in Vitest only.
- CI: the branch is not pushed.
- The contract file does not fail or skip anything in CI. Drift in the service's
  contract is found only when someone runs the private check.

## Phase 2 (T201 to T203), 2026-12-14

Offline only. No service, gateway, model or deployment was contacted and nothing
was spent.

| Check | Result |
| --- | --- |
| `rag_orchestrator` pytest (root environment) | 821 passed, 1 skipped (the same live harness) |
| Gateway run through the product routes, backend built from settings | submit, running, finished and a citation; one submission; no other host contacted |
| Refusals and unreachability (7 cases), and a gateway failure after admission | one attempt each, `llm_endpoint: "foundry"`, no retry or direct run |
| Frontend Vitest, `tsc --noEmit` | 85 passed, clean (no frontend change) |
| Private contract check, 0.11.0-draft | compatible, with the same one erratum |

Run once by hand and not kept in the repository: completed runs carrying
`gateway`, `effective`, `token_usage` and `cost` built from the private file's
own schemas (required members, then all members) validate against it and are
read by the adapter. The committed tests use empty placeholders for them.

### Pyright

Compared as for phase 1, the phase 1 record commit against the staged tree:
610 errors before and after, none new and none removed. No suppression comment
was added. The hook still fails on the existing errors (#520).

The phase 2 commit was made with `SKIP=pyright`, approved by the owner **for
this commit only**, on that comparison. No other hook was skipped.

### Before any deployment

- **Mandatory: rotate the investigation service token and
  `INVESTIGATE_RUN_SECRET`.** Treat the current local values as potentially
  exposed (T310).
- Move from a direct model alias to an approved gateway connection, as described
  in the [enabling note](/DOCS/notes/20261124-enabling-investigate.md).

### Not verified

- The real investigation service, gateway, any model or network path.
- That the service honours `llm_endpoint`. Foundry does not read the routing a
  run reports.
- That a connection name is approved, or that the gateway accepts a pin for it.
- CI: the branch is not pushed.
