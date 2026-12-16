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

## Phase 3, slice 2 (T302, T308, T309, T305, T304 rest), 2026-12-16: verified locally, awaiting owner acceptance

The gate is verified **against mock upstreams only**, on one machine (Windows,
Docker Desktop, engine 29.7.2). G1 to G6 remain open. Mock-upstream verification
is not integrated verification. The implementation is not committed.

### Final tree

Baseline `07ce08e` plus the uncommitted slice. The changed and new files were
fingerprinted before the runs and were identical after them. SHA-256 of the
sorted `sha256sum` list of those files, this file excluded:
`8fc0dca58187e7cb895806ad76a538bbd9c9c563b8018690fcf280272e8a0a68`.
Only this file was edited afterwards.

### Results, run one at a time

- `tests/gate_docker` (`FOUNDRY_GATE_DOCKER_TESTS=1`): **82 passed** in one
  uninterrupted run (264.81 s). No `foundry-gate-test` container, network,
  image or volume was left.
- `rag_orchestrator`, from inside that directory: **855 passed, 1 skipped**
  (the live A/B harness, whose environment variables are unset).
- Root `pytest tests/`: **462 passed**.
- `ruff check .`, `ruff format --check` on the 15 changed and new Python files,
  and `scripts/check_private_addresses.py`: clean.
