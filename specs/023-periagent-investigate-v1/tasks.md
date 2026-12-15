# Tasks: Investigate V1

Spec: [spec.md](spec.md). Plan: [plan.md](plan.md). **Phases 1 and 2 are
authorized and done.** Later phases are not authorized, including the parts whose
architecture is accepted in principle. Tests are written before or with each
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

## Phase 2: minimum gateway investigation (#439)

- [x] T201 Send `llm_endpoint: "foundry"` with the configured connection
  (FR-005, AC-05)
- [x] T202 Commented `INVESTIGATE_*` and `INVESTIGATION_*` entries in
  `.env.example`; update the enabling note with connection approval
- [x] T203 Offline test of a full gateway-shaped run through the product routes

## Phase 3: secure deployment configuration (#519, #535)

The gate is accepted in principle (plan, C4). Implementation is **not**
authorized.

- [ ] T301 Loopback bind default for every published port, test compose included
  (FR-040)
- [ ] T302 `foundry-investigation` network and the path allowlist gate (FR-041,
  FR-045)
- [ ] T303 `gateway-token` volume in both compose files; check the mount passes
  `prod-refresh.sh` mount checks (FR-042)
- [ ] T308 Gate allowlist: exact method and path, encoded and normalized
  variants refused, no gate port published, Foundry to runtime restricted
  (FR-046, FR-048, AC-33, AC-36)
- [ ] T309 Allowed evidence routes run no model, by test; no credential or
  content in gate logs; no inference retry (FR-046, FR-047, AC-34, AC-35)
- [ ] T304 CI assertions: bind addresses, network membership, allowed and refused
  routes through the gate; Ask and ingestion tests unchanged (AC-13)
- [ ] T305 Gate tests: disconnect closes the upstream request, no retry, size and
  timeout behavior unchanged (AC-13)
- [ ] T306 Deployment note: SSH forwarding, operator steps, runtime network and
  read-only mount, `/generate` residual for local callers
- [ ] T310 **Operator, mandatory before deployment**: rotate the investigation
  service token and `INVESTIGATE_RUN_SECRET`; move from a direct model alias to
  an approved gateway connection (enabling note)
- [ ] T307 **Operator**: deploy and record AC-10 and AC-11 (membership,
  connections to known container addresses and to published ports from the
  runtime, gate routes), capture off and distinct tokens (FR-043, FR-044)

## Phase 4: first unpriced end-to-end run (#535, #440)

Blocked on phases 2 and 3 and a separate authorization.

- [ ] T401 Preflight: isolation recorded; connection approved; local model; no
  money budget; repository and generation match the runtime's configuration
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
  FR-038, AC-17); **needs 0.12.0**
- [ ] T506 (5d) Accounting, effective configuration, connection, model and
  elapsed time (FR-020 to FR-023, FR-034, AC-07, AC-15)
- [ ] T507 (5e) Partial findings: states, scope check, incomplete and truncated
  notices, excerpt readiness, withholding without hiding lifecycle (FR-060 to
  FR-064, AC-29 to AC-32)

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

- #439: V1 scope is spec 023; caller binding waived for single-user V1.
- #519: phase 3 covers binding, runtime network and route restriction;
  authentication for local callers stays open.
- #535: phase 3 covers token provisioning; phase 4 is its first live integration.
- #440: Investigate pass is phases 4 and 6.
