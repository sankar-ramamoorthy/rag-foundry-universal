# Tasks: Investigate V1

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md). **Phases 1 and 2 are
authorized and done.** The 0.12.0 records (T106) and correction (T107) were
authorized on 2026-12-15 under #439 (roadmap Phase 6), as were Phase 3 slice 1
(T301, T303 and their static tests, done offline) and slice 2 (the gate:
T302, T308, T309, T305 and the rest of T304, initially tested against mock upstreams in
disposable Docker containers; no deployment, no live service). The owner
accepted the corrected gate under #519 and #535 after independent review.
T313 alone was then authorized for offline implementation and review, and is
accepted within its local verification scope. T306
(slice 3) was then authorized for offline implementation only and is accepted
after independent review within its documented offline scope. The owner
accepted the local credential portion of T310 on 2026-12-17. Remaining operator
tasks and later phases are unauthorized. Tests are written before or with each
change.

## Phase 1: contract and adapter compatibility (#439)

- [x] T101 Conformance: consumer definitions and fixtures, never skipped; checker
  script with pinned SHA-256 and listed errata; remove the skip-if-absent test
  (FR-050, FR-051, AC-12)
- [x] T102 Adapter: `cancelled` and new error codes; `unavailable_selection` by
  `field` (FR-001, FR-003, FR-006, AC-01, AC-03)
- [x] T103 Adapter and route: validate `repo_id` and `provenance.repo_id`
  (FR-002, AC-02)
- [x] T104 Product record: `limitations`, `rejected_citations`, `failed` and
  `cancelled` statuses, never reported stale; regenerate OpenAPI and types
  (FR-013)
- [x] T105 UI: show limitations and rejected citations; new stop reasons; wait
  330 s and offer "check again" (FR-031, AC-08)

## Contract 0.12.0 correction (#439, roadmap Phase 6; authorized 2026-12-15)

- [x] T106 R0, records only: spec, plan, tasks, enabling note, status and
  verification updated for the owner's five decisions, the gate and Phase 4
  parameters, and the open gates G1 to G6
- [x] T107 R1, bounded code change, no later-phase work (FR-003, FR-018,
  AC-03, AC-38, AC-39):
  - consumer pinned to 0.12.0-draft and the accepted SHA-256; no active
    erratum, mechanism kept; the checker run against the exact file
  - drift test: missing cancel route replaces the obsolete erratum case
  - refusal messages: no field is general; `llm_endpoint` has its own
    message; unknown fields stay generic
  - repository IDs canonicalized at the product route boundary, with tests
    for noncanonical and invalid values and for signed-run scoping
  - error-body examples and a completed `foundry_unavailable` case; wording
    that Foundry could not read the repository's evidence
  - verification recorded with actual results; offline apart from integrated
  - not done, by decision: canonicalizing `repo_id` on product routes other
    than the investigation routes (readiness, orient, Ask and the rest)

## Phase 2: minimum gateway investigation (#439)

- [x] T201 Send `llm_endpoint: "foundry"` with the configured connection
  (FR-005, AC-05)
- [x] T202 Commented `INVESTIGATE_*` and `INVESTIGATION_*` entries in
  `.env.example`; update the enabling note with connection approval
- [x] T203 Offline test of a full gateway-shaped run through the product routes

## Phase 3: secure deployment configuration (#519, #535)

The gate is accepted in principle (plan, C4). The owner's Phase 3 decisions of
2026-12-15 are in the specification and the plan. **Slice 1 (T301, T303 and
their static tests) is done offline. Corrected Slice 2 is accepted for local mock coverage only** ([verification.md](verification.md)). Slice 3 (T306) is accepted
within its offline scope. The operator tasks and every live step are **not
authorized**. Slice 2 intentionally updated two
Slice 1 test assumptions (the frontend-only profile in
`tests/test_frontend_packaging.py`, the `ragnet`-only network in
`tests/test_compose_exposure.py`), keeping their security and Ask-only guarantees.

- [x] T301 Slice 1. Every published port reads
  `${FOUNDRY_BIND_ADDRESS:-127.0.0.1}:host:container`, test compose included
  (FR-040, AC-10). Documents the impact on remote verification (SSH forwarding)
- [x] T302 Slice 2 (named-interface and peer checks accepted locally). `foundry-investigation` network, profile `investigation`,
  `gate/` Dockerfile with provenance labels, alias `investigation-gate`,
  listeners 8080 and 8081, and the path allowlist gate (FR-041, FR-045, FR-049).
  Read timeout 330 s and a body limit with margin over 1 MiB, replacing the
  figures below, which are the runtime's minimums. Explicit `name:` for network and volume; `internal: true`; the
  routes, sizes and timeouts in the plan's integration parameters (320 s
  read timeout on gateway routes, explicit body limit, `X-Foundry-Pin`
  passed, retry off, no truncating buffering)
