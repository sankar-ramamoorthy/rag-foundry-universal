# Feature Specification: every ready repository can be investigated

**Spec**: 030

**Status**: design approved by the owner, 2026-12-24, including D5, D6 and D7.
Implementation was authorised, then deployed by the owner on 2026-12-25
([T070](t070-results.md)). PA-10's contract 0.13.0-draft
(SHA-256 `e6ad35319bfb56fc692fd88662cf2fc3e7b106f1cd73b1452aff1ce0c1392ca5`,
PeriAgent `53886d6`) is pinned. Spec 023 is amended in the
implementation change.

**Tracking issue**: [#551](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/551)

**Roadmap context**: Phase 6 A, Investigate operational readiness (after #439).

**Plan and tasks**: [plan.md](plan.md), [tasks.md](tasks.md). **Decision record**:
[ADR-062](/DOCS/adr/ADR-062-investigate-repository-eligibility.md) (proposed).

## Owner decisions (2026-12-24)

1. Every ready repository is eligible for Investigate with no manual step.
2. Each investigation may read only its admitted repository and generation,
   enforced by Foundry without trusting the runtime. This must work before the
   repository list can be removed.
3. Foundry accepts both contract versions for a transition. An empty list means
   all repositories, only where decision 2 is enforced. A policy file with no
   list, an empty list or `*` passes preflight.

An explicit list stays available to a deployment that wants one.

## Cross-project input

The runtime's side is its specification PA-10, in the runtime repository. It was
read there, read-only, on 2026-12-24, staged and not committed. **It will change,
and Foundry pins nothing from it yet.** As read, its next contract (drafted as
`0.13.0-draft`) makes `Capabilities.permitted_repo_ids` optional (absent means
every repository) and has no per-run pass. The section
"What the runtime must do" is what Foundry asks PA-10 to match.

## Eligibility

- **FR-001** A repository with a current ready generation is eligible unless a
  configured list excludes it. No other registration.
- **FR-002** A nonexistent, deleted, building or failed repository is refused at
  product submission before the runtime is contacted.
- **FR-003** Eligibility, readiness, model availability and runtime connectivity
  are reported as different things.

## The per-run evidence pass

### Form

- **FR-010** At each submission to the runtime, the orchestrator creates a pass
  for the submitted repository and generation, after checking that generation is
  current.
- **FR-011** The pass is `base64url(payload).base64url(mac)`. The payload is
  `{version, repo_id, generation_id, expires_at}`. The MAC is full
  HMAC-SHA256 under a key derived from `INVESTIGATE_RUN_SECRET` with its own
  domain label, so a run ID and a pass are never interchangeable. No new
  setting and no stored state.
- **FR-012** It expires **360 seconds** after creation: the runtime's longest
  run (300 s) plus its worker and start margins (decision D6).

### Where it is enforced

- **FR-020** The orchestrator adds one route family,
  `/v1/investigation-evidence/repos/{repo_id}/...`, for exactly `orient`,
  `source/files`, `source/read` and `locate`: the four the runtime uses. Every
  request there needs a valid pass. The existing routes are unchanged for other
  consumers.
- **FR-021** With no list, the gate forwards each admitted evidence read to that
  family, keeping the repository, operation and query bytes. The runtime's own
  request paths do not change, and it cannot ask for the new family or the old
  one by name. An orchestrator without the family answers 404, so a mismatched
  release fails closed.
- **FR-022** On each request the orchestrator, in order: verifies the MAC and
  expiry; requires the path's repository to equal the pass's; refuses a
  `generation_id` other than the pass's; requires the pass's generation to be the
  repository's current ready generation; reads at that generation; and for
  `orient`, which takes no generation, refuses a response whose `ingestion_id`
  differs.
- **FR-023** Refusals use the `{error_code, message}` shape:

| Condition | Answer |
| --- | --- |
| Pass missing, malformed, forged, expired, for another repository, or the query names another generation | 403 `EVIDENCE_PASS_REFUSED`, one body for all causes |
| The repository now has a different ready generation | 409 `GENERATION_MISMATCH` |
| Deleted, building or failed | 404 `GENERATION_UNAVAILABLE` |

- **FR-024** A route the gate admits for a repository in future, including spec
  029's `declarations`, must require the pass before it can be enabled with no
  list. Nothing is built for it now.

### Confidentiality

- **FR-030** The pass travels only in the `X-Foundry-Evidence-Pass` header. Never
  in a URL, request body, product response, run ID, log, error message or stored
  record. The gate's log format already holds no header.
- **FR-031** Foundry never places it in anything sent to a model. Tests use a
  canary pass and search gate and orchestrator logs, product responses, the
  runtime's run records and the requests a mock model received.

### Lifecycle

| Event | What happens to a pass |
| --- | --- |
| Reuse | Reusable for any number of reads of its repository and generation until expiry |
| Run completes or fails | Not revoked; valid until expiry, for the same scope |
| Cancel | Not revoked. Foundry has no product cancel route yet; cancelling in the runtime does not end the pass |
| Expiry | Every read refused; a run still going ends `foundry_unavailable` |
| Repository deleted | Refused on the next read |
| Generation changes (re-ingestion) | Refused on the next read; the run ends `stale_generation` |
| Re-ingestion in progress or failed | Refused |
| Concurrent runs | Each has its own pass; neither revokes the other |
| Refused submission (for example another run is active) | The runtime has already received a pass; it stays valid until expiry |
| Orchestrator restart | Passes stay valid |
| Runtime restart | Its passes are lost; it already does not resume runs |
| Secret rotation | All passes invalid |

### Signed or stored

| | Signed (proposed) | Stored and revocable |
| --- | --- | --- |
| State | None | A table owned by the ingestion service (only it may access the database), with a migration and a lookup per read; or orchestrator memory, lost on restart |
| Deletion, generation change | Refused, by the per-read check | Same |
| End on cancel | No | Possible, once a product cancel route exists |
| End on completion | No | Only when Foundry learns of it: from browser polling, which may never happen, or from the runtime, which is not trusted |
| Failure modes | Secret mismatch | Also store availability and cleanup |

Revocation would shorten, not remove, the window, and only for runs Foundry
happens to see end. The signed pass with a short life is proposed.

## What is not protected

**Review point**: the first item (D7) is accepted for a single user and must be
reviewed again before multiple users or concurrent runs (#598).

- **Passes are not tied to an investigation.** Foundry cannot tell which run
  inside the runtime is asking. A faulty or compromised runtime that holds passes
  for several runs (concurrent, recently ended, or from refused submissions) can
  use any of them, each only for its own repository and generation. So decision 2
  holds **per pass**. It cannot hold per run against a runtime that is not
  trusted to keep its runs apart. For this to matter the passes must overlap
  within 360 seconds.
- Evidence already read stays with the runtime, in memory and in its run records.
  Foundry cannot stop it being shown to a model in a later run.
- Foundry checks the repository and generation a result claims, not that the
  runtime's recorded excerpts are the true source.
- The runtime can send what it has read to the approved model gateway.
- Anyone who can call the product API can start a run on any ready repository
  (#438). Foundry's existing evidence routes remain unauthenticated to the host
  and Foundry's own network.
- The pass crosses internal Docker networks over plain HTTP, like the service
  token.
- **With a list, during the transition** (decision D5): the pass is not required,
  so the list is the only boundary, as today.

## What the runtime must do (for PA-10)

- **R1 Receive** header `X-Foundry-Evidence-Pass` on `POST /v1/investigations`.
  Opaque printable ASCII, at most 1024 characters. Not part of the body, so not
  part of the idempotency comparison; a repeat does not replace an admitted run's
  pass.
- **R2 Keep** it in memory only, with that run. Hand it to the worker the way the
  gateway pin travels (standard input), not through arguments, environment or
  disk. Never store, log, echo or return it, and never give it to a model.
- **R3 Send** it as the same header on every `orient`, `source/files`,
  `source/read` and `locate` request of that run, and nowhere else.
- **R4 Handle refusals** as in FR-023. `GENERATION_MISMATCH` already ends a run
  stale; the other two codes end it `foundry_unavailable`. A refused initial
  orient ends the run before any model call.
- **R5 Declare** `features.evidence_pass: true` in capabilities, in the next
  contract version.
- **R6** A run may not outlast the pass. Raising the 300 s maximum needs a
  coordinated change.

## Gate, adapter, page, preflight

- **FR-040** `GATE_PERMITTED_REPO_IDS` unset, empty or exactly `*`: admit evidence
  reads for any canonical lowercase repository UUID and forward them to the
  pass-enforcing family. A non-empty list restricts as today (1 to 100 unique
  canonical UUIDs). Anything else prevents start, without echoing the value.
- **FR-041** Unchanged: route and method allowlist, raw-target matching, listener
  and peer rules, network isolation, no published port, header pass-through, log
  fields, limits and timeouts. Gateway and runtime routes behave as before.
- **FR-050** The adapter accepts `0.12.0-draft` (list required) and the next PA-10
  version. Under the new one an absent list means unrestricted and requires
  `features.evidence_pass`; an explicit null or empty list is malformed. Any
  other version is refused. A configured list is still applied before submission.
- **FR-060** With no list, the page treats the ready repository as eligible. With
  a list that excludes it, the page says this deployment restricts Investigate to
  certain repositories and that the operator changes the list.
- **FR-070** Preflight treats a policy file with no `PERIAGENT_REPO_IDS`, an empty
  one or `*` as unrestricted, and the file itself becomes optional. A repeated
  assignment or an invalid value still fails.
- **FR-071** Unrestricted, preflight requires: gate environment, keys and
  forwarding target in that mode; the orchestrator refusing a request without a
  pass; a runtime with no list that declares `evidence_pass`. Restricted, exact
  agreement as today. A mixed state fails. An unaccepted contract version fails.
  `PERIAGENT_MEALIE_REPO_ID` stays unset.

## Decisions taken at approval

| # | Question | Decision |
| --- | --- | --- |
| D5 | With a list, require the pass now or after the transition? | After: compatible during the transition, then required in every mode (T080) |
| D6 | Pass lifetime | 360 s |
| D7 | Decision 2 is guaranteed per pass, not per investigation | Accepted for a single user; review again before multiple users or concurrent runs (#598). The owner expects problems later and a future design with some kind of tokens |

## Acceptance criteria

On an isolated deployment with a mock model, through HTTP, the page and preflight.

| ID | Statement |
| --- | --- |
| AC-01 | With no list, a repository ingested after every service started is investigated from the page with no file edit, shell command, recreation or restart. A page reload is allowed |
| AC-02 | Two repositories, run one after the other, each cite only their own repository and generation; a third ingested meanwhile is eligible at once |
| AC-03 | Through the gate, each of the four reads is refused without a pass, with a forged or expired one, with another repository's or another generation's, and succeeds with the right one |
| AC-04 | After deletion: submission refused before the runtime is contacted, and a held pass is refused |
| AC-05 | After re-ingestion: eligible at the new generation; a held pass answers `GENERATION_MISMATCH`; the run ends stale |
| AC-06 | Unknown, building and failed repositories are refused at submission |
| AC-07 | Two runs' passes each read only their own scope; a finished run's pass stops working at expiry |
| AC-08 | The canary pass appears nowhere listed in FR-031 |
| AC-09 | After restarting gate, orchestrator and runtime, AC-01 still holds and finished runs stay readable |
| AC-10 | With a list, unlisted repositories are refused by page, product API, gate (zero deliveries) and runtime |
| AC-11 | Existing route, method, variant, peer, listener, network and log tests pass in both modes; query bytes arrive unchanged; gateway and runtime routes decide identically |
| AC-12 | Runtime stopped, or no model, names that failure and not eligibility |
| AC-13 | Preflight passes for a file with no list, an empty list, `*`, no file, and a valid list; fails for each mixed state |
| AC-14 | New gate with an orchestrator lacking the new family, no list: every evidence read fails |
| AC-15 | New Foundry with a `0.12.0-draft` runtime and its list works; then the new runtime with no list works; rollback with the list restored works |

AC-01 to AC-10, AC-12 and AC-15 need the finished runtime. A live model run needs
separate authorisation.

## Related limits, not changed here

- Spec 029 says an empty list means zero reads (its FR-011); this supersedes it.
- A repository ingested before ORIENT (#197) is ready but `orient` answers 409;
  re-ingest it. The three in the running deployment on 2026-12-24 answered 200.
- Deleting a repository leaves earlier run records and excerpts readable.
- Content is not yet screened for secrets (#548).
