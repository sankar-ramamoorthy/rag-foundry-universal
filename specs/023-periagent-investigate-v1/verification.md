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

## Reconciliation against 0.12.0-draft (records, R0), 2026-12-15

Offline and read-only. The earlier sections above stay as the record of what was
verified against 0.11.0-draft and are not rewritten. No code, test or contract
file changed in this step.

| Check | Result |
| --- | --- |
| The accepted contract file's SHA-256 | `57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205`, equal to the owner's stated value |
| Existing checker against the exact file, as the repository stands | refused: the file is not the pinned 0.11.0 file (exit 1), as designed |
| Checker against the exact file, scratch run with the pin moved and the erratum list emptied (not kept) | compatible, no problem found |
| Same, with the 0.11.0 erratum still listed | one finding: the erratum no longer matches (the file now declares the cancel path as served) |

What this establishes: the request body, the example bodies and the vocabularies
Foundry uses already conform to 0.12.0-draft. What it does not: that the
service behaves as the file says.

### Consumer pin

At the time of this records-only commit the consumer definitions and the
checker were still pinned to 0.11.0-draft. Correction R1 (T107) re-pinned them;
its results are in the next section.

### Integrated gates, all open

Offline conformance above is not integrated verification. Each of these is
unrun:

| Gate | What it needs |
| --- | --- |
| G1 Runtime network isolation | Phase 3 and the operator's four-way check (AC-11) |
| G2 Compatibility with the real gateway | the first run (T402) |
| G3 Compatibility with the real evidence service | the first run, and AC-34 |
| G4 Cancellation propagation through the gate | the gate (T305) and a live cancel (AC-19, AC-35) |
| G5 Provider accounting | a priced run, separately authorized (AC-27) |
| G6 Answer quality | questions and thresholds fixed first, separately authorized (AC-28) |

The runtime side tested its own configuration offline and has not run anything
against Foundry's gateway or evidence routes, and Foundry has not run anything
against the runtime. The secrets rotation (T310) is still required before any
live integration.

## Correction R1 (T107): consumer pinned to 0.12.0-draft, 2026-12-15

Offline only. No service, gateway, model, runtime or deployment was contacted,
nothing was spent, the contract file was not modified and no private artifact is
in this repository. Compared with the records-only commit before it.

### What changed

- The consumer definitions and the checker pin `0.12.0-draft` and the accepted
  SHA-256. No erratum is active; the checker's erratum mechanism is kept and has
  its own test.
- The obsolete drift case (`_fix_erratum`) is replaced by one that removes the
  cancel route.
- `unavailable_selection`: `model_alias` is a connection problem, `repo_id` a
  repository problem, `llm_endpoint` reads "No model gateway is configured for
  the investigation service."; no field and unknown fields give the general
  message. The service's own text is never shown.
- Repository IDs are canonicalized once, at the three investigation routes
  (start, status, citation), before the generation check, submission, signing
  and every comparison. A value that is not a UUID is refused 400 before any
  lookup. Signed-run validation, repository scoping and generation checks are
  unchanged; a run signed with another spelling of the same repository stays
  readable only for that repository.
- Error-body examples for `repo_id`, `llm_endpoint`, no field and gateway
  setting names (`max_output_tokens`, `run_seconds`); a completed run with
  completion `none`, stop reason `foundry_unavailable` and no findings is tested
  through the product route and in the browser tests; the label now says Foundry
  could not read the repository's evidence.

### Results

| Check | Result |
| --- | --- |
| Checker against the exact transferred contract file | `compatible with 0.12.0-draft, SHA-256 57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205, with 0 listed erratum applied`, exit 0 |
| The same file's SHA-256 after the run | unchanged, `57fce3a6…9205` |
| Checker against the 0.11.0 file, and with the file absent | refused (exit 1), failed (exit 2) |
| `rag_orchestrator` pytest (root environment) | 850 passed, 1 skipped (live A/B harness, needs environment variables); 821 before |
| The four investigation test files | 178 passed, 0 skipped |
| The new and changed tests against the sources before R1 | 13 failed, so they test the change |
| `ingestion_service` unit tests (`-m unit`) | 827 passed, 4 skipped, 162 deselected (database and integration tests not run) |
| Frontend Vitest | 86 passed (one added) |
| `tsc --noEmit`, frontend build | clean, built |
| `ruff check .` | all checks passed |
| `ruff format --check` on the eight changed Python files | already formatted (repository-wide the formatter would change 65 other files that this change does not touch) |
| Private-document guard, pre-commit stage, on the staged tree | passed |

### Pyright

Compared with pyright 1.1.407 on two clean exports of the Python files (the
records-only commit and that commit with R1 applied), matching each diagnostic
by file, severity, rule and message:

| | Before R1 | After R1 |
| --- | --- | --- |
| Errors | 610 | 610 |
| Warnings | 0 | 0 |
| New diagnostics | | 0 |
| Removed diagnostics | | 0 |

No suppression comment was added. The hook checks the whole project and fails on
the existing errors (#520).

**Exception.** The R1 commit was made with `SKIP=pyright`, approved by the owner
on 2026-12-15 **for this commit only**. It is not precedent and does not carry
forward to any later commit. The method was: `git archive` of the Python files
(plus `pyrightconfig.json`) of baseline commit `6af12d4` into one directory, the
same with the R1 versions of the eight changed Python files copied over into
another, `pyright 1.1.407 --outputjson` run in each against the root
environment's interpreter, and diagnostics matched by file, severity, rule and
message (line numbers ignored). Result: 610 errors before and after, 0 new, 0
removed. The hook and `pyrightconfig.json` are unchanged and no persistent
bypass or suppression was added; every other hook ran. #520 stays open.

### Not verified, and left as is

- Anything integrated: G1 to G6 are all open (see the previous section).
- The service's actual behaviour for `repo_id` and `llm_endpoint` refusals; the
  mapping rests on the contract text and mock bodies.
- Canonicalization covers the investigation routes only. The other product
  routes (readiness, orient, Ask and the rest) still validate the repository ID
  but forward it as received. Left alone by decision: they are not part of this
  correction.
- CI: the branch is not pushed. The checker still runs by hand against a file
  Foundry does not keep; automated drift enforcement is a future release
  hardening consideration only.
- The new UI wording in a real browser (Vitest only).