- [x] T303 Slice 1. `foundry-gateway-token` volume in both compose files and
  their merged configurations; check the mount passes
  `prod-refresh.sh` mount checks (FR-042). Done: `llm_service` mounts the
  volume at `/gateway-token` in both files (nothing else does). Explicit volume name; `LLM_GATEWAY_TOKEN` unset
  (a supplied value keeps the model service from writing the file); the
  start order of the plan; no attachment of the runtime to the general network
- [x] T308 Slice 2 (AC-40 and gate portion of AC-41 accepted locally). Gate allowlist: exact method and path, encoded and normalized
  variants refused, no gate port published, Foundry to runtime restricted
  (FR-046, FR-048, AC-33, AC-36)
- [x] T309 Slice 2 (done). Allowed evidence routes run no model, by test; no credential or
  content in gate logs; no inference retry (FR-046, FR-047, AC-34, AC-35)
- [x] T304 CI assertions (accepted locally, the Docker job has not yet run on a
  remote runner). Slice 1: static tests over the merged compose
  configurations (binding, volume, no credential value, Ask-only service set;
  `tests/test_compose_exposure.py`). Slice 2 includes network
  membership, allowlist and listener-isolation tests, Docker behavioural tests
  in a dedicated CI job (`investigation-gate`, `tests/gate_docker`); runner
  compatibility rests on the hosted runner's own Docker and is unconfirmed
  until the job runs remotely; Ask and ingestion tests unchanged (AC-13)
- [x] T305 Slice 2 (done). Gate tests: disconnect closes the upstream request, no retry, size and
  timeout behavior unchanged (AC-13)
