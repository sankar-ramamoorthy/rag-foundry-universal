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

## Phase 3, slice 1 (T301, T303, static T304), 2026-12-15

Offline and static. No container was started, no service, host, model or
deployment was contacted, nothing was rotated or spent, and the local `.env`
was neither read for values nor printed. Rendering used a scratch copy of the
compose files with an empty `.env`.

### What changed

- Every published port in `docker-compose.yml` and `docker-compose.test.yml`
  (database, four services, Gradio, frontend) is
  `${FOUNDRY_BIND_ADDRESS:-127.0.0.1}:host:container`. The evaluation stack was
  already loopback-only and is unchanged.
- The named volume `foundry-gateway-token` (explicit `name:`) is mounted at
  `/gateway-token` by `llm_service` only, in the base file **and** in the
  production override, whose `!override` list would otherwise have dropped it.
  `LLM_GATEWAY_TOKEN_DIR=/gateway-token` is set; `LLM_GATEWAY_TOKEN` is not.
- `.env.example`, the release guide and the agent-execution guide describe the
  binding variable, SSH forwarding and the effect on remote HTTP verification;
  the release guide also records the one-time token regeneration at cutover.
- New `tests/test_compose_exposure.py`; one existing assertion in
  `tests/test_frontend_packaging.py` now expects the variable form of the
  frontend's loopback default.

### Rendered configuration (secrets omitted)

**Handling rule.** A real `docker compose config` output inlines `.env` and
`env_file` values, so it can contain secrets. It must not be pasted into agent
conversations, public issues, pull requests or verification records without
sanitization. Everything below was rendered in a scratch directory with an
empty `.env` and reduced to services, port host addresses and volume targets.

`docker compose config --format json` in a scratch directory, summarized by
service, port host address and volume target:

| Configuration | Result |
| --- | --- |
| Base, default profile | six services (`postgres`, `ingestion_service`, `vector_store_service`, `llm_service`, `rag_orchestrator`, `gradio`); every port host `127.0.0.1`; `llm_service` mounts `foundry-gateway-token` at `/gateway-token`; top-level volume named `foundry-gateway-token`; no `LLM_GATEWAY_TOKEN` |
| Base plus production override | same ports; source mounts removed; `llm_service` keeps `/runtime` and `/gateway-token`; no other service has the volume |
| `FOUNDRY_BIND_ADDRESS` set to a documentation address (192.0.2.10), frontend profile | every port, frontend included, binds that address |
| `FOUNDRY_BIND_ADDRESS` blank | falls back to `127.0.0.1` |
| Test compose | the one published port binds `127.0.0.1` |

The only credential-named keys in the rendered production output are
`LLM_GATEWAY_TOKEN_DIR` (a directory path) and the existing development
literal `POSTGRES_PASSWORD`; no value from `.env` appears.

### Production mount check

`check_mounts_json compose` from `scripts/prod-refresh.sh`, on the rendered
production configuration: **exit 0**. On the rendered development
configuration it exits 1, before and after this change, because that
configuration bind-mounts source under `/app`; that is the checker's purpose and
is unchanged. `scripts/test-prod-refresh.sh`: 16 passed, 0 failed.

### Tests

| Check | Result |
| --- | --- |
| `tests/test_compose_exposure.py` and `tests/test_frontend_packaging.py` | 33 passed, 0 skipped (the rendered and mount-checker tests ran here; they skip with a stated reason where Docker or a working bash is absent) |
| Root suite, `pytest tests/` (the CI command) | 433 passed |
| `ruff check .`; `ruff format --check` on the two changed test files | clean |
| `scripts/check_private_addresses.py` | exit 0 |
| Mutation checks (removing the volume from the production override; removing the variable from one port) | 3 and 5 tests failed respectively, then passed after restoring |

### Ask-only compatibility

Assessed from the merged configuration, not by running it: the default
service set is unchanged and none is gated by a profile; all stay on `ragnet`
only; no service depends on an optional-profile service; services reach each
other by name, which binding does not affect; `host.docker.internal` use is
unchanged; the `prod-refresh.sh` health checks use `localhost`; the added
volume belongs to `llm_service` and is not used by Ask. Not demonstrated by a
run on a live stack.

### Operational consequences, not yet in effect anywhere

- The first deploy that includes this change stops the Linux host answering on
  its network address; remote HTTP verification then needs SSH forwarding or
  the operator setting `FOUNDRY_BIND_ADDRESS`.
- The first start with the volume issues one new gateway caller token. Nothing
  in this repository reads it; any outside holder of the old value (not known
  here) must take the new one.
- On Linux, `LLM_GATEWAY_TOKEN` must be confirmed unset before an integrated
  deployment; the Windows state says nothing about it (owner decision 12).

### Pyright

Compared as before (pyright 1.1.407, two clean exports of the Python files,
diagnostics matched by file, severity, rule and message): the commit before
this slice against the same with the slice's two test files. Errors 610 before
and 610 after, 0 new, 0 removed. Seven diagnostics in the first draft of the new
test were fixed by typing, not suppressed; no suppression comment was added.
The hook still fails on the existing errors (#520).

**Exception.** The slice 1 commit was made with `SKIP=pyright`, approved by the
owner on 2026-12-15 **for this commit only**. It is not precedent and does not
carry forward. Basis: pyright 1.1.407; baseline commit `5c7c0d4`; two clean
exports of the Python files compared by file, severity, rule and message; 610
errors before and after, 0 new, 0 removed; seven initial new diagnostics fixed
by typing; no suppression comment added. The hook and `pyrightconfig.json` are
unchanged, no persistent bypass exists, every other hook ran, and #520 stays
open.

### Carried forward to slice 2

Two slice 1 assertions encode today's compose layout and must be updated
**intentionally, with the gate**, keeping their guarantees: the frontend-only
profile assumption in `tests/test_frontend_packaging.py`, and the
`ragnet`-only network assumption in `tests/test_compose_exposure.py`. They are
not changed now.

### Not verified

- G1 to G6 remain open: nothing here touches the gate, the network, the
  runtime or a model.
- The merged configurations were rendered and checked, not deployed or run.
- That nothing outside this repository (scripts, the Linux host's `.env`, the
  agent project) depends on the old all-interfaces binding or the old token.
- CI: the branch is not pushed. Whether the CI runner provides the Docker CLI
  for the rendered tests is unconfirmed; they skip with a stated reason if not.