- Pyright 1.1.407, two clean exports of the Python files (baseline `07ce08e`, and
  the same with the slice's files copied over), matched by file, severity, rule
  and message: **610 errors before and after, 0 new, 0 removed**. It was not run
  through the commit hook and no exception has been requested.

### The interrupted run (historical; environmental, not a test failure)

An earlier full run of `tests/gate_docker` against the then-final tree was
started in the background and was **stopped by Claude Code because the system
was critically low on memory**. It was about 58% through, every test up to that
point had passed, and it stopped inside
`test_a_model_call_slower_than_nginxs_default_sixty_seconds_is_not_cut_off`. It
was recorded as **incomplete due to environmental resource pressure**: not a
failure of the gate, the tests or the run, and not a pass. Its leftover
disposable containers, networks and image (all labelled `foundry-gate-test`)
were removed; no existing non-test container was stopped or removed. The run
above, made later, replaces it as evidence.

Before that interruption, complete runs made before the last edits gave: a first
full run with 81 passed and 1 failed (the log-line test rejected `method=-`,
which nginx logs for a request line it refuses before parsing; a test mistake,
fixed); a second run, with the 70 s test deselected, with 81 passed; and a root
suite with 462 passed.

### Raised in review, open (2026-12-16)

These findings were open at the initial review. The correction and owner
acceptance below supersede that status. The session handoff remains private.

- **Valid routes from the other network.** 48 requests (12 routes, both
  networks, both listeners) on a disposable gate: a route sent to the wrong
  listener was 404 with nothing forwarded (FR-049, AC-40 hold); a route sent to
  its own listener was forwarded **from either network**. So the runtime network
  reaches the runtime's own routes through 8081, and the general network reaches
  the evidence and gateway routes through 8080. This does not match the letter of
  FR-041 ("from it, only the evidence reads and the gateway's ... routes may
  succeed") or of the plan's slice 2 requirement that "Foundry's callers cannot
  use the runtime-facing routes and vice versa".
- **Repository scope of evidence reads.** The four evidence routes accept any
  repository ID and are unauthenticated. `permitted_repo_ids` is applied by the
  runtime, not by the gate or Foundry. Repository IDs are derived from the
  repository URL or path (`build_repo_id`), so they are not secrets.
- **Response-size check on the Foundry side.** The adapter's 524,288-byte limit is
  applied after the whole response has been read into memory
  (`investigation_http.py`).

### Earlier evidence, not repeated in the final runs

- Mutation controls, each caught by the intended test: loosened allowlist, opened
  admin route, cross-listener leak, injected `Authorization`, retries on (default
  and `non_idempotent`), ignored client abort, shortened read timeout, evidence
  route mapped to the model service, stock request logging, `error` log level; and,
  for AC-34, a model call injected into an evidence route. They predate the
  restructuring of `tests/gate_docker/mock_upstream.py`.
- A real Compose run of the gate alone with the production override (healthy, no
  published port, both networks and alias, labels, internal network holding only
  the gate), torn down afterwards.
- ingestion unit 827 passed (4 skipped); vector store unit 53 passed; llm_service
  2178 passed, 22 skipped, **2 failed**. The same 2 fail on a clean checkout of
  `07ce08e` (local model configuration). The slice changes no service source.
- `scripts/test-prod-refresh.sh`: 16 passed.

### Not verified

- Remote CI. The branch is not pushed, and the `investigation-gate` job has never
  run on a hosted runner.
- A Linux Docker engine.
- Anything integrated: a real runtime, gateway or evidence service, a model call,
  or a deployment.
- The 330 s gateway read timeout by waiting it out. Its value is asserted in the
  effective configuration; behaviour is tested with a 65 s response and with a
  short-timeout copy of the gate.

## Phase 3, Slice 2 security correction, 2026-12-16 (#519, #535)

The owner completed static review of the original bundle and manifest.
The previous 82 passes included an incorrect cross-network expectation.
The owner required peer direction and independent repository checks before
acceptance. The original observations, interrupted run and Host correction
above remain historical evidence. The owner authorized the bounded correction
only. The working tree is uncommitted on `07ce08e`. G1 through G6 remain open.

### Windows Docker Desktop, mock upstreams only

Compose 5.5.1 and Linux Engine 29.7.2. An isolated Compose project used the
base, production and investigation files with disposable resource names and
a synthetic external policy. Only the gate started. It was healthy without
ports or mounts. Both generated CIDRs matched the corresponding Docker IPAM
records, and the generated repository key matched the input. The opt-in
override requires Compose 2.36+ and Engine 28+ with built-in Linux bridges.
No change to the ordinary production Compose 2.32+ prerequisite. No minimum
version, native Linux host, remote CI or AWS run was performed.

`FOUNDRY_GATE_DOCKER_TESTS=1` with `pytest tests/gate_docker -v -s` passed
**100 tests in 313.03 s** uninterrupted. A separate initial matrix run passed
4 tests in 44.44 s. Below are the 48 observations from the complete run.
Each cell gives HTTP status then three delivery counts in order, orchestrator,
model gateway and PeriAgent. Every forward also matched method and raw target.
The identifiers represent the synthetic fixtures in `tests/gate_docker/matrix.py`.

| Request | Investigation 8080 | Investigation 8081 | Foundry 8080 | Foundry 8081 |
| --- | --- | --- | --- | --- |
| `GET /v1/repos/{repo}/orient` | 200 100 | 404 000 | 404 000 | 404 000 |
| `GET /v1/repos/{repo}/source/files?pattern=%2A%2A%2F%2A.py&limit=50` | 200 100 | 404 000 | 404 000 | 404 000 |
| `GET /v1/repos/{repo}/source/read?path=src%2Fpkg%2Fmod.py&start_line=1&end_line=40` | 200 100 | 404 000 | 404 000 | 404 000 |
| `GET /v1/repos/{repo}/locate?query=mod.py&generation_id=g-1` | 200 100 | 404 000 | 404 000 | 404 000 |
| `GET /v1/gateway/limits` | 200 010 | 404 000 | 404 000 | 404 000 |
| `POST /v1/gateway/pins` | 200 010 | 404 000 | 404 000 | 404 000 |
| `POST /v1/chat/completions` | 200 010 | 404 000 | 404 000 | 404 000 |
| `POST /v1/investigations` | 404 000 | 404 000 | 404 000 | 200 001 |
| `GET /v1/investigations/{run}` | 404 000 | 404 000 | 404 000 | 200 001 |
| `POST /v1/investigations/{run}/cancel` | 404 000 | 404 000 | 404 000 | 200 001 |
| `GET /v1/investigations/{run}/citations/c1` | 404 000 | 404 000 | 404 000 | 200 001 |
| `GET /v1/capabilities` | 404 000 | 404 000 | 404 000 | 200 001 |

Twelve single deliveries (4, 3, 5) and 36 denials with no mock deliveries.
Direct access to each local interface with forged forwarding headers returned
200 on its authorized listener and 404 on the other. Both opposite-interface
probes timed out from Foundry and both failed with socket errors from the
investigation network. No upstream saw those attempts. Loopback got 404 on
both proxy ports. Only loopback health succeeded. The discovery tests rejected
missing, duplicate, overlapping, extra, IPv6 and loopback network inputs.

AC-41 gate portion passed on all four evidence routes, including misleading
query values, byte preservation, unlisted and uppercase IDs, absent and
empty policy, and recreation with one, two, a different one and 100 keys.
Twelve malformed policies prevented startup, including partial lists, repeated
entries, whitespace, syntax, newline and 101 entries. AC-41 operational
agreement checks remain for Slice 3. T313 (#439, FR-053, AC-42) is a separate
mandatory correction before live integration. The adapter remains unchanged.

### Mutation checks on the correction

An isolated harness substituted one changed file before each disposable gate
started and invoked the relevant behavioral tests. All 19 gate controls were
detected. The application control ran in a separate process under the existing
mock transport and socket guard. No on-disk implementation was mutated.

| Deliberate change | Observation |
| --- | --- |
| Relax limits URI, expose admin settings | Query and administrative refusal checks failed respectively |
| Accept submission on 8080, send evidence to the model service | AC-40 saw incorrect deliveries |
| Inject Authorization | A request sent without a credential acquired one |
| Restore default retries, enable non-idempotent retries | Two-address upstream counts exceeded eight for GET and POST respectively |
| Ignore abort | Mock missed the client-close event |
| Reduce gateway read timeout to one second | Effective configuration check failed. The unmutated slow-response test also passed |
| Combined access log, error-level diagnostics | Query canary and request-line checks caught leakage |
| Remove peer restriction, reverse the two roles | AC-40 delivery counts failed |
| Admit unknown peers, trust X-Forwarded-For | Loopback refusal and forged-source checks failed respectively |
| Ignore repository membership, exempt locate, default permit for missing input | The mock saw prohibited reads in each case |
| Accept partial malformed policy | The expected startup exit timed out. A separate state check confirmed the mutated container was still running |
| Inject a mocked generation request into orient | AC-34 failed on the unexpected outbound host even though orient returned 200. Four other controls passed |

### Sequential regression and comparison

The service suites ran one at a time from their service directories. The
root interpreter ran the orchestrator, root, ingestion and vector suites.
The gateway ran offline with its locked dependencies in a temporary environment
and the local LiteLLM cost map. Feasibility ran separately with its network guard.

| Suite | Result |
| --- | --- |
| Orchestrator including AC-34 | 855 passed, 1 skipped (live A/B harness) |
| Root | 462 passed |
| Ingestion unit | 827 passed, 4 skipped (DB and live embedding), 162 deselected, 3 warnings |
| Vector store unit | 53 passed, 24 deselected |
| LLM service | 2,180 passed, 22 skipped, 15 warnings |
| Gateway feasibility | 110 passed, 15 warnings |
| Ruff and private-address check | Passed, including format check on 16 changed Python files |
| Pyright 1.1.407 | 584 baseline files and 597 candidate files. Both had 610 errors and zero warnings. Zero new or removed diagnostics |

Pyright used two clean Python exports with the same root interpreter and
configuration, comparing file, severity, rule and message with multiplicity.
Existing errors still block the hook (#520). No suppression or exception.
The earlier two LLM failures did not recur. Their cause was not established
by this comparison. Final Docker inventory found no remaining labeled gate
containers or test-prefixed networks, images or volumes.

The contract SHA-256 remains
`57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205`.
The operator policy follows the revision 5 deployment summary (SHA-256
`5aad401963084678c26a52075484cb3c7b7f460a36c326a731e1708681afbe74`).
The runtime itself was neither changed nor exercised. Network origin assumes
trusted Docker attachment and intact peer addressing. Every permitted repository
is available to the runtime, regardless of the current run. Removal cannot
revoke previously stored findings. No user-level authorization is implied.

### Working-tree fingerprint for independent review

Relative to `07ce08e5d5e869da9bb0546d6428a11f4d5c7306`, including the initial
uncommitted slice. SHA-256 of 34 sorted manifest entries excluding this
verification record to avoid self-reference:

`423a251504af94493db857cc7d91dd10756b452875ca990d179de84445ef1741`

Each entry uses lowercase SHA-256 of working-tree bytes, two spaces, the
repository-relative forward-slash path and LF. Sort by path. The fingerprint
was taken after verification. Documentation and the LF checkout rule for
`gate/policy.awk` were finalized after testing. Gate and test bytes were unchanged.
The original review covered 35 files, including this record and one private
session handoff. The public change set below contains 34 files. Moving the
handoff out of the repository left the reviewed implementation unchanged.

```text
.env.example
.gitattributes
.github/workflows/ci.yml
DOCS/deployment/production-docker-compose.md
DOCS/status.md
docker-compose.investigation.yml
docker-compose.prod.yml
docker-compose.yml
gate/Dockerfile
gate/docker-entrypoint.d/25-gate-policy.sh
gate/nginx.conf
gate/policy.awk
gate/snippets/proxy-common.conf
gate/templates/default.conf.template
rag_orchestrator/tests/test_evidence_routes_make_no_model_calls.py
specs/023-periagent-investigate-v1/plan.md
specs/023-periagent-investigate-v1/spec.md
specs/023-periagent-investigate-v1/tasks.md
specs/023-periagent-investigate-v1/verification.md
tests/conftest.py
tests/gate_docker/client.py
tests/gate_docker/conftest.py
tests/gate_docker/harness.py
tests/gate_docker/matrix.py
tests/gate_docker/mock_upstream.py
tests/gate_docker/test_allowlist.py
tests/gate_docker/test_headers_and_upstream.py
tests/gate_docker/test_isolation.py
tests/gate_docker/test_limits_retries_and_cancellation.py
tests/gate_docker/test_logs_confidentiality.py
tests/gate_docker/test_repository_policy.py
tests/test_compose_exposure.py
tests/test_frontend_packaging.py
tests/test_investigation_gate_config.py
```

## Slice 2 owner acceptance

On 2026-12-16 the owner completed independent review and accepted corrected
PA-07 Phase 3 Slice 2 (#519, #535) within the documented local mock scope.
Acceptance includes the investigation-specific Compose override, source-network
enforcement, repository policy and documented limitations. The earlier findings,
interrupted run and original 82-test result above remain historical records.

The reviewed ZIP SHA-256 was
`4ee404891649f7d0963fa188882b042b7ec8bccb8ccb66dafbec7eaadd0643e4`.
Before recording acceptance, the 35-file manifest matched
`1631e184c27f7010989bca9da85e9e917af2307db034a698d6357938824f7da3`
and the 34-file fingerprint matched the implementation fingerprint above.
Those fingerprints describe the reviewed tree before the acceptance edits to
status, handoff, specification, plan, tasks and this record.

The 48-case matrix and AC-41 gate checks support local acceptance. Operational
policy agreement, remote CI and integrated verification remain outstanding.
G1 through G6 stay open. T313 (#439), Slice 3 and all live work remain
unauthorized. T313 is still required before live integration.

### #520 — Slice 2 Pyright reconciliation and one-time exception

On 2026-12-16 the owner authorized `SKIP=pyright` for this Slice 2 commit
only. All other commit guards remain enabled. The exception leaves #520 open
and grants no permission for subsequent commits. No hook, configuration or
suppression changed.

The hook runs `uv run pyright .` across the working directory. The original
tracked-only exports gave 610 errors on both revisions. The workspace also
contained 18 Git-ignored Python files. Eight of those files accounted for
all 25 additional errors.

We compared baseline `07ce08e` and the staged Python sources in the same
temporary directory with identical ignored inputs, project configuration,
lockfile and root virtual environment (uv 0.12.7, CPython 3.12.0, Pyright
1.1.407). Pyright analyzed 602 files on the baseline and 615 on the candidate.
Both produced **635 errors and zero warnings**. Matching relative path,
severity, rule and full message after normalizing export roots, including
duplicate counts, found **zero new and zero removed diagnostics**. The
workspace JSON matched the candidate and the installed hook reported 635
errors. The private-document guard passed after the handoff moved outside
the repository.

## T313 — bounded adapter responses (#439, FR-053, AC-42), 2026-12-16

The owner authorized T313 separately after closing Slice 2 at
`ad029071cbf10eedf95e6c8cffcd0afc574b45c7`. Local results await independent
review. G1 through G6 remain open. No live service, model, PeriAgent or
deployment was involved.

### What the adapter bounds

The adapter requests identity encoding and consumes the HTTPX raw stream for
each submission, status lookup and citation, including error responses.
HTTPX 0.28.1 applies decoded chunk sizing after decompression. That alone
would allow an oversized intermediate allocation. For a single gzip or
zlib-wrapped deflate stream the adapter limits each decoder call to the
remaining decoded budget plus one byte to detect overflow. It never appends
that excess byte. Incomplete, trailing, stacked and unsupported encodings
are refused. This deliberately limits accepted encodings. An in-memory test
transport that already decoded a body can only be checked after delivery.

For identity responses an oversized declared length prevents the first body
read. Otherwise the adapter counts delivered bytes independently of the
header and checks any declared length against the encoded stream at EOF.
HTTP framing determines which bytes the transport exposes. Bytes beyond a
falsely short HTTP message boundary may be invisible to the adapter. Each
exchange closes its response and client and makes no retry.

The existing 30 s HTTPX inactivity timeout remains. The adapter also applies
`INVESTIGATE_DEADLINE_SECONDS` (default 120 s) across the HTTP exchange,
including time to headers and body delivery. The outer product deadline
remains in force. Async cancellation waits for cleanup, so the deadline
does not promise instantaneous return. The adapter logs the status without
echoing the upstream error code, which may contain sensitive text.

### Consumption and cleanup observations

- Before implementation, 11 targeted negative controls failed on the original
  reader. It read beyond the permitted stopping point or allowed unbounded
  decompression. All passed on the correction.
- Valid JSON padded to 524,287 and 524,288 bytes passed. For statuses 202,
  409 and 503, with absent length, chunked transfer or a declared length of
  one, the instrumented stream delivered exactly 524,289 bytes. A further
  read would fail the test. A declared identity length of 524,289 caused
  zero body reads. Each case observed one request and one stream close.
- A disposable loopback HTTP/1.1 peer sent eight 65,536-byte chunks and a
  one-byte chunk. It withheld the terminal chunk and observed EOF from the
  adapter. The test passed within its five-second watchdog.
- A decoder probe observed a 524,289-byte output limit and 524,289 bytes
  returned for a single input block expanding to 8 MiB. Separate tests
  covered the final byte after an exactly full buffer, split compressed
  trailers, truncation, malformed framing and compressed error translation.
- A separate local allocation probe generated repeating-byte gzip fixtures
  before tracing, then served 4,096-byte blocks via MockTransport (503).
  After warmup, the 8 MiB and 64 MiB decoded fixtures occupied 8,175 and
  65,250 wire bytes. Both stopped after the first block and closed. Peak
  Python allocations traced during the calls were 1,114,377 and 1,113,490
  bytes respectively. These are observations, not process memory limits.
  The 512 KiB cap applies to retained decoded content. Transport buffers,
  decoder state, temporary output and later JSON objects use additional memory.
- A continuously progressing stream hit the test deadline of 150 ms despite
  5 ms pauses between bytes. Explicit cancellation propagated as
  `CancelledError`. Both paths awaited the stream close. Premature transport
  EOF after a valid JSON prefix returned the existing unavailable error.

### Regression evidence

Windows, CPython 3.12.0, HTTPX 0.28.1 and httpcore 1.0.9. Suites ran sequentially
using the root interpreter. The focused tests are included in the orchestrator
total.

| Check | Result |
| --- | --- |
| Orchestrator `pytest tests/test_investigation_http.py -q` | 108 passed in 1.90 s |
| Orchestrator `pytest -q` from its service directory | 888 passed, live A/B harness skipped, 27.84 s |
| Root `pytest tests/ -q` | 462 passed in 27.64 s |
| Ruff repository lint, format check on both changed Python files, private-address scan, diff whitespace | Passed |
| Hook-equivalent Pyright 1.1.407 | 615 files on each side, 635 errors and zero warnings on each, zero added or removed diagnostics |

The comparison ran `uv run pyright --outputjson .` against a temporary export
of the baseline Python inputs and the working tree using the same root
environment, configuration, lockfile and 18 ignored Python inputs. Diagnostic
multisets matched by relative file, severity, rule and full message with export
roots normalized. Pyright remains blocked by #520. No exception was applied.

Working-tree SHA-256 for the reviewed Python inputs:

```text
2be456b5e399a4be70d44dc2c46c777c23d6c5fe072456bef828ccf79cdb731a  rag_orchestrator/src/core/investigation_http.py
b2138cff9c7a2dedd13c518e23845b3320e9a5d86093b3e965166bce7909d98d  rag_orchestrator/tests/test_investigation_http.py
```

### T313 owner acceptance

On 2026-12-16 the owner reported independent review complete and accepted T313
(#439) within its local verification scope. The statement above that local
results await review records the state before acceptance. Both working-tree
SHA-256 values matched the two recorded above before the acceptance edits to
status, specification, plan, tasks and this record. No implementation or test
byte changed after review.

Acceptance rests on the unit, loopback and allocation evidence in this section.
It does not cover the runtime's corresponding limits, remote CI, integrated or
live behaviour. G1 through G6 remain open. Slice 3, signed tickets, deployment
and live requests remain unauthorized. #520 remains open, and the Slice 2
Pyright exception does not extend to this commit.

### #520 — T313 Pyright reconciliation and one-time exception

On 2026-12-16 the owner authorized `SKIP=pyright` for this T313 commit only.
All other commit guards remain enabled. The exception leaves #520 open and
grants no permission for subsequent commits. No hook, configuration or
suppression changed.

The first commit attempt ran every guard. Pyright failed with 635 errors and
the commit was not created. Ruff, the private-address scan, the whitespace and
end-of-file checks and the private-document guard passed.

We compared baseline `ad02907` and the staged Python sources in the same
temporary directory with identical 18 ignored Python inputs, project
configuration, lockfile and root virtual environment (uv 0.12.7, CPython
3.12.0, Pyright 1.1.407). Pyright analyzed 615 files on each side. Both
produced **635 errors and zero warnings**. Matching relative path, severity,
rule and full message after normalizing export roots, including duplicate
counts, found **zero new and zero removed diagnostics**.
