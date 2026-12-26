---
title: "Documentation Index — rag-foundry-universal"
date: 2026-08-27
type: doc-index
status: complete
tags: [index, moc]
aliases: [Docs Index, DOCS MOC]
---

# Documentation Index

This routes to where the knowledge lives — it doesn't restate it. If a fact
here goes stale, fix the routing, not by copying content into this file.

## Start here

- [Follow a recorded HTTPX investigation](/README.md#see-it-in-action) from file
  discovery to the source lines behind an answer.
- [Make a first contribution](/CONTRIBUTING.md) or [arrange a private security report](/SECURITY.md).
- [Review the engineering in 30 minutes](/DOCS/engineering-review.md) by following
  one caller question through the code, tests and recorded evidence.
- [Try the product API](/DOCS/product-api-walkthrough.md) with a Python client,
  the bundled example and a single repository generation.

## Strategy

The [four-horizon strategic index](/DOCS/strategic-index.md) connects the [December 19 review](/DOCS/audit/2026-12-19-strategic-preservation-review.md) to the governing decisions, evidence and [MCP discussion](/DOCS/notes/2026-12-12-mcp-strategic-discussion.md).

## Status

The November 10-11 [engineering retrospective](/DOCS/notes/2026-11-11-two-day-engineering-review.md)
and [technical evidence / Linux handoff](/DOCS/notes/2026-11-11-ci01-ci06-technical-evidence-and-linux-handoff.md)
preserve the reasoning, evidence and operator restart plan for CI-01 and CI-06.

[`DOCS/status.md`](/DOCS/status.md) is the single, continuously-updated
snapshot of what's currently shipped, in progress, and known-broken —
language/codebase-graph support, RAG quality evaluation results, and
known issues. `README.md` links here rather than embedding ADR/issue/PR
numbers itself. Not to be confused with `DOCS/log.md` (documentation-
structure governance) or the old top-level `status/` directory (an
abandoned dated-snapshot convention, archived 2026-09-18 — see
"Historical" below).

## Documentation Standard

[README accuracy policy](/DOCS/standards/readme-accuracy.md) requires product
descriptions to match implementation and validation, with development progress
kept in `DOCS/status.md`. The [PR review checklist](/.github/pull_request_template.md)
records the applicable accuracy and license checks.

New or substantially-edited docs follow
[the OKF documentation standard](/DOCS/standards/okf-documentation.md)
(frontmatter + linking conventions). [`DOCS/log.md`](/DOCS/log.md)
records documentation-standard-relevant history — new ADRs, policy
changes, structural migrations.

## Decisions

The [October 14 code-evidence experiment decisions](/DOCS/evaluations/2026-10-14-code-evidence-experiment-decisions.md)
record the authorized local scope, baseline metrics, fixed-byte constraints and
separate discovery, passage-coverage and context-allocation experiments following
the [LightRAG forensics](/DOCS/test_results/2026-10-13-lightrag-implementation-forensics.md).
The [E1 case manifest](/DOCS/evaluations/code-evidence-e1/README.md) is frozen;
the [completed baseline report](/DOCS/test_results/2026-10-14-code-evidence-e1-results.md)
records six captures, incomplete implementation evidence and a later full-graph
timeout during prototype control setup. Prototype quality remains unverified.
No production selection policy is adopted.
The [statement-level delivery contract](/DOCS/evaluations/code-evidence-e1/statement-level-contract.md)
(#276, **accepted and frozen** 2026-10-28; checksum recorded) specifies the experiment that the
[structural-context oracle](/DOCS/test_results/2026-10-28-e1-structural-context-feasibility.md)
makes worth testing, including the held-out case plan required by ADR-054. The
[frozen held-out set](/DOCS/evaluations/code-evidence-held-out/README.md) (#281; 12 cases over
pypa/hatch, pallets/werkzeug and pdfminer/pdfminer.six, independently reviewed) is ingested and
its corpora are recorded in the [held-out corpus pin](/DOCS/evaluations/code-evidence-held-out/held-out-corpus-pin.json)
([the work record](/DOCS/notes/20261108-e1-held-out-corpus-certification-and-decorator-fix.md));
the frozen control has been run twice and recorded in the
[control baseline](/DOCS/test_results/2026-11-08-e1-held-out-control-baseline.md); the
[named-symbol-first mechanism spec](/DOCS/evaluations/code-evidence-held-out/mechanism-spec-named-symbol-first.md)
is frozen and the candidate is not yet implemented or run. Resume from the
[E1 handoff note](/DOCS/notes/20261108-e1-control-baseline-and-candidate-handoff.md).

`DOCS/adr/` — check each ADR's own `status` field before relying on it;
don't assume numeric order implies currency.

[ADR-049: ingestion ownership and recovery](/DOCS/adr/ADR-049-ingestion-ownership-recovery.md)
records the accepted WP-R2 admission/recovery decision and its R3 boundaries.

[ADR-050: repository lifecycle consistency](/DOCS/adr/ADR-050-repository-lifecycle-consistency.md)
records the accepted WP-R3 repo-identity/generation-resolution/delete-lock
decision and its explicit non-goals (no zero-downtime staged publication).

[ADR-051: generation-aware graph cache](/DOCS/adr/ADR-051-generation-aware-graph-cache.md)
records the accepted WP-R5 (narrowed #168) decision keying
`rag_orchestrator`'s graph cache on `(repo_id, generation_id)` with LRU
bounding, and its explicit non-goals (no vector-store generation filtering,
no live two-service HTTP round-trip test yet).

[ADR-056: embedding-input contract](/DOCS/adr/ADR-056-embedding-input-contract.md)
— **accepted** 2026-11-11 (#337, CI-06; not yet deployed) — makes each stored passage the exact embedding
input and versions that contract in the incremental-reuse gate. See the
[CI-06 investigation](/DOCS/audit/2026-11-10-ci06-embedding-input-coverage-investigation.md)
and [evidence](/DOCS/test_results/2026-11-10-ci06-embedding-input-coverage-verification.md).

The accepted [CI-01 graph snapshot contract](/specs/005-production-correctness/contracts/repository-graph-snapshot.md)
(2026-11-10) clarifies these ADRs: one generation-identified export snapshot,
preferred repeatable-read transaction, expected-generation fencing and validated
cache reuse. Implementation under #335 and local PostgreSQL verification are
recorded in the [CI-01 evidence](/DOCS/test_results/2026-11-10-ci01-graph-snapshot-verification.md);
merge/deployment status belongs in `DOCS/status.md`.

[ADR-053: source authority / subject / provenance model](/DOCS/adr/ADR-053-source-authority-provenance-model.md)
— **proposed**, not yet implemented — records the issue #199 (Phase 6
Stage B) contract: five orthogonal facets (origin/role/subject/
derivation/validity) plus a classification envelope, persisted as an
additive nullable JSON field on `DocumentNode`, no composite authority
score, no LLM calls in classification.

[ADR-054: evaluation dataset isolation and generalization](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)
— **accepted** — defines how development, regression, and held-out
repository evaluations are kept distinct before future retrieval tuning.

[ADR-055: node-text read endpoint](/DOCS/adr/ADR-055-node-text-read-endpoint.md)
— **accepted** (2026-10-28), not implemented — records that no ingestion_service endpoint
returns a node's original source text by canonical id and decides on one bounded,
generation-fenced, read-only `POST` endpoint, for the statement-level E1
experiment (#276). Accepting it authorizes no implementation by itself.

[ADR-059: supported API for external agents](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) covers the product API and the outstanding PeriAgent interface reconciliation.

[ADR-061: MCP adapter architecture and evidence boundary](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md) is accepted for the read-only MCP pilot (spec 027, #571); the package is `mcp_server/`.

[ADR-063: MCP approval lifecycle](/DOCS/adr/ADR-063-mcp-approval-lifecycle.md) is accepted (spec 031, #604); nothing is implemented.

[ADR-064: migration-aware deployment](/DOCS/adr/ADR-064-migration-aware-deployment.md) (#191) is proposed with its implementation.

[ADR-062: repository eligibility and per-run evidence pass](/DOCS/adr/ADR-062-investigate-repository-eligibility.md) is accepted (spec 030, #551).

[ADR-060: gateway authentication, approved connections, signed pins and runtime settings](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)
is accepted for the tool-capable gateway (#516). Slice 1, the control plane, is merged
([verification](/DOCS/test_results/2026-12-08-516-slice-1-verification.md)); slice 2, the
completion route and OpenAI-compatible transport, is merged
([verification](/DOCS/test_results/2026-12-09-516-slice-2-verification.md)); slice 3, the
NVIDIA NIM, Groq, OpenRouter and Anthropic routes, is merged
([verification](/DOCS/test_results/2026-12-10-516-slice-3-verification.md)); slice 4, native
Ollama, is merged
([verification](/DOCS/test_results/2026-12-11-516-slice-4-verification.md),
[slice 4](/specs/022-tool-capable-gateway/slice-4-native-ollama.md)); slice 5, declared
prices, is merged (PR #531; [slice 5](/specs/022-tool-capable-gateway/slice-5-declared-prices.md),
[verification](/DOCS/test_results/2026-12-11-516-slice-5-verification.md),
[operator guidance](/DOCS/deployment/gateway-price-declarations.md)); slice 6,
caller-disconnect cancellation and bounded diagnostic capture, is merged (PR #533). All six
slices are complete offline; live, packaging and integration verification are outstanding
([slice 6](/specs/022-tool-capable-gateway/slice-6-cancellation-capture-privacy.md),
[verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md),
[operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md)). Status is in
[`status.md`](/DOCS/status.md). The
[offline feasibility results](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md)
record what the model library does and what still needs live verification.

## Audit & Planning

[ADR-055 source-navigation supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md)
records the accepted Phase 6 / AG0 direction for file discovery and stored-source
reads before an agent. The [API contract](/DOCS/architecture/source-navigation-api.md)
defines the #379 endpoints, limits, provenance, errors and lifecycle behavior.
The [initial issue draft](/DOCS/proposals/2026-11-16-ag0-source-navigation-issue.md)
is retained as an obsolete preparation record. Deployment remains operator-owned.
The [read-only PostgreSQL range assessment](/DOCS/test_results/2026-11-16-379-postgresql-source-ranges.md)
records live timings, provenance, memory/cache limits and proposed scan budgets;
files larger than 4 MiB were absent from production. The implementation's isolated
PostgreSQL tests cover a 5 MiB fixture without changing production data.
The [implementation verification](/DOCS/test_results/2026-11-16-379-source-navigation-implementation.md)
records isolated PostgreSQL lifecycle tests and local HTTP reads of the retained
Linux source. The [future-agent register](/DOCS/notes/brainstorm-20261116-future-agent-architecture.md)
captures open design questions without selecting an agent architecture.

The production-correctness programme
([WP-R1 through WP-R8](/specs/005-production-correctness/spec.md), with
[delivery plan](/specs/005-production-correctness/plan.md),
[execution handoff](/specs/005-production-correctness/HANDOFF.md), and
[September 16 audit](/DOCS/audit/2026-09-16-repository-architecture-audit.md))
is substantially closed as of WP-R4/#167 (2026-09-18). The
[memory design review](/DOCS/audit/2026-09-16-bounded-ingestion-memory-design-review.md)
informs the amended [004 specification](/specs/004-bounded-ingestion-memory/spec.md).

The active next tranche is **Phase 6** in
[`07-Roadmap.md`](/DOCS/audit/07-Roadmap.md#phase-6--repository-document-and-coding-agent-intelligence) —
13 prioritized issues (#196-#208) covering incremental ingestion/snapshot
lineage, repository intelligence (ORIENT/TRACE/IMPACT), provenance/source
authority, and related foundation work, **reorganized 2026-10-12** under
R/A/D/E/O/P workstream labels (every issue number and shipped checkbox
preserved; see the roadmap for the full reconciliation). Items 1-3
(#196, #197, #198) and their fast-follows (#216, #220, #221) have
shipped. #200 Stage A (mechanical bounded evidence sufficiency, its own
internal A0-A5 stage labels — distinct from the roadmap's new `AG0`-`AG5`
coding-agent items) has shipped — see [status](/DOCS/status.md); its full
frozen live-evaluation gate remains open. Next is #199 (source authority /
subject / provenance, ADR-053 proposed, not yet implemented), then a #200
Stage C follow-up combining both. Separately, #254's normal-mode evidence-
delivery symptom is production-verified resolved (#257, PRs #258-#260);
#254 stays open for its overview-policy and historical seed-set questions
— see the [production verification record](/DOCS/test_results/2026-10-11-issue-254-257-production-verification.md).

Start at [[audit/00-Audit-Overview]] — the audit subtree's own index
(codebase findings, scalability/platform/LLM-provider plans, the roadmap,
and the RAG quality evaluation methodology).

[[audit/09-Retrieval-Technique-Decision-Gates]] — external retrieval/
generation ideas recorded as hypotheses with evidence-triggered decision
gates, not roadmap items; deliberately not linked from `07-Roadmap.md` or
`00-Audit-Overview.md`'s work-package index so an idea can't become
architecture just by being written down.

## Architecture Deep-Dives

`DOCS/architecture/` — diagrams and flow references (e.g. codebase ingestion
flow, repo query ASCII flow, extraction hierarchy model). Not yet
frontmatter-linked — planned follow-up.

## Deployment

[Windows local setup](/DOCS/deployment/windows-local-setup.md) covers PowerShell,
Docker Desktop, local Ollama and the first repository query.

[Native Linux setup](/DOCS/deployment/linux-local-setup.md) covers local Ollama,
the client bridge, migrations, a first query and restart checks.

[Mac local setup](/DOCS/deployment/mac-local-setup.md) provides the local Ollama
handoff, environment template, startup commands and first-use guidance.

`DOCS/deployment/` holds operational deployment guidance. Start with
[Production Docker Compose Release Process](/DOCS/deployment/production-docker-compose.md)
for the manual production release procedure, provenance checks, validation,
and rollback rules. [Agent Execution Boundaries](/DOCS/deployment/agent-execution-and-verification.md)
covers the operator-owned deployment boundary, the local/deployed execution
model, the four SHAs that can differ, and the limits of HTTP-based
verification. [LLM Provider-Request Capture and Replay](/DOCS/deployment/llm-provider-request-capture.md)
(#344) is the opt-in record of exactly what llm_service sends to the
inference provider (flattened prompt, options, raw response, effective
Ollama context length), plus a replay tool.
[Credentials in older model-service logs](/DOCS/deployment/llm-credential-log-exposure.md)
(#505) is the proposed procedure for finding, rotating and removing them.

[Secret screening of ingested content](/DOCS/deployment/secret-screening.md)
(#548) says what screening detects and misses; it is not released.

[Remediating secrets already stored by ingestion](/DOCS/deployment/secret-remediation-runbook.md)
is a proposed, unexecuted operator runbook (#609).

[Repository identity change for addresses that hold a credential](/DOCS/deployment/repository-address-identity-change.md)
(#608) says which repository IDs move, and what that means for existing records,
MCP approvals and remediation.

[Deployment recommendation for the repository address credential fix](/DOCS/deployment/2026-12-25-credential-fix-deployment-recommendation.md)
is a draft for the owner (#608). Nothing is deployed by it.

`DOCS/releases/` holds production release records. The four API services now
report `prod-2026-11-17-1447pm` / `e958052`; the
[Windows Source Navigation API verification](/DOCS/releases/2026-11-17-prod-1447pm-source-navigation-verification.md)
records passing deployed HTTP checks and the pending container/log attestation.
The older [prod-2026-09-12 record](/DOCS/releases/2026-09-12-prod-release.md)
is historical. The earlier
[827c9cdc failed promotion](/DOCS/releases/2026-09-12-827c9cdc-failed-promotion.md)
is retained as part of the audit trail.

## Proposals

The [evidence-aware execution router proposal](/DOCS/proposals/2026-11-17-evidence-aware-execution-router.md)
and [experimental SDD specification](/specs/009-evidence-aware-execution-router/spec.md)
track #382 (Phase 6). The [protocol and manifests](/DOCS/evaluations/evidence-aware-router/protocol.md)
define unexecuted development experiments; no router implementation or model
expenditure is authorized. Resume from the [handoff](/specs/009-evidence-aware-execution-router/HANDOFF.md).

The [Phase 6 Claude handoff](/DOCS/proposals/2026-09-19-phase-6-sufficiency-authority-handoff.md)
plans #200 mechanical sufficiency, then #199 authority/subject/provenance, then
authority-aware sufficiency checks. Its
[code findings](/DOCS/notes/2026-09-19-phase-6-sufficiency-findings.md)
record the inspected baseline and implementation seams. This is proposed work,
not a shipped capability.

[The roadmap-reorientation proposal](/DOCS/proposals/2026-10-11-roadmap-reorientation-agent-ready-intelligence.md)
(`status: integrated`, 2026-10-12) — reconciled and integrated into
`07-Roadmap.md`'s Phase 6 (above); kept as the historical rationale record,
not a live planning document.

The [documentation-conventions proposal](/DOCS/proposals/2026-11-10-documentation-conventions.md)
(#332, `accepted`) drafts document types, authority, placement, navigation and the
investigation-to-implementation path; see its
[review note](/DOCS/notes/20261110-knowledge-base-conventions-review.md).

`DOCS/proposals/` — process/tooling proposals under discussion, not yet
binding: [[proposals/sdd-spec-kit-adoption]],
[[proposals/lean-instruction-routing-layer]] (before Phase 3).

## Evidence / Test Results

The [exact-search fallback evidence](/DOCS/test_results/2026-12-25-176-exact-search-fallback.md)
(#176) shows recovery of underfilled searches and where its 5 s limit stops
holding.

The [November 12 retrieval-mechanism diagnostics](/DOCS/test_results/2026-11-12-retrieval-mechanism-diagnostics.md)
compare vector, lexical, filtered and fused discovery on the existing LightRAG
and self-repository failure corpora, verify structural navigation, and study
external implementations. They supersede product positioning as the immediate
investigation focus; no replacement architecture is selected.

The [#359 route-grounded evidence-selection protocol](/DOCS/evaluations/2026-11-13-359-route-grounded-evidence-selection-protocol.md)
was frozen on merge at `45f34e1` (PR #360). It pre-registers the next #342/#194 diagnostic and
binds it to explicit overfitting controls under ADR-054: generic-rule
enforcement, scoring separation, a declared primary arm, a within-repo route
check by an independent author, and a held-out repository gate. The [Codex handoff](/DOCS/notes/20261113-359-codex-independent-evaluation-handoff.md)
sets out the sealed ground-truth procedure and the prerequisites before any run.
The [#359 diagnostic harness](/DOCS/evaluations/2026-11-13-359-diagnostic-harness.md)
executes it stage by stage with hash checks; its fixed interpretations are listed there.
The [#359 C7 results](/DOCS/test_results/2026-11-14-359-C7-evidence-selection-results.md)
report the first sealed run: 3 routes attempted, 2 evaluable, and 0 end-to-end
passes. 4 KB is structurally too small for these traces.
The [#359 held-out `mealie` results](/DOCS/test_results/2026-11-14-359-H-mealie-held-out-results.md)
are the generalization test: E2E 0/3 (no route resolved), and ORACLE-ENTRY
0/48 cells. Discovery stops at the entry handler, and no loss is caused by
the budget.
The [#359 primary development case](/DOCS/test_results/2026-11-14-359-primary-development-case-results.md)
(`POST /v1/rag`, previously studied) fails in every cell, with G2 at most
4/12 core. The [#359 final report and recommendation](/DOCS/test_results/2026-11-14-359-final-report-and-recommendation.md)
compares the three perspectives. It proposes query-time transparency about
unresolved routes and incomplete chains, separate from the architectural
graph-construction work.
The [#359 engineering retrospective](/DOCS/notes/2026-11-14-359-engineering-retrospective.md)
is a historical narrative of the closed evaluation; the reports above govern.

The [#342 trace rerun after #354](/DOCS/test_results/2026-11-13-342-post-354-trace-rerun.md)
re-measures the graph trace on the re-ingested generation `8cbedbb9`.
`rag_endpoint → run_rag` now resolves, and the trace reaches 7 of 13 chain nodes.
The live graph matches the in-memory fix-on build, and the remaining gaps are
listed.

The [#354 import-resolution validation](/DOCS/test_results/2026-11-12-354-import-resolution-validation.md)
rebuilds the pinned self-repo revision with and without service-root import
resolution (ADR-032 amendment). `src.` placeholders fall from 1,245 to 18. No
real node ID changes and no real edge is lost; 36 of 36 sampled edges were
verified against source.

The [#342 A/B/C discovery diagnostic](/DOCS/test_results/2026-11-12-342-abc-discovery-diagnostic.md)
tests vector, question-derived lexical/symbol and route-anchored graph discovery
on the unchanged POST /v1/rag trace question. Only the route anchor finds the
entry point. Traversal stops at hop 2 on unresolved service-local (`src.`)
imports, and a service-root import-resolution rule is the smallest next change.

The [graph export benchmark](/DOCS/test_results/2026-10-28-graph-export-benchmark.md) (issue #273) records how `GET /v1/graph/repos/{repo_id}` behaves under 1/2/4 simultaneous exports before and after PR #272 (latency, `/version` responsiveness, memory, response equivalence). Local and synthetic; it does not explain the E1 control-replay timeout (#270).

[WP-R4 evidence delivery](/DOCS/test_results/2026-09-17-wp-r4-evidence-delivery.md)
tracks local mechanics verification and outstanding quality gates;
[ADR-052](/DOCS/adr/ADR-052-evidence-delivery-context-selection.md) records the accepted contract.

Issue #240's [pinned overview comparison](/DOCS/test_results/2026-10-03-issue-240-frozen-quality-comparison.md)
records the failed quality gate, raw traces, and next experiment. Its
[restart handoff](/DOCS/notes/20261003-issue-240-restart-handoff.md) preserves
the branch, production, and publication state.
The [October 8 HTTP structured-answer comparison](/DOCS/test_results/2026-10-08-issue-240-http-structured-comparison.md)
records the later matched 11-request result and its remaining merge gate.

Issue #257/#254's [production verification](/DOCS/test_results/2026-10-11-issue-254-257-production-verification.md)
confirms two merged retrieval-pipeline fixes (structural discovery past a
one-hop expansion limit; context-allocation priority for explicitly-named
methods) against the live deployed stack — the authoritative method is
now discovered, fetched, and cited in the generated answer for normal-
mode queries. The [October 12 overview control comparison](/DOCS/test_results/2026-10-12-issue-254-overview-control-comparison.md)
records 30 matched pinned requests: overview correctness improves, but
claim selection removes explicit-path method evidence and produces false
code-absence answers. This confirmed regression and the historical seed-set
discrepancy remain open, separate work under #254.
The [local policy candidate](/DOCS/test_results/2026-10-12-issue-254-policy-candidate.md)
preserves R1 implementation/CLI evidence and all eight overview passes in
30 additional matched requests, but its answer gate still fails. It remains
unmerged and undeployed; held-out #243 evaluation is not claimed complete.
The [agent-loop completeness diagnosis](/DOCS/test_results/2026-10-12-issue-254-loop-evidence-completeness.md)
records two unchanged observed replays and the actual generation payload:
provider/feedback passages are not fetched, exact `main`/full CLI passages
lose to byte capacity, and equivalent file-level startup/CLI handoffs survive.
It corrects the candidate report's `main` chunk-count attribution and keeps
incomplete delivery separate from incorrect synthesis and independent C1 grounding.
The [fixed-cap complete-evidence experiment](/DOCS/test_results/2026-10-12-issue-254-complete-evidence-experiment.md)
then fits five normal-flow transition witnesses in 4024 evidence bytes and
compares three matched pairs with the unchanged captured candidate context.
Memory-input/feedback explanation improves to 3/3, while full factual/attribution
acceptance remains 0/3. This is a manual source-excerpt oracle with state-dependency
limits, not an implemented selector or a completed #243 evaluation.
The [separate automatic-coverage and frozen-evidence grounding tests](/DOCS/test_results/2026-10-12-issue-254-separated-investigations.md)
find that a 3952-byte offline AST selection still misses feedback/startup and
branch relationships. A six-call explicit answer-contract comparison passes
0/3 full-loop gates in each arm and gives no scored improvement. No runtime
policy is changed; state dependencies remain unresolved and #243 is deferred.


`DOCS/test_results/` — benchmark and verification records tied to specific
audit findings.

## Evaluations

[Secret screening evaluation protocol](/DOCS/evaluations/2026-12-25-548-screening-protocol.md)
(#548, stage 0) freezes the questions and judging rule, for the owner's approval.
[Its results](/DOCS/test_results/2026-12-26-548-screening-evaluation.md) (stage 6)
had their losses accepted by the owner on 2026-12-26, with a
[development-informed rerun](/DOCS/test_results/2026-12-26-548-screening-rerun.md)
after the detector rulings, and a
[second one](/DOCS/test_results/2026-12-26-548-screening-rerun-policy3.md) with
table rules.
[Remaining detection gaps](/DOCS/test_results/2026-12-26-548-detection-gap-assessment.md)
(#548) lists the recommended release blockers. They are closed in policy
version 4, with the
[incremental loss](/DOCS/test_results/2026-12-26-548-screening-rerun-policy4.md).

The [local D0 attempt](/DOCS/test_results/2026-10-12-document-rag-local-ingestion-blocker.md)
resolves Docker isolation but finds Markdown upload's IR/legacy-consumer mismatch:
HTTP admission followed by terminal failure, with zero answer requests. Ingestion
repair precedes baseline execution, native formats and MCP.

The [D0 post-deployment preflight](/DOCS/test_results/2026-10-12-document-rag-post-deploy-preflight.md)
verifies frozen source bytes and a ready index, but repository fixtures are tagged
as code and excluded by the document path. The baseline awaits isolated document
uploads; it has no answer-quality score.

The current focus is the [D0 document-RAG baseline](/DOCS/evaluations/2026-10-12-document-rag-baseline.md),
with twelve frozen synthetic development cases. Corpus isolation is now available,
but Markdown upload fails at the IR consumer; no document quality score is claimed.
[#254 is deliberately deferred](/DOCS/notes/2026-10-12-issue-254-deferred.md)
with the failed acceptance gate open, candidate preserved, C1 separate and #243
held-out evaluation untouched.

`DOCS/evaluations/` — pre-registered evaluation question/candidate sets
(defined before the experiment runs, distinct from `DOCS/test_results/`'s
post-hoc verification evidence):
[[evaluations/2026-09-07-evidence-survival-question-set]].
The [issue #240 frozen overview set](/DOCS/evaluations/2026-10-03-issue-240-frozen-overview-quality.md)
defines the current repository-overview comparison and controls.

## Patterns

`DOCS/patterns/` — reusable, framework-agnostic architecture patterns
worth taking to other projects (distinct from `DOCS/adr/`'s
this-repo decision records):
[Three-Layer Model/Provider Configuration](/DOCS/patterns/three-layer-model-config-pattern.md).

## Notes

`DOCS/notes/` — ad hoc working notes.

The [retrieval-side handoff](/DOCS/notes/20261112-code-intelligence-342-354-handoff.md)
lets a person, Claude Code or Codex resume #342/#354. It covers current state,
agreed next steps, Linux-host access boundaries (a development machine despite
"production" naming) and script gotchas.

The [November 12 strategy discussion index](/DOCS/notes/2026-11-12-strategy-notes/00-Strategy-Discussion-Index.md)
routes to retrieval and investigation strategy notes, including the SCIP semantic
enrichment and graph evidence addendum. These are discussion notes, not accepted
architecture decisions or implementation authorization.

The [repository intelligence architectural challenge](/DOCS/notes/2026-11-12-strategy-notes/2026-11-12-repository-intelligence-architecture-challenge.md)
compares fixed retrieval, adaptive investigation and agent-oriented tools against
the owner's priority of coding-agent task completion. Its
[proposed experiment protocol](/DOCS/evaluations/2026-11-12-repository-intelligence-strategy-experiments.md)
defines falsification tests; no architecture choice or experiment execution is approved.

## Historical (non-authoritative)

`../docs-archive/` — do not treat as current source of truth, including
its `status-snapshots-2025-2026/` subdirectory (dated pre-rename project
notes, formerly a top-level `status/` directory — consolidated 2026-09-18
since it had been untouched since the repository's first commit and
duplicated `DOCS/status.md`'s purpose).
[[../README_VISION|README_VISION.md]] — March 2026 external vision/design-intent
writeup, now annotated (2026-08-27) distinguishing what shipped from what's
still only envisioned; not a current-state reference.

For **current** project status, see [`status.md`](/DOCS/status.md) above
this section — it's the single, continuously-updated status document;
nothing else in the repo should be treated as an alternative to it.
