# Feature Specification: every ready repository can be investigated

**Spec**: 030

**Status**: DRAFT for review, 2026-12-24. **Specification only.** No implementation or
deployment is authorised by this document, and spec 023 is not edited by it.

**Tracking issue**: [#551](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/551)

**Roadmap context**: Phase 6 A, Investigate operational readiness (after #439).

**Plan and tasks**: [plan.md](plan.md), [tasks.md](tasks.md). **Decision record**:
[ADR-062](/DOCS/adr/ADR-062-investigate-repository-eligibility.md) (proposed).

## Owner decision (2026-12-24)

Every successfully ingested, ready repository is automatically eligible for
Investigate. A user does not edit a file, register a repository ID, authorize a
repository or recreate a container. An explicit restriction stays available to a
deployment that wants one. Foundry remains the product authorization authority.

The product workflow is: **ingest, repository ready, select a model, investigate.**

## Cross-project input

The investigation runtime's side is its own specification, PA-10, on branch
`pa10-all-repositories` of the runtime repository. The owner asked for it to be
reviewed for this work. It was read there, read-only, on 2026-12-24; the LAB
repository was not read.

| File, as staged and **not yet committed** | SHA-256 as read |
| --- | --- |
| `specs/002-all-repositories/spec.md` (status "approved by the owner") | `a8853267061e2b751bc69941187d2b65a8ef77fb77d6f41c2b6c93371a66d8b4` |
| `contracts/openapi-0.13.0-draft.json` | `1c817e569a2ea2874c7a07a98c29fed1ce556af985f505ff8d302f95807c2a6a` |

The PA-10 specification is approved. Its runtime code is staged work in progress
and was **not** verified by running it. Nothing below relies on it being finished.

Interface facts taken from it:

1. Contract `0.13.0-draft` differs from `0.12.0-draft` in one rule:
   `Capabilities.permitted_repo_ids` is no longer required. Absent means every
   repository; present keeps its earlier meaning (at least one entry). The other
   differences are version strings and descriptions.
2. The runtime is unrestricted when `PERIAGENT_REPO_IDS` is unset, empty or `*`
   and `PERIAGENT_MEALIE_REPO_ID` is unset. A UUID list still restricts it.
3. Unrestricted, it accepts any canonical lowercase UUID and still binds each run
   to that one repository and a generation.
4. A repository Foundry cannot serve ends the run at the initial orient, before
   any model call.

## Problem

A newly ingested repository cannot be investigated until its ID is added to a
policy file and the gate and runtime are recreated. The page disables the model
dropdowns, so it looks as if no model is available.

## Where eligibility is enforced afterwards

| Layer | Today | After |
| --- | --- | --- |
| Product submission (`POST .../investigations`) | current generation must be ready; listed, when a selection is sent | current generation must be ready; listed only when a list is configured |
| Gate, evidence reads | listed repositories only; empty list denies all | any canonical repository ID by default; a configured list still restricts |
| Legacy evidence routes behind the gate | serve only a ready generation | unchanged |
| Runtime | listed only | any canonical UUID by default, bound per run |
| Foundry result checks | repository and generation of every reference | unchanged |

## Requirements

### Eligibility

- **FR-001** A repository is eligible for a **new** investigation when Foundry
  has a current ready generation for it and no configured restriction excludes
  it. Eligibility needs no other registration.
- **FR-002** A nonexistent, deleted, building or failed repository MUST be refused
  at product submission before the runtime is contacted.
- **FR-003** Eligibility, readiness, model availability and runtime connectivity
  MUST be reported as different things. A runtime or gateway failure MUST NOT be
  shown as a repository being ineligible, and the reverse.

### Gate

- **FR-010** `GATE_PERMITTED_REPO_IDS` unset, empty or exactly `*` MUST admit
  evidence reads for every canonical lowercase hyphenated repository UUID, and
  only for that form.
- **FR-011** A non-empty list MUST restrict exactly as today (1 to 100 unique
  canonical UUIDs). Any other value, including `*` mixed with IDs, MUST prevent
  start without echoing the value.
- **FR-012** Unchanged: the route and method allowlist, raw-path matching,
  listener and peer rules, network isolation, no published port, no request-time
  eligibility call, header handling, log fields, body limits and timeouts. The
  gateway and runtime routes MUST decide exactly as before.

### Orchestrator and product API

- **FR-020** The adapter MUST accept `0.13.0-draft`. Under it an absent
  `permitted_repo_ids` means unrestricted; an explicit null or an empty list is
  malformed.
- **FR-021** Recommended, decision D1: during the transition the adapter also
  accepts `0.12.0-draft`, under which the field stays required. Any other version
  is refused.
- **FR-022** A configured restriction MUST still be applied before submission
  (spec 023 FR-035, now conditional on a list being present).
- **FR-023** The product API schema does not change:
  `InvestigationOptions.permitted_repo_ids` is already optional. Its null value
  means "no restriction configured", and the adapter MUST NOT produce null from a
  malformed or unreadable capabilities answer.

### Page

- **FR-030** With no restriction, the page MUST treat the selected ready
  repository as eligible and MUST NOT disable the connection or model controls on
  repository grounds.
- **FR-031** With a restriction that excludes the repository, the page MUST say
  that this deployment restricts Investigate to certain repositories and that the
  operator changes the list (#551).

### Preflight and deployment

- **FR-040** Preflight MUST support both modes and report which one it checked.
  Unrestricted: the gate's environment and generated keys, the runtime's
  environment and its capabilities all say so. Restricted: exact agreement as
  today. A mixed state MUST fail.
- **FR-041** `--policy-file` becomes optional: without it the expected mode is
  unrestricted (decision D3).
- **FR-042** Preflight MUST fail when the runtime reports a contract version the
  deployed Foundry does not accept.
- **FR-043** `PERIAGENT_MEALIE_REPO_ID` MUST still be unset or empty.

## Guarantees kept, and the one that is given up

Kept: per-run repository and generation binding (runtime) and Foundry's check of
every returned reference and citation; signed run IDs; the gate's route, method,
peer and network rules; model access only through the pinned gateway; budgets and
ceilings; bounded adapter reads.

**Given up by default:** the gate no longer limits *which* repository the runtime
may read. Today a faulty or compromised runtime reaches only listed repositories.
Unrestricted, it can read, through the four evidence reads, any ready repository
whose ID it knows or derives. Repository IDs are derived from the source URL
(UUIDv5), so they are not secrets. Content is not yet screened for secrets (#548).
The owner's decision accepts this; a list restores the earlier boundary.

## Concerns with PA-10, for the owner

1. **Deploy-together.** PA-10 says the runtime, gate and orchestrator must be
   deployed together because the orchestrator accepts one version. Accepting both
   versions for a transition (D1) removes that: Foundry can go first and nothing
   breaks. It departs from spec 023's "no dual-contract support" (2026-12-15).
2. **No deny-all.** An empty list used to deny every evidence read and now allows
   every one. A deployment relying on empty to block reads would be opened by the
   upgrade. No `none` value is proposed; not starting the investigation profile
   turns Investigate off.
3. **The contract is not committed.** Foundry cannot pin its hash until it is.
4. **Rollback.** A `0.12.0-draft` runtime refuses to start without a list, and the
   old gate reads an empty list as deny-all. The policy file must be kept until
   rollback is no longer wanted.
5. **Wording.** PA-10 marks the optional restriction "proposed"; the owner's
   statement for this work requires it. This spec treats it as required.

## Related limits, not changed here

- Spec 029 (structural reads, not implemented) uses the same list and says an
  empty list means zero reads (its FR-011). This spec supersedes that sentence.
- A repository ingested before ORIENT (#197) is ready but answers `orient` with
  409, so a run ends before any model call; re-ingestion fixes it. The three
  repositories in the running deployment on 2026-12-24 all answered 200.
- Deleting a repository does not remove earlier run records or their recorded
  excerpts from the runtime's state; a holder of the signed run ID can still read
  them through Foundry.
- No per-user authorization (#438).

## Decisions requested

| # | Question | Recommendation |
| --- | --- | --- |
| D1 | Accept both `0.12.0-draft` and `0.13.0-draft` for a transition? | Yes; remove 0.12 in a follow-up once the runtime is on 0.13 |
| D2 | Gate: unset and empty mean every repository, with no deny-all value? | Yes, it is the decided default; say so in the release note |
| D3 | Preflight policy file optional? | Yes |
| D4 | Accept the lost gate boundary described above, ADR-062? | It follows from the owner decision; confirm it in those terms |

## Acceptance criteria

End to end, on an isolated deployment with the default setting, observable through
HTTP responses, the page and preflight.

| ID | Statement |
| --- | --- |
| AC-01 | A repository ingested after every service started is investigated from the page: ingest, ready, select model, investigate. No file edit, no shell command, no container recreation or restart. A page reload is allowed |
| AC-02 | Two repositories run one after the other; each result cites only its own repository and generation |
| AC-03 | A third repository ingested while the services run is eligible with no further step |
| AC-04 | After deletion, a submission is refused before the runtime is contacted; the gate forwards a read for it and Foundry serves no content; the list no longer offers it |
| AC-05 | An unknown canonical UUID is refused at submission; sent directly to the runtime it ends before any model call |
| AC-06 | A building or failed repository is refused at submission and is not offered |
| AC-07 | After re-ingestion the same repository ID is eligible at the new generation; a submission pinned to the old one answers `stale`; findings of an old finished run are withheld as today |
| AC-08 | After restarting the gate, orchestrator and runtime, AC-01 and AC-02 still hold with nothing re-registered, and finished runs stay readable |
| AC-09 | With a list set, an unlisted repository is refused by the page with the FR-031 message, by the product API, by the gate with zero upstream deliveries, and by the runtime |
| AC-10 | The existing route, method, variant, peer, listener, network and log tests pass in both modes; the gateway and runtime routes decide identically in both |
| AC-11 | With the runtime stopped, and separately with no model available, the page names that failure and not repository eligibility |
| AC-12 | Preflight passes in each consistent mode and fails for each mixed state and for a contract-version mismatch |
| AC-13 | Model access, budgets and ceilings behave as before: existing tests pass unchanged |
| AC-14 | Coordinated order: new Foundry with a `0.12.0-draft` runtime and its list works; then a `0.13.0-draft` runtime with no list works; rolling the runtime back with the list restored works (needs D1) |

AC-01 to AC-09, AC-11 and AC-14 need the finished PA-10 runtime. A live model run
needs the owner's separate authorisation.
