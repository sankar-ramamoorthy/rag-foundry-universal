# Verification: Investigate V1

Spec: [spec.md](spec.md). Tasks: [tasks.md](tasks.md).

The entries below record the scope and authorizations at the time of each
check. For the later decision on rotation, see
[T310 local credential remediation](#t310-local-credential-remediation-2026-12-17).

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

## T306 — investigation preflight (#519, #535, FR-044, FR-052), 2026-12-16

The owner authorized T306 for offline implementation against
`f97b5dba79dec6744be2e76c6ecc4754664f8e0a`. The result is **uncommitted and
awaits independent review**. G1 through G6 remain open. T307, T310 and Phase 4
are not authorized. No production host, credential rotation, PeriAgent change,
`prod-refresh.sh` change, push, merge or deployment was involved. Docker
Desktop ran disposable stacks only, each with unique names and synthetic
credentials.

### What was built

`scripts/investigation_preflight.py` (standard library, read-only), its tests,
and the documentation corrections. Checks, exit codes and manual equivalents
are in the [release guide](../../DOCS/deployment/production-docker-compose.md#investigation-preflight-spec-023-t306);
the decisions are in the [plan](plan.md#slice-3-preflight-t306-owner-decisions-of-2026-12-16).

- Two stages. Infrastructure success exits 3 and prints that it is not an
  integrated pass. Only the integrated stage exits 0. 21 checks; five need the
  runtime and print `NOT RUN` in the infrastructure stage.
- Credentials are resolved by the model service's own `credentials` module
  inside its container (supplied variable, else generated file) and compared as
  keyed digests with a one-run key. A library the service imports can load a
  `.env` file that `docker inspect` does not show, so capture and a supplied
  token are also read from inside the service.
- The capabilities read runs inside the orchestrator container, refuses
  redirects and proxies, bounds the answer to 256 KiB and 30 s, and reports
  fixed error codes only.
- Contract: `GET /v1/capabilities` and a `Capabilities` definition (the two
  members read) joined Foundry's consumer definitions. The pinned file check
  still exits 0 (`OK: compatible with 0.12.0-draft`, SHA-256 `57fce3a6…`).
- The malformed-policy cases moved into `tests/gate_docker/matrix.py`, so the
  gate's startup hook and the preflight are held to one list.

### Results

Windows, Docker Desktop (Compose 5.5.1, Engine 29.7.2), CPython 3.12 root
interpreter, run one suite at a time.

| Check | Result |
| --- | --- |
| `tests/test_investigation_preflight.py` | 126 passed: 69 single-fault refusals (every check has at least one, enforced by a test), 27 policy-file and policy-rule cases (including the 12 malformed cases shared with the gate), 16 runs of the in-container programs for real against the model service's credential module and a local HTTP server, and 14 on the stages, command line, read-only commands and failure paths |
| `tests/gate_docker/test_preflight.py` (real engine) | 7 passed, twice with no leftover Docker objects: infrastructure exit 3, integrated without runtime exit 1, integrated exit 0 with containers unchanged (ID, start time, file changes), and three divergent runtimes refused by the named check |
| Full `tests/gate_docker` | 107 passed (pytest reported 2:26:59 wall time; the cause was not established). No containers, networks, volumes or images left |
| Root `pytest tests/` | 588 passed |
| `rag_orchestrator` `pytest` | 890 passed, 1 skipped (live A/B harness) |
| Pinned contract check on the private 0.12.0-draft file | exit 0 |
| Ruff lint and format check on all changed Python, private-address scan, `git diff --check` | Passed |
| Hook-equivalent Pyright 1.1.407 | 615 baseline and 618 candidate files, **635 errors and zero warnings on each side, zero added and zero removed** (same environment, configuration, lockfile and the 18 ignored Python inputs; candidate is the working tree including the 3 new files). A first run found one added diagnostic in the new test helper, which was fixed. No exception applied |

Secret canaries: every credential, environment value and repository ID in the
fake world is a canary. All 69 refusals, the unexpected-error path, three
`docker` failure modes and each probe's failure path assert that none appears
in the output. A rejected token is not echoed (`http.client` quotes it in its
exception, so the probe prints a fixed code). No command line carries a secret.
The probe key travels on standard input.

Real-engine findings: `docker ps --filter network=` and `docker inspect` shapes
matched what the fake assumed. `docker diff` lists files in no fixed order, so
the unchanged-state comparison sorts them. The manual equivalents in the guide
were each run, as written, against a disposable deployment (Git Bash on Windows).

### Interpretations to confirm in review

- Infrastructure success uses exit 3, not 0, so a caller testing for success
  cannot mistake it for a preflight pass.
- A generated admin secret counts as present, as the service resolves it. A
  missing admin secret or caller token fails.
- `--gate`, `--network` and `--volume` exist so disposable stacks can be
  checked. The names used are printed.
- Published ports are checked for the gate's Compose project only.

### Not verified

- The probes inside the real orchestrator and model-service images: that
  `python` is on `PATH`, and that importing the gateway there is quiet and fast.
  The credential module is the real one, run from the root environment.
- Native Linux, a second host (AC-10), remote CI, a real runtime, the real
  capabilities answer, the manual equivalents in a native Linux shell.
- The runtime's response limits (T401 now requires implementation and
  verification evidence, not a statement).
- Anything integrated. A pass of the script describes configuration at one
  moment and closes no gate.

### Working-tree fingerprint for independent review

Relative to `f97b5dba79dec6744be2e76c6ecc4754664f8e0a`. SHA-256 of 15 sorted
manifest entries (12 modified, 3 new), excluding this record to avoid
self-reference, in the format of the Slice 2 fingerprint:

`7eb67c7ba00bc05081e744a2fc01994bc6a7b315f2b7fb7163b99451b8639f77`

```text
DOCS/deployment/production-docker-compose.md
DOCS/notes/20261124-enabling-investigate.md
DOCS/status.md
rag_orchestrator/tests/contracts/investigation_consumer.json
rag_orchestrator/tests/test_investigation_contract.py
scripts/investigation_preflight.py
specs/023-periagent-investigate-v1/plan.md
specs/023-periagent-investigate-v1/spec.md
specs/023-periagent-investigate-v1/tasks.md
tests/gate_docker/harness.py
tests/gate_docker/matrix.py
tests/gate_docker/mock_upstream.py
tests/gate_docker/test_preflight.py
tests/gate_docker/test_repository_policy.py
tests/test_investigation_preflight.py
```

## T306 — review corrections, 2026-12-16

Independent review of the T306 bundle (SHA-256 `7c2e8ae9…cdf`) reproduced five
false passes against the supplied fixture. The earlier T306 section above is
**preserved unchanged**; its working-tree fingerprint (`7eb67c7b…f77`) and its
126-test and Pyright results describe the reviewed state, not this one. Still
offline and uncommitted, against `f97b5dba79dec6744be2e76c6ecc4754664f8e0a`.
G1 to G6 remain open. The gate, PeriAgent, production and `prod-refresh.sh`
were not touched. No exception was requested.

### Findings and corrections

| Finding | Correction |
| --- | --- |
| Extra repository directives were ignored when indented or spaced differently (regex search) | `policy_gate_keys` compares `repositories.inc` **whole** with the header plus one `<id> 1;` line per entry of the gate's own validated policy, in order. Any other line, indented or not, comment, blank line, carriage return or missing newline refuses |
| Extra indented peer directives were ignored | `gate_peers` compares `peers.inc` whole with the two expected lines |
| Overlapping subnets matched their own generated entries | `gate_peers` now requires exactly one IPv4 subnet per network and that the two do **not** overlap, before comparing the file |
| A read-only model-service token volume passed | `token_volume` requires the model service's mount to be writable (`RW`), since it writes the caller token |
| An orchestrator on an extra network passed, against the documented assertion | **Documentation reconciled, behaviour kept.** The accepted topology requires both services on the general network and off the investigation network; it does not restrict their other networks. The guide and a pinning test now say so |
| The manual capabilities procedure lacked the probe's safeguards | The guide now carries the script's own probe verbatim (token read inside the container and never printed, no redirect, no proxy, 256 KiB, 30 s, fixed error codes). A test extracts the command from the guide and requires it to equal the script's probe, and runs it against a redirecting server and with a proxy set |

The script also now reads `docker` output as bytes, so a stray carriage return
is not translated away before the exact comparison (test added). A guide note
says the documented `.env` probe exits 1 by design when there is no file.

### Evidence

| Check | Result |
| --- | --- |
| `tests/test_investigation_preflight.py` | **152 passed** (126 before; 26 added: 21 false-pass refusals, 2 for other orchestrator and model-service networks, 1 for exact docker output, 2 for the documented command) |
| New tests against the **reviewed** script (taken from the review archive, SHA-256 `82a59e94…`) | **15 fail, 6 pass.** The 15 are the confirmed false passes (indented or spaced directives, comments, blank lines, missing header, order, missing newline, overlapping and identical subnets, read-only mount). The 6 were already refused and stay as guards. The corrected script was then restored and its hash checked |
| `tests/gate_docker/test_preflight.py`, real engine, disposable stack | 7 passed, no leftover containers. Includes the healthy integrated pass, so the exact-file comparison matches what the real gate generates |
| Manual equivalents (guide) on a disposable deployment | digests, capabilities (the embedded probe), peers, keys, token mount with `rw=true`: all worked |
| Root `pytest tests/` (Docker-gated suites skipped) | 614 passed |
| Ruff lint, format check, private-address scan, `git diff --check` | Passed |
| Hook-equivalent Pyright 1.1.407, same 18 ignored inputs, `f97b5db` baseline vs working tree with 3 untracked files | 615 and 618 files, **635 errors on each side, 0 added, 0 removed**. No exception |

Credential canaries: unchanged and still asserted over every refusal, including
the 21 new ones; none of the new reasons names a value.

### Verification scope: what was not rerun, and why

- **The full `tests/gate_docker` suite was not rerun.** This round changed
  `scripts/investigation_preflight.py`, its unit tests and documentation only.
  `harness.py`, `matrix.py`, `mock_upstream.py`, `test_repository_policy.py` and
  the gate itself are byte-identical to the state the suite last passed on
  (107 passed, reported 2:26:59, cause of the duration still not established).
  The only suite that exercises the changed script against a real engine is
  `test_preflight.py`, and it was rerun. The suite remains the check for the
  gate; it was not a check on this change.
- The orchestrator suite was not rerun: no orchestrator or contract file changed.
- Not verified, unchanged: the real orchestrator and model-service images,
  native Linux, a second host (AC-10), remote CI, a real runtime, the runtime's
  response limits.

### Working-tree fingerprint after corrections

15 sorted entries (`sha256  path`), excluding this file, same method as above:

`57733bbdaeff47eb681161558836011a3fb7c13ac0f1e28e808815a0ce0dcdb9`

## T306 — acceptance, 2026-12-16

After the corrections above, the owner's independent review of the corrected
bundle (`2026-12-16-t306-corrected-review.zip`, SHA-256 `7c8745ac…092d`)
verified archive and manifest integrity and found every earlier finding
resolved. **T306 is accepted within its documented offline scope**: a read-only
preflight, tested against fake and disposable environments only. It has run
against no real deployment, and a pass closes no gate. G1 to G6 remain open.
T307, T310 and Phase 4 are not authorized.

The reviewer ran the supplied unit-test file independently: 150 passed and 2
failed. Both failures are attributable to the unchanged `llm_service` directory
being absent from the review bundle (two tests import the model service's real
credential module); they are not defects in the implementation. The recorded
152 passed with the full tree.

### Reviewed implementation versus the commit

The 12 files other than the four status documents below are byte-identical to
the reviewed archive (checked by SHA-256 against its manifest), including
`scripts/investigation_preflight.py` and all three test files. The reviewed
fingerprint `57733bbd…db9` therefore describes the implementation, not the
final tree: the acceptance records edited `spec.md`, `plan.md`, `tasks.md` and
`DOCS/status.md` (status wording only: T306 now accepted, T306 checked off in
the task list) and this file. No code, test or guide text changed after review.

### Commit and the one-time Pyright exception (#520)

Committed against `f97b5dba79dec6744be2e76c6ecc4754664f8e0a` on branch
`docs/439-investigate-v1-spec`, no attribution trailer, nothing pushed, merged
or deployed. The commit SHA is in `git log`; a record inside the commit cannot
name its own SHA.

The Pyright hook blocked the first attempt with 635 errors. The hook-equivalent
comparison (Pyright 1.1.407; the same configuration, lockfile and 18 ignored
Python inputs, digest `a64867e6…`; `f97b5db` against the staged content) gave
615 and 618 files, **635 errors on each side, 0 added and 0 removed**. The
errors are the repository's existing Pyright state, which #520 tracks; none
comes from T306.

The owner then authorized `SKIP=pyright` **for this T306 commit only**. It was
applied to this one commit command. Ruff, the tailnet-address scan, trailing
whitespace and the end-of-file fixer ran and passed. No persistent bypass was
configured, and no exception carries to any later commit.

## T310 local credential remediation, 2026-12-17

Suspected credential exposure prompted precautionary rotation. The evidence
did not establish unauthorized disclosure. The owner accepted the Windows and
Linux results separately, each within its verified local scope.

Both environments independently rotated the investigation service token and
run-signing secret, aligned the local runtime token with Foundry and retired
the affected container configurations. No credentials were transferred between
environments.

On Windows, six stopped containers were retired. Local checks verified the
updated files and access controls, absence of the retired credentials from
remaining container environments, and preservation of the inventoried bind
mounts, run records and spend ledger. Named volumes were compared by inventory
and metadata only. Their contents were not independently checksummed. Historical
records containing retired values were retained. The Windows checks do not
establish the extent of historical copying or independently verify Linux.

**T310 remains partially open.** Local checks did not demonstrate live
authentication or gateway routing. Migration to an approved gateway connection,
the Linux override check, orchestrator recreation and operational verification
still require separate authorization. T307 remains pending. G1 through G6
remain open.

## T314 native Linux networking

2026-12-18, working tree based on `a071424708ea37a3b1089890539766668ec4396b`.
GitHub returned no milestones. #519 and #535 remain open and unmilestoned
like #439 and merged PR #536. Retain Phase 6 O and A respectively. No
remote tracking changes. Acceptance covers local verification only.

**Client evidence.** [Ingestion](/ingestion_service/src/core/embedders/factory.py)
constructs the Ollama embedder. [Code Ask](/rag_orchestrator/src/core/service.py)
and [document Ask](/rag_orchestrator/src/core/simple_service.py) pass the
endpoint for query embeddings. The [model registry](/llm_service/src/core/model_registry.py)
resolves local Ollama aliases against that URL. The vector service declares
settings but has no corresponding caller in its source. Remote aliases do
not require this bridge.

**Disposable observations.** Native Engine 29.10.2, Compose 5.8.1. No
application stack, live inference, external provider calls or operator firewall
changes. See [the procedure](/DOCS/deployment/production-docker-compose.md#native-linux-ollama-access).

- The Linux checker found no conflict for `br-fdy-ollama` and
  `172.30.219.0/29` before and after cleanup. A temporary Compose project
  merged the real Linux overlay with three Python Alpine stand-ins under
  the client service names, a general-only outsider, a TCP listener on 443
  and an isolated runtime stand-in. The attachment check passed. The clients
  resolved the alias to the bridge gateway. All four general peers reached
  the listener. The runtime got ENETUNREACH for that same IP and for the
  host Ollama gateway, with only loopback in its IPv6 address list. The host
  investigation bridge had IPv6 link-local but no IPv4 address.
- Localhost Ollama version returned 200. The three clients and outsider all
  timed out to the gateway on 11434 under existing host policy. No successful
  native container-to-Ollama connection is claimed.
- In fresh user and network namespaces, a simulated host used two veth
  links and disposable listeners on 11434 and 11435. Both ports and the
  second address were reachable before filtering. With default-deny input
  and the documented nftables match, the client reached 11434. The wrong
  port, second interface/address and second address via the approved
  interface were rejected. This checks rule semantics independently of UFW.

**Regression evidence.** Root Python 3.12 environment. Run pytest from
the repository root unless a service directory is named.

- `tests/test_{compose_exposure,investigation_gate_config,investigation_preflight,frontend_packaging,linux_ollama}.py`
  passed 233 tests, including portable and Linux dev/production renders.
- `FOUNDRY_GATE_DOCKER_TESTS=1 .venv/bin/pytest tests/gate_docker` passed
  108 tests on isolated bridges, including named interface classification,
  listener/route and repository policies, cancellation and mock preflight.
  After adding runtime capability checks and IPv6 inspection, the isolation
  and preflight files passed all 22 tests on rerun (overlapping coverage).
- In `rag_orchestrator`, `tests/test_{investigation*,product_ask,product_investigate,run_rag_model_override}.py`
  passed 257 tests. In `ingestion_service`, `pytest -m unit` passed 827,
  skipped four (one database and three live Ollama), deselected 162 and
  reported three warnings. Missing Java, Rust and Python tree-sitter packages
  were supplied via a temporary import path at root lockfile versions.

**Pending.** Approval of the actual firewall configuration, client success
and outsider denial under that policy, real host and remote exposure checks,
Windows execution, operator release integration, real runtime capabilities
and mounts, T307, remaining T310, integrated preflight and G1–G6.
A mock pass closes none of these.

### T314 review corrections (2026-12-18)

Independent review found an ICMPv6 reply from the bridge
when an endpoint sysctl enabled IPv6. TCP to the review listener timed out.
The earlier default-only probe did not cover this configuration.

- Integrated preflight now rejects endpoint sysctls and reads the runtime's
  `/proc/net/if_inet6` to require only loopback. It fails closed if the
  file is missing, unreadable, empty or malformed. A mocked link-local address
  fails independently of inspection metadata.
- The five root test files listed above passed 238 tests. The disposable
  isolation file passed 15 tests. The first new Docker regression assumed a
  null host sysctls key. Engine omitted it, so the test now handles either
  representation. All eight Docker preflight tests passed on rerun. The
  non-root mock with all capabilities dropped passed with default networking.
  The endpoint override failed only `runtime_network`. Cleanup checks found
  no labeled test containers, networks or volumes.
- Pyright 1.1.407 with the root virtual environment explicitly selected in
  scratch copies reported 610 errors on both the accepted baseline and the
  revised Python files. Comparing file, message and rule found no additions
  or removals. Ruff passed on changed Python files.
- The local UFW parser resolved the documented dry-run example to an IPv4
  input allow on the client bridge, source /29, gateway destination and
  TCP 11434. No firewall action was taken. The namespace experiment above
  did not include UFW. Container access to native Ollama remains unproven.

Before release the external runtime configuration needs the capability drop
reported missing in review. The release process must retain the Linux override
and both IPAM values. Recreate any existing non-isolated investigation network
under operator control. The remaining operational checks above still apply.

### T314 acceptance

On 2026-12-18 the owner accepted T314 within its disposable scope following
independent verification of the IPv6, Pyright and UFW corrections. Live host
policy, deployment and the T307 and T310 prerequisites remain open.

## T315 runtime mount validation

2026-12-18, #519 and #535, separate follow-up to the accepted networking work.
Independent review demonstrated a false pass with a host Docker socket
added to an otherwise valid mock runtime. The previous check selected only
the token mount.

**Contract.** Rendered the PeriAgent base and Foundry Compose combination
on 2026-12-18 using an empty environment
file and synthetic configuration sources. Both variants require the external
read-only token volume and writable project state volume. Config is either
the read-only project volume or a read-only directory. The
[deployment guide](/DOCS/deployment/production-docker-compose.md#what-the-runtimes-deployment-must-provide)
records how to supply the independent project and directory expectations.
Integrated preflight verifies the entire mount set, volume driver, options
and mountpoints. Infrastructure preflight still requires no runtime.

**Local results.** The five root files listed under T314 passed 256 tests.
Mocked inspections refused a root runtime with a read-write socket bind,
a read-only socket, substituted sources including `/var/run`, wrong types
and modes, missing or duplicate mounts and disguised volume binds.
With `FOUNDRY_GATE_DOCKER_TESTS=1`, all ten tests in
`tests/gate_docker/test_preflight.py` passed. Disposable Docker peers used
both permitted config forms, an unapproved config bind and a harmless extra
bind. No host socket was mounted. No labeled containers, networks or volumes
remained. Pyright 1.1.407 with the same explicit virtual environment as the
T314 comparison reported the same 610 baseline errors and no diagnostic
changes. Ruff passed on changed Python files. The private-address check passed.

**Limits.** This checks declared mounts and Docker metadata at inspection
time. The operator owns the approved directory and its contents. Real
PeriAgent, deployment, host policy and model access were outside this test.

### T315 acceptance

On 2026-12-18 the owner accepted T315 within its local mock and disposable
Docker scope. The mount check runs only in integrated preflight. It does
not establish the safety of directory contents or replace operator review.

Both #519 and #535 remain open. Before real integration, drop the runtime's
raw socket capability, persist both Linux IPAM values and include the Linux
override on recreation, and replace any non-isolated investigation network.
Host firewall approval and positive client-to-Ollama evidence are pending.
Complete T307 and remaining T310, then verify the real integrated deployment.
G1–G6 remain open. Neither acceptance authorizes deployment or inference.

## T316 production refresh support, 2026-12-18

Refs #519 and #535. The operator file selects the Linux overlay for the
entire refresh. A missing file with an existing project bridge, conflicting
settings or unexpected attachments stops refresh. The explicit Linux flag
also requires settings on first setup. The separate gate procedure remains
opt-in. The model-free switch leaves corpus verification enabled.

- Local checks passed for 27 release script cases and 256 focused Compose,
  gate configuration, preflight, frontend packaging and Linux checker tests.
  No Python source, type configuration or Pyright exception changed.
- Docker passed 111 gate tests. With disposable Python peers and the actual
  Linux overlay, the release functions validated a fresh bridge, reread the
  settings in a new shell and verified all three clients after force-recreating
  one. The general peers reached a controlled listener on 443. The isolated
  peer had only loopback IPv6 and no route to that listener or host Ollama.
  The host version endpoint answered locally. All three clients and a general
  outsider timed out on the gateway before firewall authorization. Probes
  were removed. This is pre-permission evidence only.
- Focused review identified recovery for stopped clients and an empty
  project name. Recovery is documented and an empty name now fails closed.
- External runtime evidence includes offline size and timeout tests for
  evidence and gateway responses and disposable identity, mount and capability
  checks. The contract is unchanged. This does not satisfy integrated T401.
- Hosted CI belongs to the PR. Windows, production release, firewall efficacy,
  actual client connectivity, T307, remaining T310 and G1–G6 are pending.
  No inference was requested.

## T317 production database image selection, 2026-12-18

A network-disabled copy of an existing PG15 cluster showed a collation
mismatch with the floating image (2.36 stored, 2.41 available). The
0.8.1-pg15-bookworm image matched both collation and vector extension
versions. A vector operation succeeded and the copied schema matched the
Alembic head. No original cluster was started, upgraded or modified.

Production now accepts a tested tag and digest in the operator environment.
The default remains pg15. Four Compose cases cover portable and production
rendering with and without a selection. Focused independent review found no
material issue. Ruff passed for the changed test. Pyright reported 610 errors
on both trees, with no diagnostics added or removed. No exception changed.
Verify the digest, cold backup and actual running image at deployment.