- [x] T311 Slice 2 (#519, #535). Independent deployment allowlist on all four
  reads, fail closed on invalid policy, preserve query bytes (FR-052, AC-41).
- [x] T312 Slice 2 (#519). Verify 48 decisions and all upstream observations,
  repeat mutations, regressions and baseline comparison before acceptance.
- [x] T313 Separate adapter correction (#439), accepted for local verification
  only after independent review. Mandatory before any integrated
  run (FR-053, AC-42). Stream bounded responses in investigation_http.py,
  including error bodies. Verify cleanup and limits in test_investigation_http.py.
  Check the runtime's corresponding limits separately before live use.
- [x] T306 Slice 3 (#519, #535), **accepted within its offline scope after
  independent review** (generated files compared whole, disjoint subnets,
  writable model-service token mount; see verification.md). It has run against
  no real deployment, and a pass closes no gate.
  `scripts/investigation_preflight.py`: fail on missing or divergent
  repository policy across its five sources (AC-41, FR-052), FR-044, release
  identity, Compose and Engine compatibility, network identities against Docker
  attachments, and the runtime's network and read-only mount. Read-only, prints
  no credential. Deployment note and manual equivalents in the release guide
- [x] T314 (#519 Phase 6 O and #535 Phase 6 A). Implement isolated
  investigation networking, optional native Linux client bridge and read-only
  checks. [Disposable verification](verification.md#t314-native-linux-networking)
  accepted by the owner on 2026-12-18. AC-43 on the deployed stack
  remains with T307.
- [x] T315 (#519 and #535). Check the complete PeriAgent mount set against
  independently approved sources and access modes. [Local verification](verification.md#t315-runtime-mount-validation)
  was accepted by the owner on 2026-12-18. Real runtime verification
  stays with T307.
- [x] T316 (#519 and #535). Preserve native Linux Ollama networking through
  production refresh, verify membership and support a model-free corpus check.
  Keep gate deployment separate. Live checks remain with T307.
- [x] T317 (#519 and #535). Keep the default production database image and
  support a verified pgvector tag and digest for existing PG15 data.
- [ ] T310 **Operator, partially open. Required before deployment and any live
  integration (including T402).**
  - [x] On 2026-12-17 Windows and Linux independently rotated the investigation
    service token and run-signing secret, updated the matching runtime token
    and retired affected container configurations. The owner accepted both
    [local results](verification.md#t310-local-credential-remediation-2026-12-17).
  - [ ] Confirm `LLM_GATEWAY_TOKEN` is unset on Linux before cutover. Migrate
    from the direct model alias to an approved gateway connection as described
    in the [enabling note](/DOCS/notes/20261124-enabling-investigate.md).
  - [ ] Under separate authorization, recreate the orchestrator with the updated
    configuration. A restart is insufficient. Verify the effective gateway and
    runtime credential configuration. Record dates only. G1 through G6 remain open.
- [ ] T307 **Operator**, in two parts: **a** the gate and network up, checked
  with a throwaway probe container on the internal network and no runtime; **b**
  the real runtime. Deploy and record AC-10 and AC-11 (membership,
  connections to known container addresses and to published ports from the
  runtime, gate routes), capture off and distinct tokens (FR-043, FR-044).
  Run the preflight's infrastructure stage in **a** (with the probe removed) and
  its integrated stage in **b**. Record AC-13's route refusals; its disconnect,
  size and timeout behaviour stays open until G4. Probes send no credential on
  POST routes, so none can run a model

## Phase 4: first unpriced end-to-end run (#535, #440)

Blocked on phases 2 and 3 and a separate authorization.

- [ ] T401 Preflight: T313 accepted; the integrated preflight exits 0; the
  runtime's response limits implemented and verified, with evidence (a statement
  is not enough); isolation recorded; T310 done; connection approved; local
  model; no money budget, and no monetary ceiling set in PeriAgent (its
  `max_cost_usd` ceiling makes the runtime refuse unpriced connections); gateway ceilings at or above the runtime's defaults (owner
  decision 4); repository listed as permitted by the runtime and Foundry has a
  current generation for it; `LLM_GATEWAY_TOKEN` unset in Foundry
- [ ] T402 **One** run; record outcome, stop reason, a citation opened and the
  effective configuration (AC-14, first checkpoint only)

## Phase 5: product controls (#439)

- [ ] T501 (5a) Cancel: backend method, product route, button and wording; no
  current-generation check on cancel (FR-004, FR-010, FR-030, AC-04)
- [ ] T502 (5b) Submission ticket route and submit-by-ticket (FR-012, FR-015,
  FR-016). Tests: admitted and response lost, generation unchanged and changed
  (AC-06); never admitted and generation changed (AC-22); tampered, expired and
  wrong-repository tickets; never-admitted stale run ends with no model call
  or charge and releases the slot; cancellation failure and recovery of the
  admitted run ID (AC-37)
- [ ] T503 (5b) Session-storage run list above the repository view (FR-032,
  AC-09)
- [ ] T504 (5c) `investigation-options` route; connection, limits, settings and
  budget form, unset values omitted; price refusals (FR-007, FR-011, FR-014,
  FR-033, AC-05, AC-16)
- [ ] T505 (5c) `permitted_repo_ids`: eligibility apart from readiness (FR-035 to
  FR-038, AC-17)
- [ ] T506 (5d) Accounting, effective configuration, connection, model and
  elapsed time (FR-020 to FR-023, FR-034, AC-07, AC-15)
- [ ] T507 (5e) Partial findings: states, scope check, incomplete and truncated
  notices, excerpt readiness, withholding without hiding lifecycle (FR-060 to
  FR-064, AC-29 to AC-32)

## Integrated gates (all open)

Offline conformance is recorded separately and does not close these.

- [ ] G1 Runtime network isolation (T307, AC-11)
- [ ] G2 Compatibility with the real gateway (T402)
- [ ] G3 Compatibility with the real evidence service (T402, AC-34)
- [ ] G4 Cancellation propagation through the gate (T305, AC-19, AC-35). Mock-upstream evidence exists (verification.md, slice 2); not integrated evidence
- [ ] G5 Provider accounting (T603, AC-24, AC-27)
- [ ] G6 Answer quality (T604, AC-28)

## Future release hardening (not authorized, not planned for V1 work)

- [ ] T701 Automated contract-drift enforcement: run the check against the
  runtime's file in CI or at release. Needs a decision on where the file
  lives. Recorded as a V1 release-hardening consideration only

## Phase 6: final acceptance (#440)

- [ ] T601 **Operator**: two permitted repositories and an ineligible one
  (AC-18); cancel (AC-19); gateway unavailable (AC-20); restarts (AC-21); replay
  (AC-23)
- [ ] T602 Accounting completeness, limitations and citation integrity (AC-24 to
  AC-26)
- [ ] T603 Priced run with a declared USD price; **separately authorized**
  (AC-27)
- [ ] T604 Quality assessment: questions, ground truth and thresholds fixed
  first; **separately authorized** (AC-28)
- [ ] T605 Regression proof for Ask, ingestion and the gateway (AC-13)
- [ ] T606 Record every criterion and what was not verified; update
  `DOCS/status.md`, the enabling note and `DOCS/index.md`

## Issue updates (not posted)

- #439 covers T313 (FR-053, AC-42), required before live integration.
  Caller binding remains waived for single-user V1.
- #519 covers binding, peer direction, route restriction and independent
  repository policy enforcement in Phase 3. Local caller
  authentication stays open.
- #535 covers token provisioning and policy agreement at preflight. Phase 4
  is its first live integration.
- #440: Investigate pass is phases 4 and 6.
