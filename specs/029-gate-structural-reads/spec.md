# Feature Specification: Investigation gate, structural reads

**Spec**: 029 (026 is held by the unmerged secret-screening spec, PR #562; 027 and 028 are the MCP specs)

**Status**: DRAFT, 2026-12-24. Owner's decisions recorded the same day: D1 (in its stricter staged reading), D2, D4 and D5 accepted, D6 accepted conditionally, **D3 decided** after the PeriAgent-side assessment, and the prerequisites CP-1 to CP-5 accepted (see "Decisions" and "Cross-project activation prerequisites"). **Specification only.** No implementation, deployment, evaluation or change to spec 023's rules is authorised by this document, and no limit is introduced, selected or changed at this stage.

**Created**: 2026-12-24

**Tracking Issue**: #592 (parent #570)

**Roadmap Context**: Phase 6 A (coding-agent integration), item AG1, consumer side: the investigation runtime as a second consumer of the product API.

**Input**: Extend the investigation gate so the separate investigation runtime may read the existing deterministic, model-free product API structural operations, without duplicating repository-intelligence logic and without the runtime using MCP, while preserving every guarantee spec 023 gives and the current Investigate baseline.

## Governing References

- Constitution: `.specify/memory/constitution.md` (Principles II, VI, VII, VIII).
- **Spec 023, investigation runtime and gate** (FR-041, FR-043, FR-046 to FR-049, FR-052, FR-053; AC-11, AC-33, AC-34, AC-38, AC-40, AC-41). It is the rule here. This spec amends its list of allowed evidence reads and nothing else (section "Amendment to spec 023").
- Spec 028 (MCP-2) for the operations, their generation pinning (FR-060 to FR-064) and resource bounds; product API contract `frontend/openapi/product.openapi.json` (0.14.0).
- ADR-059 (the product API is the supported interface for external agents).
- `DOCS/notes/20261120-lab-boundary-and-communication-folder.md`: the runtime belongs to a separate project, is not read here, and its needs reach Foundry only through the owner.
- `DOCS/proposals/2026-12-24-mcp-3-evidence-retrieval-capability-assessment.md`, section 5, for why retrieval that needs an embedding is outside this spec.
- `research.md` (this directory): the D3 analysis and the reconciliation of response limits by direction. Its runtime-side figures are owner-relayed from the PeriAgent-side read-only assessment (the owner's record: LAB commit `63d1e12`), which was not read here.
- Tracking issue: #592. Prerequisite follow-up: #594.

**Known conflicts**: spec 023 says "four evidence reads" in FR-046 and AC-41, and fixes route counts in AC-40. Admitting more reads contradicts those statements as written. This is not resolved silently: the amendment table below states each change, and the owner accepted the mechanics conditionally (D6).

**Note, 2026-12-24**: [spec 030](../030-investigate-all-repositories/spec.md) (#551, draft) proposes that an empty repository list admit every repository, with reads limited by a per-run pass. If accepted, it supersedes this document's "missing or empty means zero reads" (FR-011), and an operation admitted here must require the pass (spec 030 FR-024).

## Problem

Through the gate the runtime can today read exactly four things: a repository's orientation, its file list, an exact source range and a path locator, all on the legacy `/v1/repos/{id}/...` routes. It has no way to ask where a symbol is defined, what an identity calls or is called by, or what a bounded trace reaches. Those answers already exist in the product API (symbols, relationships, trace, and the declaration inventory), are deterministic, call no model and are pinned to one generation. They are denied at the gate for two separate reasons, both visible in the source at `359fa57`:

1. the route map matches only the four legacy patterns;
2. the repository-policy key is extracted only from the raw prefix `/v1/repos/<id>/`, so a `/v1/product/repos/<id>/...` path yields no repository and is refused even if a pattern matched.

Fixing only the first would be wrong in a quiet way if the second were forgotten, and fixing both carelessly would widen the gate. The work is small in code and large in what must be proved: the gate is the security boundary between a model-driven runtime and Foundry's services.

## Scenarios & Testing *(mandatory)*

### User Story 1 - The baseline is untouched until an operator opts in (Priority: P1)

An operator deploys the release that contains this change and changes no setting. The gate must behave exactly as before, so every Investigate measurement taken against the current gate remains valid.

**Why this priority**: the owner is establishing an empirical baseline for Investigate and requires that additional capabilities not become a hidden variable.

**Independent Test**: run the whole existing refusal and allow matrix against the gate with the new setting absent. Every decision and upstream choice equals the pre-change gate's, and every new structural path is refused.

**Acceptance Scenarios**:

1. **Given** the setting is absent, **When** the existing matrix is replayed, **Then** each request is forwarded or refused exactly as before and to the same upstream.
2. **Given** the setting is absent, **When** a listed repository's structural read is requested from the runtime, **Then** the gate answers its ordinary refusal and no upstream receives anything.
3. **Given** the setting is absent, **When** the effective gate configuration is inspected, **Then** it contains none of the new patterns (it fails closed by construction, not by a runtime branch).

---

### User Story 2 - An operator enables structural reads for listed repositories (Priority: P1)

An operator turns the capability on. The runtime can then reach exactly the admitted structural reads for repositories on the existing policy list, and nothing else is newly reachable.

**Why this priority**: it is the point of the work.

**Independent Test**: with the setting on and one repository listed, request each admitted read for the listed repository, an unlisted repository and a malformed identifier, from the runtime peer and from every wrong peer and listener; count upstream deliveries.

**Acceptance Scenarios**:

1. **Given** the setting is on and the repository is listed, **When** the runtime requests an admitted read with its query string, **Then** exactly one request reaches the orchestrator, with the same canonical repository identifier and byte-identical query, and the orchestrator's answer is returned unmodified.
2. **Given** the setting is on and the repository is not listed, **When** the same request is made, **Then** the gate refuses it and zero requests reach any upstream.
3. **Given** the setting is on, **When** any product route outside the enabled operations is requested (Ask, investigations, models, capabilities, the repository list, files, source, orient, locate, readiness, and the blocked operations), **Then** it is refused with zero deliveries.
4. **Given** the operator names an operation that is unknown or blocked, **When** the gate starts, **Then** it does not start, and its message does not echo the value.

---

### User Story 3 - A reviewer can prove the security properties hold (Priority: P1)

A reviewer must be able to show, without trusting prose, that the extension admits no model execution, no unlisted repository, no other route and no bypass, and that a route added to the product API later is not admitted by omission.

**Why this priority**: the gate is the security boundary; "the code looks right" is not evidence.

**Independent Test**: the extended no-model test, the extended allow/refusal matrix with its path variants, the contract-derived refusal check and the log-confidentiality test all pass in CI with no skips.

**Acceptance Scenarios**:

1. **Given** each admitted route, **When** it is called, **Then** the recorded outbound requests contain no generation, embedding, summarization, chat or model-listing request.
2. **Given** the published product contract, **When** the gate's own patterns are run over every path in it, **Then** only the admitted method and path pairs are allowed.
3. **Given** canary values in a repository identifier, path and query, **When** the gate's logs are read, **Then** none appears.

---

### User Story 4 - The runtime can tell a gate refusal from a product answer (Priority: P2)

A client of the gate must be able to handle each outcome correctly: a refusal means "not available to you here", a product error means "the request reached Foundry and Foundry says why".

**Why this priority**: both are 404 for some cases, and a client that confuses them either retries something permanently refused or treats a real "unknown entity" as a policy failure.

**Independent Test**: provoke each outcome and compare status, content type and body shape against the recorded expectations.

**Acceptance Scenarios**:

1. **Given** a gate refusal and a product `not_found`, **When** both are received, **Then** the refusal is the gate's plain body and the product answer is the structured error body, and the two never share a body.
2. **Given** a stale generation, a cold graph and an admission refusal, **When** each is returned by the orchestrator, **Then** the status, error code and retry hint arrive unchanged.

---

### User Story 5 - An operator can verify and roll back (Priority: P2)

An operator can see the effective state before and after a release and return to the baseline with one setting and no data change.

**Why this priority**: operator-owned deployment needs a check that does not depend on trust.

**Independent Test**: run preflight in each state, with a deliberately divergent setting, and after recreation with the setting removed.

**Acceptance Scenarios**:

1. **Given** the setting is on or off, **When** preflight runs, **Then** it reports the effective state and fails if the gate's rendered configuration or effective environment disagrees with the operator's declared choice.
2. **Given** the setting is removed and the gate is recreated, **When** the matrix is replayed, **Then** the decisions equal the baseline's, with no migration.

---

### Edge Cases

- **A product 404 versus a gate 404.** An unknown entity, an unknown repository and a refused route all answer 404. They must differ in body so a client can tell them apart; status alone is not enough.
- **A listed repository that was never ingested.** The gate admits the request; the product answers its own `not_found`. The gate does not know ingestion state.
- **A generation replaced mid-request.** The product answers `stale`; the gate neither retries nor substitutes (spec 023 FR-047).
- **A cold graph.** The first structural read of a repository can return `unavailable` with a retry hint while the graph loads (spec 028). The gate passes it through and never retries.
- **A runtime that disconnects mid-load.** The upstream exchange ends (existing behaviour). The orchestrator's load may continue into its cache; it stays inside spec 028's admission limits.
- **Contention.** Cold loads are limited globally in the orchestrator (spec 028 FR-062). A runtime that requests many repositories at once can delay another consumer's cold load. The gate adds no queue; this limit is accepted and recorded, not hidden.
- **A request target the gate cannot hold.** A request line over the gate's header buffer is refused by the gate before forwarding; this is existing behaviour and unchanged.
- **Entity identifiers with `#` and `/`.** Canonical identities contain both. They arrive percent-encoded in the query; a literal `#` is not part of a request target. The gate must not decode, normalise or re-encode query bytes.
- **Policy list and setting disagree.** Setting on with an empty or missing list means zero reads, as for the legacy reads. Setting off with a non-empty list leaves the legacy reads exactly as today.
- **Path variants of an admitted route**: encoded, double-encoded, dot-segment, duplicate slash, case, trailing slash, other methods. All refused.
- **A future product route.** A new route under the product prefix must be refused until this spec is amended.
- **A runtime that calls an operation the gate does not enable.** The runtime hard-codes its evidence capabilities (CP-4). The call gets the gate's refusal, which the model sees and pays for out of its budget; the gate cannot prevent it, so the enabled set and the runtime's tool set must be aligned by the owner.
- **A client timeout shorter than the server's deadline.** The runtime waits 15 s in total; the graph routes may take up to 18 s (CP-2). A cold-graph read can end for the runtime as a timeout instead of a product `unavailable` answer. Not changed here.
- **A blocked operation named in configuration.** The gate refuses to start (FR-020, FR-023).

## Non-Goals

- Retrieval that needs an embedding, and any route that could run a model (MCP-3 is deferred; spec 023 FR-046 and AC-34 stay the rule).
- Ask, investigations, model catalog, capabilities, the repository list, and delegated investigation.
- Admitting the other deterministic product reads (readiness, orient, files, locate, source). They are not requested; each would be a separate, similarly-tested decision.
- The runtime's own client, planning, evidence accounting and verifier, and any statement about how it uses these reads.
- Evaluating whether structural reads improve Investigate (MCP-4 and the Investigate baseline programme).
- Authentication or per-user authorization (#438), network or Docker redesign, bind-address changes.
- Any change to the orchestrator's product routes, their budgets or their contract.
- Choosing, selecting or changing any limit: a response-byte bound, a timeout or a size. Selecting values is the owner's, through #594 and the cross-project prerequisites.
- Response processing at the gate of any kind (ceilings, truncation, rewriting, filtering, scripting).
- Production deployment.

## Requirements *(mandatory)*

### Functional Requirements

**Admission (exact, GET only)**

- **FR-001**: When an operation is enabled, the runtime-side listener MUST admit it, in addition to what spec 023 admits, as exactly one method and raw-path pair, with an optional query string and the repository segment a canonical lowercase hyphenated UUID. The **eligible set** at this specification's acceptance is `declarations` alone: `GET /v1/product/repos/{repo}/declarations`.
- **FR-002**: Matching MUST be exact and anchored on the raw request target as the client sent it, with the listener, the connection peer network and the method as part of the key (spec 023 FR-046, FR-049). There MUST be no prefix, wildcard or suffix admission.
- **FR-003**: Every other path in the product contract, and every legacy route that is refused today (including legacy trace, impact, evidence, Ask, `/v1/rag` and `/v1/rag/simple`), MUST remain refused. The product repository list MUST remain refused so that the set of repositories cannot be enumerated.
- **FR-004**: The admitted pairs MUST be refused on the Foundry-side listener, from any peer other than the investigation peer, and with any method other than GET.
- **FR-005**: The refusal check MUST be derived from the published product contract file, so that a route added to the product API later is refused until this spec is amended. Admission by omission MUST be impossible.
- **FR-006**: `symbols`, `relationships` and `trace` (`GET /v1/product/repos/{repo}/symbols`, `.../relationships`, `.../trace`) are **blocked** (D3). They MUST be refused in every configuration, MUST have no allow row in any rendered configuration and MUST NOT be enableable by any setting. An operation leaves the blocked state only by an amendment to this spec that records the closure of its prerequisite (FR-051, #594) and of the cross-project prerequisites that apply to it, after which it enters the eligible set with its own tests. The first implementation implements the eligible set only.

**Repository authorization**

- **FR-010**: The repository key for the policy check MUST be extracted from the product path by the same canonical-form rule as for the legacy reads, and the same canonical identifier MUST be the one forwarded.
- **FR-011**: Unless D2 decides otherwise, the existing deployment policy list governs the new reads with the same semantics as spec 023 FR-052: 1 to 100 unique lowercase canonical UUIDs, missing or empty means zero reads, invalid input prevents start. There MUST be no second list by default.
- **FR-012**: A request for an unlisted repository MUST be refused with the gate's ordinary refusal and zero upstream deliveries, indistinguishable from any other refusal.
- **FR-013**: Eligibility MUST be decided at gate start from configuration. There MUST be no request-time eligibility call.
- **FR-014**: A repository identifier in any non-canonical spelling (uppercase, braced, `urn:uuid:`, unhyphenated, other forms covered by AC-38) MUST be refused and never forwarded.

**Enablement and baseline**

- **FR-020**: The capability MUST be controlled by one explicit operator setting that names the eligible operations to enable. Absent or empty MUST mean none, which this spec calls **off**. A name that is unknown or blocked MUST prevent start (FR-023). (The setting's name and format are plan decisions.)
- **FR-021**: For every operation not enabled, the gate's effective configuration MUST NOT contain its pattern; when off it MUST NOT contain any product-path pattern or product-path repository extraction at all, so that no defect in request handling can admit them.
- **FR-022**: When off, for every request in the spec 023 matrix and its variants, the decision and the chosen upstream MUST equal those of the gate before this change. This MUST be shown by a test that replays the existing matrix, not asserted.
- **FR-023**: The setting MUST be read at gate start. An invalid, unknown or blocked value MUST prevent start, with a message that does not echo the value. It MUST change only when the gate is recreated.
- **FR-024**: Enabling the capability MUST change nothing but the admitted set: no port, network, bind address, timeout, body limit, header handling, log field, credential handling or upstream.
- **FR-025**: Preflight MUST report the effective enabled set (possibly empty) and MUST fail when the operator's declared choice disagrees with the gate's rendered configuration or its effective environment, as it does for the repository policy today. It verifies the gate's side only and MUST say so; it MUST NOT claim to verify the runtime's tool set (FR-026).
- **FR-026**: The runtime hard-codes its evidence capabilities and does not discover them (owner-relayed assessment), so there is no runtime-reported capability for preflight to compare. Agreement between the gate's enabled set and the runtime's tool set is a cross-project prerequisite (CP-4), closed by the owner's record, not by preflight.

**No model, no side effects**

- **FR-030**: No admitted route may cause a generation, embedding, summarization, chat or model-listing request, directly or indirectly (spec 023 FR-046, AC-34). The no-model test MUST be extended to every admitted route with the same recorded transport and failing sockets. A route that cannot pass is ineligible and MUST be blocked or removed from the eligible set.
- **FR-031**: Admitted routes MUST be read-only. The gate MUST NOT add a request body, cache, queue or retry.
- **FR-032**: Cold graph loading triggered by an admitted read MUST stay inside the orchestrator's admission limits (spec 028 FR-061, FR-062). This spec adds no limit and changes none.

**Generation consistency**

- **FR-040**: The gate MUST NOT add, remove, default or alter `generation_id` or any other query byte. Query bytes are preserved (spec 023 AC-41).
- **FR-041**: Each admitted route already requires `generation_id`. A request without one is answered by the product as `invalid_request`, not by the gate, and passes through unmodified.
- **FR-042**: A stale or replaced generation is answered by the product (spec 028 FR-060) and passes through unmodified. The gate never retries or substitutes.

**Bounded resources and budgets**

- **FR-050**: Responses MUST continue to be passed as they arrive, never stored (`proxy-common.conf`); the gate does not cap a response.
- **FR-051**: An enforceable **serialized response-byte bound at the product API** is a precondition of admitting an operation. For each operation `research.md` states the computational, cardinality and byte bounds separately, each labelled enforced or observed. An operation whose byte bound is only observed is blocked (FR-006), and its missing bound is the prerequisite follow-up #594, which the owner schedules. For an eligible operation the bound MUST be demonstrated by a test that uses maximum-length fields and shows that an over-bound result is refused as `resource_limit` rather than returned, and the ceiling for the **product** response (the enforced body bound plus the product envelope) MUST be stated as a number. This spec selects no value and introduces no limit.
- **FR-052**: The gate MUST NOT enforce a response ceiling and MUST contain no response-processing logic of any kind (no size check, truncation, rewriting, filtering, buffering to disk or scripting); responses continue to be passed as they arrive (D3; spec 023 FR-047). This spec introduces, selects and changes no limit anywhere (gate, orchestrator, ingestion or runtime).
- **FR-053**: Per D5, gate timeouts are unchanged. The orchestrator's own 18 s route budget (spec 028 FR-064) is the operative bound for the graph-backed reads; the gate's idle read timeout is a backstop and its size MUST be recorded against that budget. The mismatch with the runtime's 15 s total timeout is a cross-project prerequisite (CP-2), recorded and not changed here.
- **FR-054**: No retry, ever (spec 023 FR-047): an upstream failure or timeout produces exactly one upstream request.

**Failure semantics**

- **FR-060**: Every refusal decided by the gate's routing MUST be the same plain not-found answer regardless of cause (unknown path, unlisted repository, wrong listener, wrong peer, wrong method, capability off). It MUST NOT reveal which condition failed or whether a repository exists. A request line larger than the gate's header buffer is refused by nginx itself with its own 414, which is existing behaviour (spec 023 FR-047), is not a routing decision and is not changed; a client MUST treat any status the product contract does not define as a gate-level refusal.
- **FR-061**: A gate refusal MUST be distinguishable from a product answer by body shape and content type, not by status alone. A test MUST pin both shapes.
- **FR-062**: The orchestrator's statuses, error codes and retry hints (`invalid_request`, `not_found`, `stale`, `unavailable`, `resource_limit` and the others in the contract) MUST pass through unchanged.
- **FR-063**: A client disconnect MUST end the upstream exchange, as spec 023 FR-047 requires today.

**Confidentiality and logging**

- **FR-070**: Gate logs MUST carry only the existing fields (time, listener, route label, method, status, upstream status, timing). New routes get distinct route labels. No path, query, repository identifier, header or credential appears (spec 023 FR-047, AC-35).

**Regression, CI and amendment**

- **FR-080**: The existing test structure MUST be extended, not replaced: the route matrix, the no-Docker pattern test, the Docker behavioural tests, the preflight tests and the no-model test.
- **FR-081**: Both configurations MUST be tested: with the setting off, the original matrix plus every new path refused; with an eligible operation enabled, its pair allowed and every other new path, including the blocked operations, refused.
- **FR-082**: AC-33, AC-34, AC-40 and AC-41 of spec 023 MUST be restated for the enabled set, with their arithmetic checked (section "Amendment to spec 023").
- **FR-083**: The release guide and `DOCS/status.md` MUST record the setting, the off default and the rollback; the README MUST NOT claim the capability until it is merged, enabled and verified.

**Deployment**

- **FR-090**: Deployment is operator-owned. This spec authorises none. Rollback is removing the setting and recreating the gate; no data migration exists.

### Key Entities

- **Eligible set**: the structural operations the gate may enable; `declarations` alone at acceptance. **Blocked operation**: an operation outside it (`symbols`, `relationships`, `trace`), refused in every configuration. **Enabled** or **admitted operation**: an eligible operation the operator named: a GET method and exact path pair on the product prefix, with the repository segment.
- **Repository policy list**: the deployment's list of repositories the gate may serve evidence for (spec 023 FR-052).
- **Structural-reads setting**: the one operator setting that names the eligible operations to enable; it switches their pairs in or out of the rendered gate configuration.
- **Gate refusal**: the gate's plain not-found answer. **Product answer**: any answer from the orchestrator, including its structured errors.
- **Baseline**: the gate behaviour, and the Investigate measurements taken against it, before this change.

## Decisions

Owner's preliminary decisions of 2026-12-24. Each decision had a default; the table records what was decided.

| # | Decision | Status | Notes |
|---|---|---|---|
| D1 | Route set: are `declarations` in? | **Accepted** (in) | Declarations are what verified symbol ranges rest on and are bounded and model-free. **Accepted in its stricter staged reading** (owner, 2026-12-24): `symbols`, `relationships` and `trace` are technically ineligible (FR-006) until their applicable #594 requirements are satisfied; `declarations` may be eligible, but **no structural capability is authorized for activation** until the applicable cross-project prerequisites are closed. |
| D2 | One policy list for both read families, or two? | **Accepted** (one) | Two lists double the places a mistake can authorize a repository, and spec 023 FR-052 already speaks of "gate evidence access". |
| D3 | Should the gate enforce a response ceiling? | **Decided** (2026-12-24, after the PeriAgent-side assessment) | (1) **No** new response ceiling and no custom response-processing logic at the gate. (2) Enforceable serialized response-byte bounds at the product API are **required before the corresponding operations are enabled** through the gate. (3) The missing product-side bounds are recorded as a prerequisite follow-up issue for the owner to schedule: **#594**. (4) No new limit is introduced or selected at this stage. (5) Default-off activation is retained (D4). (6) Timeout and error-envelope compatibility are cross-project activation prerequisites (CP-2, CP-3). The analysis is [research.md](research.md): computation and cardinality are enforced on all four routes; a byte bound is enforced only for `declarations` (256 KiB). The owner accepted the stricter reading of (2): "before enabling" is structural, so a blocked operation cannot be enabled by any setting until this spec is amended (FR-006). The revised decision and CP-1 to CP-5 are accepted. |
| D4 | Default off? | **Accepted** (off) | It is what preserves the Investigate baseline until the owner chooses. |
| D5 | Review the idle read timeout for GET reads? | **Accepted** (record, do not change) | The listener's timeout is sized for model calls and is shared by every route on it; changing it is outside spec 023 FR-047's "as without the gate". The orchestrator's 18 s route budget bounds these reads. |
| D6 | Amendment mechanics | **Accepted conditionally**: spec 023 must remain an unambiguous and authoritative security contract | See the condition below. |

**D6 condition, and how this spec meets it.** A pointer alone would let a reader of spec 023 conclude that four evidence reads are the whole set in a deployment that has enabled more. So the amendment is made **in spec 023 itself**, in the implementation change and not before: at each affected requirement (FR-046, AC-33, AC-34, AC-40, AC-41) a dated note states the text that applies when the capability is enabled and the precedence rule (capability off: the original text holds unchanged; capability on: the noted text holds), with the original wording preserved beside it. This spec states the amendment now so the owner can accept it; spec 023 is not edited by the specification change, because an amendment to a security contract should not take effect before the capability exists. Before enabling anywhere, the owner re-reads spec 023 for ambiguity (AC-24).

## Cross-project activation prerequisites

No operation is enabled in any deployment until every prerequisite below that applies to it is closed by **evidence from executed tests and controlled integration verification**, attached to the enabling decision (AC-24). A statement, this spec and the PeriAgent-side assessment are not closure: the owner has ruled that the assessment (LAB commit `63d1e12`, not read here) is sufficient for architectural planning and is not sufficient verification evidence to close spec 023 FR-053 or any prerequisite here. This spec changes none of the things listed; it records them. Runtime-side facts are owner-relayed from that assessment.

| # | Prerequisite | Side | Fact it rests on | Closes when |
|---|---|---|---|---|
| CP-1 | An enforceable serialized response-byte bound at the product API for the operation, chosen with the runtime's budget in view | Foundry (#594, scheduled by the owner); the owner selects the value | Only `declarations` has one (256 KiB), which would itself be about twice the runtime's whole 128,000-byte prompt budget if a whole response were placed in a prompt; the other three have none | Executed tests show the bound enforced with maximum-length fields and state the product-response ceiling, and the owner has judged it against the runtime's budget |
| CP-2 | Timeout compatibility | both | The runtime's total timeout is 15 s; the graph routes' deadline is 18 s (cold-graph wait 11 s); the total for `declarations` is not established | A controlled integration run through the gate, with a cold graph, shows the runtime reaching a handled outcome for each enabled operation, and the owner has resolved or accepted the mismatch |
| CP-3 | Error-envelope compatibility | both: the product envelope is the contract, the handling is runtime-side | The product error envelope is incompatible with the runtime's current error handling; gate refusals (plain 404, nginx's 414) are other shapes again | Executed tests show the runtime handling each product error code (`invalid_request`, `not_found`, `stale`, `unavailable`, `resource_limit`) and both refusal shapes through the gate |
| CP-4 | Capability agreement | owner | The runtime hard-codes its evidence capabilities; there is no discovery; preflight verifies the gate's side only | Controlled integration verification shows the runtime's tool set matching the gate's enabled set for the deployment |
| CP-5 | Evidence accounting for repeated inclusion | runtime side, via the owner | As the runtime handles results today, earlier tool results are included again in later prompts under a cumulative budget (128,000 bytes by default); see the design consideration below | Executed tests show how the runtime counts that repetition, and the chosen bound is shown compatible with it |

Spec 023 FR-053's evidence for the runtime's own response limits stays open on the same terms: it is closed only by executed tests, not by a statement or an assessment.

**Design consideration for future PeriAgent work (not a requirement of Foundry or of this spec).** Four resource boundaries are separate and should not be conflated: **transport response size** (bytes received from Foundry), **retained evidence ledger size** (what the runtime keeps as evidence), **model-visible evidence size** (what is shown to the model) and **cumulative prompt consumption** (what the budget counts). The whole serialized product response need not be included repeatedly in model prompts, and nothing in Foundry's contract requires it. The sizes in this spec and in research.md are transport sizes; they bear on the last boundary only where the runtime includes whole results, which is how it is relayed to behave today. Foundry takes no implementation requirement from this consideration.

## Amendment to spec 023

Applies only if the owner accepts this spec and only for deployments that turn the capability on. With the capability off, spec 023 holds unchanged.

| Spec 023 text | Effect of this spec |
|---|---|
| FR-046, "All four evidence reads require exact policy membership before forwarding" | Becomes: every admitted evidence read, the four legacy and the enabled structural reads, requires exact policy membership. |
| FR-046, "No allowed evidence route may cause a model to run, directly or indirectly" | **Unchanged and applied to the new routes** (FR-030). |
| FR-052, repository policy | Unchanged; the same list governs the new reads (D2). |
| AC-33, variant refusals | Restated to include each new route's variants. |
| AC-34, no generation, embedding or summarization request | Extended to every admitted route. |
| AC-40, "12 routes x 2 sources x 2 listeners yield 12 forwards and 36 refusals" | The four structural operations become routes in the matrix: 16 routes x 2 sources x 2 listeners = 64 combinations, of which the forwards are 12 plus the number of enabled operations. First stage, `declarations` enabled: 13 forwards and 51 refusals. Nothing enabled: 12 and 52. If all four were ever enabled: 16 and 48. Blocked operations are refusals in every configuration. (Arithmetic to be verified against the extended matrix.) |
| AC-41, "All four reads forward only listed canonical IDs and preserve query bytes" | Becomes all admitted evidence reads. |

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With the setting absent, 100% of requests in the existing matrix and its variants receive the same decision and upstream as before this change, and 0 of the new paths are forwarded.
- **SC-002**: With the setting on and a repository listed, each admitted read reaches the orchestrator exactly once per request with the canonical identifier and query bytes unchanged; for an unlisted repository the number of upstream deliveries is 0.
- **SC-003**: Across every admitted route, the recorded outbound requests contain 0 generation, embedding, summarization, chat or model-listing requests.
- **SC-004**: Of every path in the published product contract, exactly the admitted pairs are allowed by the gate's patterns, in both configurations.
- **SC-005**: For each operation the computational, cardinality and byte bounds are recorded separately and labelled enforced or observed (research.md). An operation is enabled only if its byte bound is enforced at the product API (FR-051), so for every enabled operation the ceiling on a product response is a stated number. This spec selects no value.
- **SC-006**: Canary values placed in repository identifier, path, query and headers appear 0 times in the gate's logs.
- **SC-007**: Preflight reports the capability's effective state, and fails in 100% of the deliberately divergent cases tested.
- **SC-008**: Returning to the baseline requires one setting change and a gate recreation, with 0 data changes.

### Acceptance Matrix

| ID | Statement | Observable through | FR |
|---|---|---|---|
| AC-01 | Setting absent: the existing matrix replays with identical decisions and upstreams | HTTP status, upstream delivery counts | FR-020 to FR-022 |
| AC-02 | Setting absent: the rendered configuration contains none of the new patterns | file inspection | FR-021 |
| AC-03 | Setting on: each admitted pair, listed repository, reaches the orchestrator once with identical query bytes | upstream record | FR-001, FR-010, FR-040 |
| AC-04 | Setting on: unlisted, non-canonical, uppercase and unhyphenated repository identifiers get 404 with 0 deliveries | HTTP status, delivery counts | FR-012, FR-014 |
| AC-05 | Product routes outside the admitted list, and the repository list, get 404 with 0 deliveries | HTTP status, delivery counts | FR-003 |
| AC-06 | Legacy trace, impact, evidence, Ask and `/v1/rag` stay refused | HTTP status | FR-003 |
| AC-07 | Variants (encoded, double-encoded, dot-segment, duplicate slash, case, trailing slash, other methods) of each admitted path are refused | HTTP status | FR-002, FR-004 |
| AC-08 | The admitted pairs are refused on the Foundry-side listener and from non-investigation peers | HTTP status | FR-004 |
| AC-09 | The gate's patterns run over every path in the product contract allow only the admitted pairs | no-Docker test | FR-005 |
| AC-10 | The no-model test passes for every admitted route | recorded outbound requests | FR-030 |
| AC-11 | A gate refusal and a product `not_found` differ in body and content type | HTTP response | FR-060, FR-061 |
| AC-12 | `stale`, `unavailable`, `invalid_request` (including a request with no `generation_id`) and `resource_limit` arrive unchanged; an upstream failure yields one upstream request | HTTP response, upstream record | FR-041, FR-042, FR-054, FR-062 |
| AC-13 | Logs from requests carrying canaries contain none | log inspection | FR-070 |
| AC-14 | Preflight reports the state and fails on divergence between the operator's choice, the effective environment and the rendered configuration | preflight output | FR-025 |
| AC-15 | For each enabled operation an over-bound result is refused as `resource_limit`, a test with maximum-length fields demonstrates it, and the product-response ceiling (enforced body bound plus envelope) is stated | test output | FR-051 |
| AC-16 | Removing the setting and recreating the gate restores AC-01 | HTTP status | FR-090 |
| AC-17 | Policy list semantics for the new reads equal the legacy reads': empty or missing means zero reads, 100 entries accepted, 101 and every malformed case in the existing set prevent start, and no request-time eligibility call is made | HTTP status, start result, outbound record | FR-011, FR-013 |
| AC-18 | An invalid value of the setting prevents start, and the message does not contain the value | start result, output | FR-023 |
| AC-19 | The rendered configuration with the setting on differs from the one with it off only by the new rows (no port, network, bind, timeout, body limit, header, log field, credential or upstream change) | file comparison | FR-024, FR-031, FR-050, FR-053 |
| AC-20 | Spec 028's admission and deadline tests pass unchanged, and an admitted read adds no queue, cache or retry at the gate | existing test results, upstream record | FR-032, FR-054 |
| AC-21 | The rendered configuration in both states has no response-size, response-processing or scripting directive added by this change, and the same timeouts; the relation between the gate's idle read timeout and the 18 s route budget is recorded in the plan | file inspection, plan | FR-052, FR-053 |
| AC-22 | A client disconnect during an admitted read ends the upstream exchange | upstream record | FR-063 |
| AC-23 | The extended tests run in the existing gate CI job with zero skips; the release guide and `DOCS/status.md` record the setting, the default and the rollback; the README makes no claim for the capability | CI result, review | FR-080 to FR-083 |
| AC-24 | Before any operation is enabled anywhere, evidence from executed tests and controlled integration verification for each cross-project prerequisite that applies (CP-1 to CP-5), the same kind of evidence for spec 023 FR-053's runtime limits, and the owner's re-read of the amended spec 023 for ambiguity (D6) are attached to the enabling decision; a statement or an assessment is not closure | test and integration evidence, owner record | FR-026, FR-051, FR-053 |
| AC-25 | A blocked operation (`symbols`, `relationships`, `trace`) is refused in every configuration of the matrix, has no allow row in any rendered configuration, and naming it in the setting prevents start without echoing the value | HTTP status, file inspection, start result | FR-006, FR-020, FR-023 |
| AC-26 | Preflight reports the enabled set and states that it verifies the gate's side only | preflight output | FR-025, FR-026 |

## Evaluation Evidence

**Evaluation Required**: No. This changes access control, not retrieval, ranking, chunking, embedding or prompt or context assembly (Principles III and VIII's evaluation clause do not apply); Principle VIII's observable-behaviour tests do, and are the acceptance matrix above. Whether structural reads improve Investigate is a separate, deferred question (the Investigate baseline programme and MCP-4) and nothing here claims it.

## Assumptions

- Product API 0.14.0 is the contract. The four routes require `generation_id` and answer with the contract's error envelope; they import no model, embedding or generation code (read in source; FR-030 makes it a test, not an assumption).
- The orchestrator needs no change. If FR-030 or FR-051 fails for a route, that route is blocked rather than the orchestrator changed under this spec; the product-side change that would unblock a route's byte bound is #594.
- The existing repository policy mechanism (`PERIAGENT_REPO_IDS` mapped to `GATE_PERMITTED_REPO_IDS`) is the single list (D2).
- Route labels beginning `evidence.` inherit the repository-policy and orchestrator-upstream rules in the current map; because FR-021 requires the new rows to be absent when off, that inheritance cannot admit them early. Whether to reuse the label namespace is a plan decision.
- Response sizes measured so far (relationships up to about 44 KiB, trace up to about 58 KiB, both synthetic route responses) are samples, not bounds. research.md establishes that no enforced byte bound exists for `symbols`, `relationships` and `trace`, because stored identity, path, label and base strings have no length cap on output or at ingestion, so they are blocked (FR-006); `declarations` has one (256 KiB on the body; the product envelope is not yet measured). The inference that stored strings are bounded by the 1 MiB artifact limit is not verified for every extractor. T052's 47,107 B figure is the size of an MCP message, not of a product response.
- The runtime's limits and behaviour are owner-relayed from the PeriAgent-side read-only assessment (LAB commit `63d1e12`, not read here): a 2,000,000-byte response limit and a 15 s total timeout when reading Foundry evidence; a 128,000-byte cumulative prompt and reply budget by default, with earlier tool results included again in later prompts; product error envelopes incompatible with its current error handling; evidence capabilities hard-coded, not discovered; structural evidence serving initially as navigation leads, verified through source-line citations. The 512 KiB (524,288-byte) limit of spec 023 FR-053 is the other direction (Foundry reading runtime responses) and is not a limit on structural reads. The owner has ruled that the assessment is sufficient for architectural planning and is **not** verification evidence: it closes neither FR-053 nor any activation prerequisite, which require executed tests and controlled integration verification.
- A baseline run of Investigate should record the gate setting alongside the runtime version; recording it is the owner's process, supported by FR-025's preflight output.
- Deployment follows `DOCS/deployment/production-docker-compose.md`; the Linux host is a development machine, and nothing here is deployed by an agent.
