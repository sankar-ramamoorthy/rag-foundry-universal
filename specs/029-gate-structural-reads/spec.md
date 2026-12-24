# Feature Specification: Investigation gate, structural reads

**Spec**: 029 (026 is held by the unmerged secret-screening spec, PR #562; 027 and 028 are the MCP specs)

**Status**: DRAFT, 2026-12-24. Owner's preliminary decisions recorded the same day: D1, D2, D4 and D5 accepted, D6 accepted conditionally, **D3 pending** (see "Decisions"). **Specification only.** No implementation, deployment, evaluation or change to spec 023's rules is authorised by this document, and no limit is introduced or changed at this stage.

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
- Tracking issue: #592.

**Known conflicts**: spec 023 says "four evidence reads" in FR-046 and AC-41, and fixes route counts in AC-40. Admitting more reads contradicts those statements as written. This is not resolved silently: the amendment table below states each change, and the owner accepted the mechanics conditionally (D6).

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
3. **Given** the setting is on, **When** any product route outside the admitted list is requested (Ask, investigations, models, capabilities, the repository list, files, source, orient, locate, readiness), **Then** it is refused with zero deliveries.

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

## Non-Goals

- Retrieval that needs an embedding, and any route that could run a model (MCP-3 is deferred; spec 023 FR-046 and AC-34 stay the rule).
- Ask, investigations, model catalog, capabilities, the repository list, and delegated investigation.
- Admitting the other deterministic product reads (readiness, orient, files, locate, source). They are not requested; each would be a separate, similarly-tested decision.
- The runtime's own client, planning, evidence accounting and verifier, and any statement about how it uses these reads.
- Evaluating whether structural reads improve Investigate (MCP-4 and the Investigate baseline programme).
- Authentication or per-user authorization (#438), network or Docker redesign, bind-address changes.
- Any change to the orchestrator's product routes, their budgets or their contract.
- Production deployment.

## Requirements *(mandatory)*

### Functional Requirements

**Admission (exact, GET only)**

- **FR-001**: When the capability is enabled, the runtime-side listener MUST admit, in addition to what spec 023 admits, exactly these method and raw-path pairs, each with an optional query string and the repository segment a canonical lowercase hyphenated UUID: `GET /v1/product/repos/{repo}/symbols`, `GET /v1/product/repos/{repo}/relationships`, `GET /v1/product/repos/{repo}/trace`, and, subject to D1, `GET /v1/product/repos/{repo}/declarations`.
- **FR-002**: Matching MUST be exact and anchored on the raw request target as the client sent it, with the listener, the connection peer network and the method as part of the key (spec 023 FR-046, FR-049). There MUST be no prefix, wildcard or suffix admission.
- **FR-003**: Every other path in the product contract, and every legacy route that is refused today (including legacy trace, impact, evidence, Ask, `/v1/rag` and `/v1/rag/simple`), MUST remain refused. The product repository list MUST remain refused so that the set of repositories cannot be enumerated.
- **FR-004**: The admitted pairs MUST be refused on the Foundry-side listener, from any peer other than the investigation peer, and with any method other than GET.
- **FR-005**: The refusal check MUST be derived from the published product contract file, so that a route added to the product API later is refused until this spec is amended. Admission by omission MUST be impossible.

**Repository authorization**

- **FR-010**: The repository key for the policy check MUST be extracted from the product path by the same canonical-form rule as for the legacy reads, and the same canonical identifier MUST be the one forwarded.
- **FR-011**: Unless D2 decides otherwise, the existing deployment policy list governs the new reads with the same semantics as spec 023 FR-052: 1 to 100 unique lowercase canonical UUIDs, missing or empty means zero reads, invalid input prevents start. There MUST be no second list by default.
- **FR-012**: A request for an unlisted repository MUST be refused with the gate's ordinary refusal and zero upstream deliveries, indistinguishable from any other refusal.
- **FR-013**: Eligibility MUST be decided at gate start from configuration. There MUST be no request-time eligibility call.
- **FR-014**: A repository identifier in any non-canonical spelling (uppercase, braced, `urn:uuid:`, unhyphenated, other forms covered by AC-38) MUST be refused and never forwarded.

**Enablement and baseline**

- **FR-020**: The capability MUST be controlled by one explicit operator setting. Absent, empty or any value other than the documented "on" value MUST mean off. (The name and value are plan decisions.)
- **FR-021**: When off, the gate's effective configuration MUST NOT contain the new patterns or their repository extraction, so that no defect in request handling can admit them.
- **FR-022**: When off, for every request in the spec 023 matrix and its variants, the decision and the chosen upstream MUST equal those of the gate before this change. This MUST be shown by a test that replays the existing matrix, not asserted.
- **FR-023**: The setting MUST be read at gate start. An invalid value MUST prevent start, with a message that does not echo the value. It MUST change only when the gate is recreated.
- **FR-024**: Enabling the capability MUST change nothing but the admitted set: no port, network, bind address, timeout, body limit, header handling, log field, credential handling or upstream.
- **FR-025**: Preflight MUST report the effective state (on or off) and MUST fail when the operator's declared choice disagrees with the gate's rendered configuration or its effective environment, as it does for the repository policy today.
- **FR-026**: Whether the runtime reports its own structural-read capability, and whether preflight should compare against it, is a consumer-side fact. The owner MUST relay it before enablement; this spec does not assume it.

**No model, no side effects**

- **FR-030**: No admitted route may cause a generation, embedding, summarization, chat or model-listing request, directly or indirectly (spec 023 FR-046, AC-34). The no-model test MUST be extended to every admitted route with the same recorded transport and failing sockets. A route that cannot pass is ineligible and MUST be removed from the set.
- **FR-031**: Admitted routes MUST be read-only. The gate MUST NOT add a request body, cache, queue or retry.
- **FR-032**: Cold graph loading triggered by an admitted read MUST stay inside the orchestrator's admission limits (spec 028 FR-061, FR-062). This spec adds no limit and changes none.

**Generation consistency**

- **FR-040**: The gate MUST NOT add, remove, default or alter `generation_id` or any other query byte. Query bytes are preserved (spec 023 AC-41).
- **FR-041**: Each admitted route already requires `generation_id`. A request without one is answered by the product as `invalid_request`, not by the gate, and passes through unmodified.
- **FR-042**: A stale or replaced generation is answered by the product (spec 028 FR-060) and passes through unmodified. The gate never retries or substitutes.

**Bounded resources and budgets**

- **FR-050**: Responses MUST continue to be passed as they arrive, never stored (`proxy-common.conf`); the gate does not cap a response.
- **FR-051**: For each admitted route this spec's `research.md` MUST state, separately, the **computational** bounds (work done, scans, deadlines, admission), the **result cardinality** bounds (rows, nodes, edges, sites, gaps) and the **serialized response byte** bound, and for each say whether it is **enforced by the route** or only observed. A byte bound MUST be derived from enforced caps, not from observed sizes, and demonstrated by a test using maximum-length fields. A route that has no enforced byte bound is not made safe by adding one here: it is reported to the owner as ineligible or as a D3 finding. The recorded values MUST be given to the owner so the runtime's own response limit (spec 023 FR-053 requires evidence of it) can be checked against the largest one before enablement.
- **FR-052**: D3 is pending. Until it is decided the gate enforces no response ceiling, and this spec introduces and changes no limit anywhere (gate, orchestrator or ingestion). The reasons recorded so far (spec 023 FR-047 keeps gate behaviour unchanged; the gate cannot bound a response size without scripting that adds a new failure mode; the bound belongs to the route contract) are inputs to the decision, not its conclusion. `research.md` records that only `declarations` has an enforced byte bound.
- **FR-053**: Per D5, gate timeouts are unchanged by default. The orchestrator's own 18 s route budget (spec 028 FR-064) is the operative bound for these reads; the gate's idle read timeout is a backstop and its size MUST be recorded against that budget.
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
- **FR-081**: Both configurations MUST be tested: with the setting off, the original matrix plus every new path refused; with it on, the new pairs allowed and the new refusals in place.
- **FR-082**: AC-33, AC-34, AC-40 and AC-41 of spec 023 MUST be restated for the enabled set, with their arithmetic checked (section "Amendment to spec 023").
- **FR-083**: The release guide and `DOCS/status.md` MUST record the setting, the off default and the rollback; the README MUST NOT claim the capability until it is merged, enabled and verified.

**Deployment**

- **FR-090**: Deployment is operator-owned. This spec authorises none. Rollback is removing the setting and recreating the gate; no data migration exists.

### Key Entities

- **Admitted structural read**: a GET method and exact path pair on the product prefix, with the repository segment, admitted only when the capability is on.
- **Repository policy list**: the deployment's list of repositories the gate may serve evidence for (spec 023 FR-052).
- **Structural-reads setting**: the one operator setting that switches the new pairs in or out of the rendered gate configuration.
- **Gate refusal**: the gate's plain not-found answer. **Product answer**: any answer from the orchestrator, including its structured errors.
- **Baseline**: the gate behaviour, and the Investigate measurements taken against it, before this change.

## Decisions

Owner's preliminary decisions of 2026-12-24. Each decision had a default; the table records what was decided.

| # | Decision | Status | Notes |
|---|---|---|---|
| D1 | Route set: are `declarations` in? | **Accepted** (in) | Declarations are what verified symbol ranges rest on and are bounded and model-free. The route set is the four pairs of FR-001. |
| D2 | One policy list for both read families, or two? | **Accepted** (one) | Two lists double the places a mistake can authorize a repository, and spec 023 FR-052 already speaks of "gate evidence access". |
| D3 | Should the gate enforce a response ceiling? | **Pending further review** | The owner asks that three kinds of bound be kept apart (computational, result cardinality, serialized response bytes) and that the spec establish whether the existing product operations **enforce** each, not whether observed responses happened to be small. **No limit is to be introduced or changed at this stage.** The analysis is [research.md](research.md). **Finding**: computation and cardinality are enforced on all four routes; a serialized-byte bound is enforced only for `declarations` (256 KiB, then `resource_limit`); for `symbols`, `relationships` and `trace` no enforced, useful byte bound exists, and the observed 44 to 58 KiB worst cases are observations. Options O1 to O4 are in research.md with a recommendation (O1: no gate ceiling, consumer-side limit evidence as a condition of enabling; O2, a product-side check, as a separate follow-up). The default (no gate ceiling) stands only until D3 is decided. |
| D4 | Default off? | **Accepted** (off) | It is what preserves the Investigate baseline until the owner chooses. |
| D5 | Review the idle read timeout for GET reads? | **Accepted** (record, do not change) | The listener's timeout is sized for model calls and is shared by every route on it; changing it is outside spec 023 FR-047's "as without the gate". The orchestrator's 18 s route budget bounds these reads. |
| D6 | Amendment mechanics | **Accepted conditionally**: spec 023 must remain an unambiguous and authoritative security contract | See the condition below. |

**D6 condition, and how this spec meets it.** A pointer alone would let a reader of spec 023 conclude that four evidence reads are the whole set in a deployment that has enabled more. So the amendment is made **in spec 023 itself**, in the implementation change and not before: at each affected requirement (FR-046, AC-33, AC-34, AC-40, AC-41) a dated note states the text that applies when the capability is enabled and the precedence rule (capability off: the original text holds unchanged; capability on: the noted text holds), with the original wording preserved beside it. This spec states the amendment now so the owner can accept it; spec 023 is not edited by the specification change, because an amendment to a security contract should not take effect before the capability exists. Before enabling anywhere, the owner re-reads spec 023 for ambiguity (AC-24).

## Amendment to spec 023

Applies only if the owner accepts this spec and only for deployments that turn the capability on. With the capability off, spec 023 holds unchanged.

| Spec 023 text | Effect of this spec |
|---|---|
| FR-046, "All four evidence reads require exact policy membership before forwarding" | Becomes: every admitted evidence read, the four legacy and the admitted structural reads, requires exact policy membership. |
| FR-046, "No allowed evidence route may cause a model to run, directly or indirectly" | **Unchanged and applied to the new routes** (FR-030). |
| FR-052, repository policy | Unchanged; the same list governs the new reads (D2). |
| AC-33, variant refusals | Restated to include each new route's variants. |
| AC-34, no generation, embedding or summarization request | Extended to every admitted route. |
| AC-40, "12 routes x 2 sources x 2 listeners yield 12 forwards and 36 refusals" | With the capability on and four new routes: 16 routes x 2 sources x 2 listeners = 64 combinations, 16 forwards and 48 refusals. With it off: the original 12 forwards, and the four new routes add 16 refusals, so 52 refusals of 64. (Arithmetic to be verified against the extended matrix.) |
| AC-41, "All four reads forward only listed canonical IDs and preserve query bytes" | Becomes all admitted evidence reads. |

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With the setting absent, 100% of requests in the existing matrix and its variants receive the same decision and upstream as before this change, and 0 of the new paths are forwarded.
- **SC-002**: With the setting on and a repository listed, each admitted read reaches the orchestrator exactly once per request with the canonical identifier and query bytes unchanged; for an unlisted repository the number of upstream deliveries is 0.
- **SC-003**: Across every admitted route, the recorded outbound requests contain 0 generation, embedding, summarization, chat or model-listing requests.
- **SC-004**: Of every path in the published product contract, exactly the admitted pairs are allowed by the gate's patterns, in both configurations.
- **SC-005**: For each admitted route the three kinds of bound are recorded separately and labelled enforced or observed (research.md), and the owner has the runtime's own response limit before enablement (spec 023 FR-053 evidence). For `declarations` the byte bound is enforced; for the other three it is observed, and that is stated, not hidden.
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
| AC-15 | Worst-case response sizes are derived and demonstrated with maximum-length fields | test output | FR-051 |
| AC-16 | Removing the setting and recreating the gate restores AC-01 | HTTP status | FR-090 |
| AC-17 | Policy list semantics for the new reads equal the legacy reads': empty or missing means zero reads, 100 entries accepted, 101 and every malformed case in the existing set prevent start, and no request-time eligibility call is made | HTTP status, start result, outbound record | FR-011, FR-013 |
| AC-18 | An invalid value of the setting prevents start, and the message does not contain the value | start result, output | FR-023 |
| AC-19 | The rendered configuration with the setting on differs from the one with it off only by the new rows (no port, network, bind, timeout, body limit, header, log field, credential or upstream change) | file comparison | FR-024, FR-031, FR-050, FR-053 |
| AC-20 | Spec 028's admission and deadline tests pass unchanged, and an admitted read adds no queue, cache or retry at the gate | existing test results, upstream record | FR-032, FR-054 |
| AC-21 | The rendered configuration in both states has no response-size directive and the same timeouts; the relation between the gate's idle read timeout and the 18 s route budget is recorded in the plan | file inspection, plan | FR-052, FR-053 |
| AC-22 | A client disconnect during an admitted read ends the upstream exchange | upstream record | FR-063 |
| AC-23 | The extended tests run in the existing gate CI job with zero skips; the release guide and `DOCS/status.md` record the setting, the default and the rollback; the README makes no claim for the capability | CI result, review | FR-080 to FR-083 |
| AC-24 | Before the capability is enabled anywhere, the owner's record of the consumer-side facts (FR-026, SC-005) and the owner's re-read of the amended spec 023 for ambiguity (D6) are attached to the enabling decision | owner record | FR-026 |

## Evaluation Evidence

**Evaluation Required**: No. This changes access control, not retrieval, ranking, chunking, embedding or prompt or context assembly (Principles III and VIII's evaluation clause do not apply); Principle VIII's observable-behaviour tests do, and are the acceptance matrix above. Whether structural reads improve Investigate is a separate, deferred question (the Investigate baseline programme and MCP-4) and nothing here claims it.

## Assumptions

- Product API 0.14.0 is the contract. The four routes require `generation_id` and answer with the contract's error envelope; they import no model, embedding or generation code (read in source; FR-030 makes it a test, not an assumption).
- The orchestrator needs no change. If FR-030 or FR-051 fails for a route, that route is removed from the set rather than the orchestrator changed under this spec.
- The existing repository policy mechanism (`PERIAGENT_REPO_IDS` mapped to `GATE_PERMITTED_REPO_IDS`) is the single list (D2).
- Route labels beginning `evidence.` inherit the repository-policy and orchestrator-upstream rules in the current map; because FR-021 requires the new rows to be absent when off, that inheritance cannot admit them early. Whether to reuse the label namespace is a plan decision.
- Worst-case response sizes measured so far (relationships 50 edges up to about 44 KiB, trace at 30 nodes up to about 58 KiB on synthetic fixtures and 47 KiB on HTTPX) are samples, not bounds. research.md establishes that no enforced byte bound exists for `symbols`, `relationships` and `trace`, because stored identity, path, label and base strings have no length cap on output or at ingestion; `declarations` has one (256 KiB). The inference that stored strings are bounded by the 1 MiB artifact limit is not verified for every extractor.
- Whether the runtime reports its structural-read capability, which response limit it enforces, and what it does on a gate refusal are consumer-side facts this specification does not know. The owner relays them (FR-026, SC-005).
- A baseline run of Investigate should record the gate setting alongside the runtime version; recording it is the owner's process, supported by FR-025's preflight output.
- Deployment follows `DOCS/deployment/production-docker-compose.md`; the Linux host is a development machine, and nothing here is deployed by an agent.
