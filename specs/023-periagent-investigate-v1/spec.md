# Investigate V1 with PeriAgent and the Foundry gateway

**Feature Branch**: `023-periagent-investigate-v1`

**Created**: 2026-12-14

**Status**: Architecture, six phases and issue governance accepted by the owner
(2026-12-14); revision 3 applies review corrections C1 to C8. **Phases 1 and 2
(T101 to T105, T201 to T203) are authorized**, on a local branch, and are done
offline ([verification.md](verification.md)). The investigation network with its
path allowlist gate, and signed submission tickets, are **accepted in principle**
(2026-12-14). That approves the architecture, not Phase 3 or 5 implementation.
On 2026-12-15 the owner accepted the offline reconciliation against contract
0.12.0-draft and authorized records (R0) and one bounded correction (R1)
under #439; both are done offline ([verification.md](verification.md)). On the
same day Phase 3 slice 1 (T301, T303 and their static tests) was authorized
and is done offline. The owner accepted corrected Phase 3 slice 2 after independent
review within its local mock verification scope. G1 through G6 remain open.
The owner authorized T313 (#439) for offline implementation and review only, and
accepted it after independent review within its local verification scope.
The owner then authorized T306 (Phase 3 slice 3) for offline implementation
only, and accepted it after independent review within its documented offline
scope (it has run against no real deployment). On 2026-12-17 the owner accepted
the Windows and Linux credential remediation within each verified local scope
([verification.md](verification.md#t310-local-credential-remediation-2026-12-17)).
**T310 remains partially open.** The remaining gateway migration and operational
checks, T307, Phase 4 and later, deployment, live requests and provider spending
remain unauthorized.

On 2026-12-18 the owner accepted [T314 networking](verification.md#t314-acceptance)
and [T315 runtime mount validation](verification.md#t315-acceptance)
under #519 and #535 within their local, disposable verification scope.
Host firewall changes, deployment and live inference remain outside that
authorization. AC-43 still requires operational verification.

**Tracking issues** (Phase 6): #439 (adapter, product API and UI), #519 (exposure
and isolation), #535 (credential provisioning and gateway integration), #440
(acceptance).

**Governing records**: ADR-057 (product frontend), ADR-060 and spec 022
(gateway), spec 016 (first product release).

## Input

Owner decisions of 2026-12-14 for a single-user V1:

- Investigate uses the Foundry LLM gateway.
- PeriAgent will select the repository per request against an allowlist that its
  operator manages.
- Existing product routes and UI architecture are kept.
- V1 includes cancellation, model selection, execution settings, budget controls,
  token and money accounting, evidence limitations and rejected citations,
  repository and generation validation, stable idempotent recovery, a correct
  "unavailable selection" message, polling that matches run limits, browser
  session retention and partial findings.
- No new investigation engine, accounting implementation, server-side history or
  user-management subsystem.

## Baseline and target

| | Value |
| --- | --- |
| Foundry at planning | `e34473154ea2cd9380a8a5a2354ec26006b5d176` |
| Accepted contract target | 0.12.0-draft, SHA-256 `57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205` (owner, 2026-12-15). The sole active consumer contract |
| Consumer implementation | Pinned to 0.12.0-draft and the hash above by R1 (2026-12-15), offline only; no erratum active |
| Earlier contract (historical) | 0.11.0-draft, SHA-256 `28a9ab902bddd3669d0f8fffaa45a372f482533a8816aecfa0bc59874b25c9f1`. Kept with its verification records; no dual-contract support |
| Still a draft | The 0.12.0 file lives on an unreleased runtime branch. A republished file changes the hash and must fail the check |

Historical: errata to the 0.11.0 file, as stated by the owner. The 0.12.0-draft
declares the cancel path correctly and describes the other two, so R1 lists no
erratum (the checker keeps the mechanism):

1. Cancel is `POST /v1/investigations/{run_id}/cancel`; the file omits `/cancel`.
2. A cancelled run may carry token and money accounting.
3. `complete: true` is not proof of consumption or invoice accuracy.

## Owner decisions of 2026-12-15 (reconciliation report accepted)

1. 0.12.0-draft is the sole active consumer contract. 0.11.0 and its
   verification records stay as history. No dual-contract support.
2. `unavailable_selection` with no `field` gets the general refusal message.
   No repository error is inferred. Unknown fields keep safe generic handling.
3. Foundry writes the message "No model gateway is configured for the
   investigation service." for `field: llm_endpoint`.
4. A gateway default above a gateway ceiling is an operator preflight
   prerequisite for the first integrated run. Explicit settings stay in
   Phase 5c. No configuration-resolution mechanism is added now.
5. R1 is approved, including repository-ID normalization.

Automated drift enforcement of the contract check (in CI, against a file
Foundry may not hold) is a **future V1 release-hardening consideration**. It
is not implemented now.

## Owner decisions of 2026-12-15, Phase 3 readiness review accepted

1. `FOUNDRY_BIND_ADDRESS` sets the host address of every published port, with
   the secure default `127.0.0.1`. Remote verification of a Linux host uses SSH
   forwarding, not unrestricted binding. The operational impact is documented.
2. The gate is a dedicated Compose profile (`investigation`) built from its own
   Dockerfile with the established provenance labels. Ask-only deployments
   (no profile) must stay operational without it.
3. Proposed gate alias `investigation-gate`; port 8080 for PeriAgent-to-Foundry
   traffic and 8081 for Foundry-to-PeriAgent traffic, to be checked for
   conflicts before they are final.
4. Foundry's Compose owns and creates the explicitly named internal network and
   the token volume.
5. Raw request paths and methods are checked against strict, anchored
   allowlists; a disallowed request gets 404. Legitimate percent-encoded query
   values pass; encoded or ambiguous paths do not. No invented query policy.
6. The gate logs a route label only: no query, body, credential or pin. This
   is verified with synthetic canaries, error paths and container stdout and
   stderr included.
7. An explicit gateway request-body limit with margin over 1 MiB, and a 330 s
   gateway read timeout. Response-size enforcement is distinct from buffering
   settings, and a read timeout (idle time between reads) is distinct from a
   total execution deadline.
8. Docker behavioural tests run in a dedicated CI integration job, once runner
   compatibility is confirmed. Static configuration tests stay in the ordinary
   root suite.
9. A small, non-destructive operator verification script, with documented manual
   equivalents. It prints no secret and changes nothing.
10. Suspected credential exposure prompted precautionary rotation. Unauthorized
    disclosure was never confirmed. Rotate the investigation service token and
    run-signing secret wherever the affected values were used or copied, keeping
    the runtime token consistent with Foundry in each environment. Windows and
    Linux completed this work independently on 2026-12-17.
11. The one-time regeneration of the gateway caller token at cutover is accepted,
    after confirming that it does not unintentionally break existing gateway
    consumers.
12. On the Linux host, `LLM_GATEWAY_TOKEN` is confirmed unset before an
    integrated deployment. The Windows state does not establish the Linux state.

## What a user can do

1. **Run.** Ask a question about an eligible repository and get findings with
   verified citations, through a gateway connection.
2. **Stop.** Cancel a queued or running investigation.
3. **Choose.** Pick the connection, set run limits and model settings, and set a
   token or money budget, within what the deployment accepts.
4. **Judge.** See limitations, rejected and partial findings, the settings used
   and the accounting the runtime reports.
5. **Come back.** Switch repository or reload and still reach the runs of this
   browser session.

## Requirements

### Contract and adapter

- **FR-001** The adapter MUST handle `queued`, `running`, `completed`, `failed`
  and `cancelled`. None of these is reported as "service unavailable".
- **FR-002** Evidence MUST be withheld when the run's `repo_id`,
  `provenance.repo_id`, `provenance.generation_id` or any citation's repository
  or generation differs from the run's pinned values.
- **FR-003** `unavailable_selection` MUST be reported by its `field`:
  `model_alias` as a connection problem; `repo_id` as a repository the
  deployment does not accept; `llm_endpoint` as "No model gateway is
  configured for the investigation service."; no field, or any other value, as
  a general selection refusal. A missing field is never read as a repository
  refusal (owner decision 2). Messages are written by Foundry.
- **FR-004** The adapter MUST cancel at `.../{run_id}/cancel`. A `202` means
  accepted, not ended: the run stays `running` until a poll shows `cancelled`.
  `409 run_already_terminal` leaves the run unchanged; `500 cancel_unavailable`
  changed nothing and may be repeated. (Phase 5a.)
- **FR-005** Every submission MUST send `llm_endpoint: "foundry"`, an approved
  connection name as `model_alias`, and `expected_generation_id`.
- **FR-006** Unknown completion, stop-reason and failure values MUST still be
  tolerated. Error messages shown to the user are written by Foundry; a `field`
  is shown only if Foundry knows it, and `limit` only as a number, range or
  decimal string.
- **FR-007** A money-budget refusal (`unsupported_setting`, field
  `max_cost_usd`) MUST be told apart as price not declared, wrong currency or
  price expiring, by exact match of the three message prefixes the contract
  names. The runtime's message itself is not shown.

### Product API (additive)

- **FR-010** Existing routes keep their paths. New: a cancel route for a run, a
  submission ticket route, and `GET /v1/product/investigation-options`.
- **FR-011** A submission accepts a connection, `limits` and `model_settings`.
  Omitted values are not sent to the runtime. Foundry never clamps or defaults
  them.
- **FR-012** **Recovery.** Before submitting, the client obtains a ticket that
  Foundry signs over the repository, generation, exact upstream request body,
  idempotency key and an expiry. Foundry issues it only for the current
  generation. Submitting a ticket again returns the same run ID for an admitted
  run. No client flag marks a recovery.
- **FR-013** The run record carries status, failure code, limitations, rejected
  citations (statement and reason), effective configuration, routing and
  accounting as the runtime reports them.
- **FR-014** `investigation-options` reports what the runtime says it accepts. If
  the runtime cannot be read, Investigate says so and Ask is unaffected.
- **FR-015** Recovery MUST NOT cause model execution against a replaced
  generation. A ticket whose generation is no longer current is still forwarded,
  so that an admitted run can be observed and cancelled. A run newly admitted by
  that forwarding is cancelled and reported stale. This relies on the contract:
  a mismatched `expected_generation_id` ends a run before any model call. Such a
  run MUST make no model call, incur no provider charge, end, and release the
  active-run slot.
- **FR-016** A tampered or expired ticket, or one for another repository, is
  refused without contacting the runtime.
- **FR-017** Replay facts of contract 0.12.0, for tickets (Phase 5b): an
  identical repeat of an admitted request returns the same run (`200`, new
  admission `202`), also while the run is active, after the repository left
  the permitted list, and whatever the generation; "identical" means equal
  after the runtime's normalization, so a ticket resends every member it was
  issued with, `llm_endpoint` included; the same key with a different body is
  `409 idempotency_conflict`; a pin refused at submission admits no run and does
  **not** consume the key, so a later resend is a new admission and is judged
  again; a request that was never admitted and is sent late is a new
  admission, so only Foundry's expiry (FR-016) protects against it; the
  runtime never sees the ticket; replay needs the runtime's state to persist.
  *(2026-12-24: Foundry's submission also carries a per-run evidence pass in a
  header, outside the body and the idempotency comparison; spec 030.)*
- **FR-018** Repository IDs are canonicalized once, at the product route
  boundary (R1): any UUID representation is converted to the lowercase,
  hyphenated form before lookup, generation check, submission, signing and the
  comparisons on status and citation reads; a value that is not a UUID is still
  refused (`invalid_request`, 400). The runtime compares the identifier exactly
  as written, so only the canonical form is ever sent, and the signed run ID
  carries it. Validation, authorization and generation checks are unchanged.

### Accounting

- **FR-020** Foundry MUST NOT add, subtract, price or estimate. Figures are shown
  as received; money stays a decimal string.
- **FR-021** An absent or null figure is shown as not reported, never as zero.
  With no budget, the UI says the runtime reports no accounting without one.
- **FR-022** The UI MUST name separately: provider-reported tokens, the
  conservative budget charge, and that the invoiced amount is not known. It MUST
  NOT present a budget as a spending cap.
- **FR-023** `complete: false` is shown as a warning. `complete: true` is shown as
  no assurance. The runtime marks `false` durably only for a money-budget
  protocol violation with a priced call unreconciled; after a failed
  accounting write the mark exists only in memory, so a run that failed may
  read `true` after a restart. `true` is neither proof of consumption nor of
  invoice accuracy. A run with a gateway connection that has a declared price
  and a money budget carries money accounting; a token budget carries token
  accounting; neither is reported without a budget.

### UI and lifecycle

- **FR-030** A cancel control is shown for queued and running runs, with the
  statement that provider computation or billing may continue.
- **FR-031** The UI waits at least as long as the run's effective wall time plus
  worker allowance (330 s when unknown) and then offers "check again" instead of
  abandoning the run.
- **FR-032** Run IDs, repository, generation, question and any unanswered ticket
  are kept in browser session storage. No server storage is added.
- **FR-033** A connection, setting or budget the deployment does not offer is not
  selectable. A money budget is offered only where the runtime offers it.
- **FR-034** A run shows its connection, model, elapsed time (from the runtime's
  `created_at` and `updated_at`), stop reason where there is one, and
  completeness limits.

### Repository eligibility (contract 0.12.0; Phase 5c)

- **FR-035** Foundry MUST consume `permitted_repo_ids` and MUST NOT offer a new
  investigation for a repository that is not listed. It keeps no list of its own.
  *(2026-12-24, [spec 030](/specs/030-investigate-all-repositories/spec.md):
  with no list, every ready repository is offered.)*
- **FR-036** Eligibility (the runtime will accept it) and readiness (Foundry has
  a current generation) MUST be shown as different things; a run needs both.
- **FR-037** The list is a required member of 0.12.0 capabilities, so an absent
  list means an older or malformed runtime: eligibility is unknown, not granted
  or denied, and the runtime's refusal is relied on. The list is read when the
  runtime starts; changing it needs a restart, which ends an active run
  `failed` (`interrupted`).
  *(2026-12-24, spec 030: under a contract that allows it, an absent list means
  unrestricted, only with `features.evidence_pass`.)*
- **FR-038** Runs of a repository that is no longer listed stay readable.

### Partial findings (Phase 5e)

- **FR-060** Partial findings of `running`, `failed` and `cancelled` runs are
  shown, labelled unfinished. Once a cancellation is accepted the runtime treats
  the cancelled run's findings as final, and a cancelled run keeps its token
  and money accounting.
- **FR-061** Every partial citation's repository and generation MUST be checked
  (these states carry no top-level generation). Any mismatch withholds all
  partial findings of that response.
- **FR-062** `partial_findings_complete: false` (some findings were lost) and
  `partial_findings_truncated: true` (the response holds fewer than are stored)
  are shown separately. An absent flag is not shown as complete.
- **FR-063** Recorded excerpts are offered only for `failed`, `cancelled` and
  `completed` runs; an active run's citations are not yet ready.
- **FR-064** After the generation is replaced, findings and excerpts are
  withheld with a reason; status, failure code, accounting and cancellation stay
  available, for completed runs too.

### Deployment

- **FR-040** By default every published Foundry port MUST bind to loopback. The
  operator override is the environment variable `FOUNDRY_BIND_ADDRESS`, whose
  default is `127.0.0.1`; no other address appears in the repository.
  Remote access is by SSH forwarding, or an explicit operator choice with no
  address in the repository.
- **FR-041** The runtime MUST be on a dedicated network, `foundry-investigation`,
  and not on Foundry's general network. Only investigation peers may use 8080
  and only Foundry peers may use 8081. From the runtime only approved evidence reads and the
  gateway's limits, pin and completion routes may succeed (FR-045).
- **FR-042** A generated gateway token MUST be mountable read-only by the runtime
  without editing `.env` (spec 022 FR-002, FR-047).
- **FR-043** FR-040, FR-041, FR-044, FR-045, FR-049, FR-052 and FR-053 MUST be verified **before any
  integrated live investigation**, paid or not. Integrated runs require the
  loopback default.
- **FR-044** Operator-wide capture is off, and the runtime's API token, the
  gateway caller token and the gateway admin secret differ.
- **FR-045** The runtime MUST NOT be able to execute a model except through the
  gateway's authenticated, pinned completion route: not through `/generate`,
  summarization, or any orchestrator route that calls a model (#519).
- **FR-046** The gate MUST allow only the approved method and path pairs and
  refuse everything else, including encoded-path and path-normalization
  variants of allowed or refused routes. All four evidence reads require exact policy membership before forwarding.
  No allowed evidence route may cause a
  model to run, directly or indirectly.
  *(2026-12-24, spec 030: with no list, exact membership is replaced by a
  per-run pass that the orchestrator enforces.)*
- **FR-047** The gate MUST keep authentication, cancellation propagation,
  timeouts and request-size behavior as they are without it, MUST NOT retry
  model inference, and MUST NOT log credentials or sensitive content.
- **FR-048** The gate MUST NOT be bypassable through host-published ports. The
  direction from Foundry to the runtime MUST be restricted too. Ask and
  ingestion behavior MUST be unchanged.
- **FR-049** The gate MUST match the connection peer network, listener, method
  and raw URI together. Unknown peers, wrong networks and wrong listeners
  MUST be refused before proxying. Forwarding headers confer no authority. Neither listener may let a caller choose the
  upstream, or bypass authentication or authorization that the upstream
  applies. If a test shows otherwise, work stops and the gap is reported.

- **FR-052** A deployment policy MUST independently restrict gate evidence
  access to 1-100 unique lowercase canonical repository UUIDs. Missing or empty
  means zero reads. Invalid input prevents startup. Preflight requires exact
  agreement with the operator list, generated gate policy, both effective
  configurations and runtime capabilities. No request-time eligibility call.
  General evidence access, run admission, historical citations, generation
  checks and deferred per-user authorization remain separate.
  *(2026-12-24, [spec 030](/specs/030-investigate-all-repositories/spec.md):
  missing, empty or `*` now means no list, not zero reads; evidence reads then
  require a per-run pass for one repository and generation.)*
- **FR-053** Before live integration the Foundry adapter MUST bound response
  reads to 524,288 decoded bytes, bound decompression and total elapsed time,
  close on overflow, error or cancellation and preserve error translation.
  The runtime's corresponding response limits need implementation and
  verification evidence before T401; a statement is not enough (owner,
  2026-12-16).

### Conformance

- **FR-050** Contract tests MUST run in CI without any external file and MUST NOT
  skip.
- **FR-051** A check against the authoritative file MUST fail, not skip, when the
  file is missing or its SHA-256 differs, and MUST allow only the listed errata.

## Acceptance criteria

AC-14 is the **first integrated checkpoint, not product acceptance**. V1 is
accepted only when AC-01 to AC-42 hold or are recorded as not verified and
accepted by the owner.

| # | Observable result | Covers |
| --- | --- | --- |
| AC-01 | A mock `cancelled` run returns product status `cancelled`, HTTP 200 | FR-001 |
| AC-02 | A mock result with another repository ID shows no evidence | FR-002 |
| AC-03 | `model_alias`, `repo_id`, `llm_endpoint`, no field and an unknown field give the messages of FR-003: connection, repository, no gateway, and the general message for the last two | FR-003 |
| AC-04 | The product cancel route reaches `/cancel`; `already terminal` returns the terminal record | FR-004, FR-010 |
| AC-05 | The submitted body names `foundry`, the connection and the generation, and omits unset settings | FR-005, FR-011 |
| AC-06 | **Admitted, response lost**: resubmitting the ticket sends a byte-identical body and key and yields one upstream run and the same run ID, before and after a generation change | FR-012, FR-015 |
| AC-07 | Money strings and nulls arrive in the browser byte-for-byte; no figure appears when none was sent | FR-020, FR-021 |
| AC-08 | Limitations and each rejected citation's reason are visible in the UI | FR-013 |
| AC-09 | After switching repository and after a reload, an active run is listed and can be read and cancelled | FR-032 |
| AC-10 | From another host, every Foundry port refuses connections in the default configuration | FR-040 |
| AC-11 | Network isolation, shown four ways: (a) Docker reports that the dedicated network holds only the runtime and the gate, and the runtime container is not on the general network; (b) from the runtime, connections to the general-network addresses of the database, ingestion, vector, model and orchestrator containers fail; (c) from the runtime, connections to every published port through the host gateway address and every host address fail; (d) through the gate only approved source, listener, method, raw path and repository combinations succeed | FR-041, FR-043, FR-045, FR-049, FR-052 |
| AC-43 | On native Linux only ingestion, orchestration and the model service join the local Ollama client bridge. Each reaches the native version and tags endpoints under the approved host policy. A general-only probe cannot. The unprivileged runtime has no raw sockets, gateway, additional network or non-loopback IPv6. Host services, direct Ollama and controlled off-network provider connections fail while authorized controls work. | FR-041, FR-045, FR-048 |
| AC-12 | CI reports zero skipped contract tests; the authoritative check exits non-zero with the file absent or altered | FR-050, FR-051 |
| AC-13 | Ask and ingestion behaviour are unchanged (existing tests pass unchanged); from the runtime, `/generate`, summarize, `/v1/rag`, `/v1/rag/simple`, unapproved evidence, Ask and gateway admin routes are refused; a disconnect, size refusal and timeout behave through the gate as they do directly; any `llm_service` change is a separately reviewed access control only | FR-045 |
| AC-33 | Encoded, double-encoded, dot-segment, duplicate-slash, case and trailing-slash variants, and other methods on allowed paths, are refused and never reach an unlisted route | FR-046 |
| AC-34 | Calling every allowed evidence route makes no generation, embedding or summarization request | FR-046 |
| AC-35 | Gate logs from a run with a token and source content contain neither; an upstream failure or timeout produces exactly one upstream inference request | FR-047 |
| AC-36 | From Foundry's network only the listed runtime routes on 8081 are reachable through the gate | FR-048, FR-049 |
| AC-37 | A never-admitted stale submission ends with no model call and no provider charge, and a new run can start; a failed cancellation is reported and the run ID stays usable to observe and cancel it | FR-015 |
| AC-38 | Uppercase, braced, `urn:uuid:` and unhyphenated forms of a repository ID are canonicalized once and the same canonical ID reaches the generation check, the submission, the signed run and the status and citation comparisons; a non-UUID is refused 400; a run signed for another repository stays unreadable | FR-018 |
| AC-40 | 12 routes x 2 sources x 2 listeners yield 12 forwards to the correct upstream exactly once and 36 refusals (404) with zero upstream deliveries. No request chooses its upstream. Credentials reach the upstream unchanged and the gate never adds or replaces them. | FR-041, FR-049 |
| AC-41 | All four reads forward only listed canonical IDs and preserve query bytes. Other IDs get 404 with zero deliveries. Verify deny-all, malformed startup refusal, addition and removal on recreation and preflight refusal on empty or divergent policy. *(2026-12-24: the deny-all and empty-policy expectations are replaced by spec 030.)* | FR-052 |
| AC-42 | Exact cap passes. Excess, chunked, misleading length, compressed, incomplete and slow streams have bounded consumption and time. Verify early close and cancellation. | FR-053 |
| AC-39 | A completed run with completion `none`, stop reason `foundry_unavailable` and no findings is shown as ended without an answer, worded as Foundry being unable to read the repository's evidence, never as a service outage | FR-001, FR-013 |
| AC-14 | One unpriced investigation through the gateway ends `completed` with a citation that opens (separately authorized) | first checkpoint |
| AC-15 | A finished run shows connection, model, elapsed time and stop reason | FR-034 |
| AC-16 | The three price refusals give three different messages | FR-007 |
| AC-17 | An unlisted repository is not offered and cannot be submitted; readiness and eligibility are shown separately. *(2026-12-24: applies when a list is configured; spec 030.)* | FR-035 to FR-037 |
| AC-18 | Two permitted repositories run one after the other, each citing only its own files; an ineligible one is refused by the runtime | FR-002, FR-035 |
| AC-19 | A live cancellation ends the run `cancelled` with its accounting | FR-004, FR-030 |
| AC-20 | With the gateway unavailable or the connection unapproved, the refusal is clear, no run is admitted and Ask behaves as it does without Investigate | FR-003, FR-006 |
| AC-21 | After restarting Foundry, a finished run is readable; after restarting the runtime, an active run shows `failed` (`interrupted`) and earlier runs stay readable | FR-032 |
| AC-22 | **Never admitted, generation changed**: the ticket yields a stale refusal, the mock records no model call and the newly admitted run is cancelled | FR-015 |
| AC-23 | A live replay of an admitted ticket yields the same run and no second model execution | FR-012 |
| AC-24 | With a token budget and then a money budget, figures match the runtime's response; an incomplete flag is shown | FR-020 to FR-023 |
| AC-25 | A run with limitations and a rejected citation shows both | FR-013 |
| AC-26 | Every citation of the acceptance runs opens the cited lines of the pinned repository and generation, and matches its recorded excerpt | FR-002, FR-063 |
| AC-27 | A priced run with a declared USD price reports money accounting (**separately authorized**) | FR-007, FR-020 |
| AC-28 | Investigation quality is assessed on questions and ground truth fixed before any run, with thresholds the owner sets beforehand, following the evaluation methodology in `DOCS/audit/08-RAG-Quality-Evaluation-Methodology.md` (**separately authorized**) | product value |
| AC-29 | Partial findings appear for running, failed and cancelled runs, labelled unfinished | FR-060 |
| AC-30 | Incomplete and truncated give two different notices | FR-062 |
| AC-31 | A partial citation from another repository or generation withholds all partial findings while status and cancel still work | FR-061, FR-064 |
| AC-32 | Excerpts are offered only for ended runs | FR-063 |

## Conflicts and limits to accept

- **Spec 016 plan** says to bind run IDs to authorized callers. V1 has one user
  and no caller identity (#438 decision), so this is **not met**. Signed run IDs
  still bind repository and generation. External exposure stays gated (#208).
- **Spec 016 plan** says resumable runs need a separate product decision. FR-032
  is browser-session retention only; accepting this spec is that decision, for
  that scope.
- FR-045 restricts the runtime. `/generate` stays unauthenticated for processes
  on the host and containers on Foundry's general network; that part of #519
  remains open.
- One active run per deployment (runtime). Foundry adds no queue or rate policy.

## Out of scope

User accounts, repository grants, run history on the server, administrative
ceiling editing from Foundry, a second accounting ledger, streaming, the
runtime's `direct` endpoint, changes to Ask, gateway redesign.
