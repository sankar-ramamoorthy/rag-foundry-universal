# Documentation Log

Reverse-chronological record of documentation-standard-relevant changes
across `DOCS/` — new ADRs, policy adoptions, and structural migrations.
Routine content edits are tracked by `git log`, not here; this file is
for changes that affect how the knowledge base itself is organized or
governed.

## 2026-12-25

Accepted [ADR-063](/DOCS/adr/ADR-063-mcp-approval-lifecycle.md), the MCP approval lifecycle (#604, spec 031). Documentation only.

## 2026-12-21

Accepted an amendment to the [ADR-055 source navigation supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md) that makes repository Markdown readable (#430, spec 024). Not yet implemented. Documentation only.

Accepted a second amendment making screened configuration and manifest files readable (#547, spec 025), and added the [screening evaluation](/DOCS/test_results/2026-12-21-547-configuration-screening.md).

## 2026-12-19

Added the [strategic index](/DOCS/strategic-index.md), [preservation review](/DOCS/audit/2026-12-19-strategic-preservation-review.md) and [December 12 MCP discussion](/DOCS/notes/2026-12-12-mcp-strategic-discussion.md). The index maps the existing 24 items without changing delivery order or acceptance.

Published [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) separately from [PR #482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482). The December 4 acceptance stands. A dated note identifies the remaining difference between the product API and the investigation gate.

## 2026-12-11

Added the [gateway cancellation and capture operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md) (spec 022 slice 6, #516) and reconciled [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)'s provider-transport description with the accepted direct HTTP adapter architecture. Documentation only.

## 2026-11-29

Proposed [ADR-058](/DOCS/adr/ADR-058-route-registration-identity.md) after the [OpenWorker ingestion investigation](/DOCS/notes/2026-11-29-openworker-route-collision.md) traced duplicate database keys to route extraction.

## 2026-11-25

Added the [#440 Linux dev host verification report](/DOCS/test_results/2026-11-25-440-linux-deployed-run.md) and its raw capture index entries. Documentation only.

## 2026-11-24

Added [Enabling Investigate](/DOCS/notes/20261124-enabling-investigate.md) (#439): the settings, what to expect from the service, and what enabling does not authorize. Documentation only.

Added the [product API access enforcement review](/DOCS/notes/20261124-product-api-access-enforcement-review.md)
(#438) and recorded the owner's decision the same day: the first release serves a single local user. Documentation only here; the localhost port binding is applied in #437.

## 2026-11-23

Recorded owner acceptance of [ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md)
and the frontend-only exception to #208. Added the
[frontend API assessment](/DOCS/notes/20261123-frontend-api-assessment.md) and
[first-release spec](/specs/016-product-frontend/spec.md) for review.

## 2026-11-20

Added the [evidence API assessment](/DOCS/notes/20261120-evidence-api-assessment-404.md) (#404) and the [LAB boundary and communication-folder rules](/DOCS/notes/20261120-lab-boundary-and-communication-folder.md), with a pointer in `CLAUDE.md` so any agent finds them. Proposal and process only; no code or API change.

## 2026-11-18

Proposed the #400 [directional-semantics and compound-obligations experiment](/DOCS/evaluations/directional-compound-routing/protocol.md)
(design only, unexecuted) from the #398 findings. No router, model or
deployment change.

Added the #398 [intent and answer-obligation evaluation](/DOCS/evaluations/intent-obligations/protocol.md):
protocol, [label change log](/DOCS/evaluations/intent-obligations/label-changes.md),
frozen [run manifest](/DOCS/evaluations/intent-obligations/planning-run-manifest.json)
and [local comparison results](/DOCS/evaluations/intent-obligations/planning-comparison-results.md).
Labels were corrected before the first model capture and the manifest was
re-frozen. Experimental only; no routing or production change.

## 2026-11-17

Added the #382 [experimental specification](/specs/009-evidence-aware-execution-router/spec.md),
[architecture proposal](/DOCS/proposals/2026-11-17-evidence-aware-execution-router.md)
and [evaluation protocol/manifests](/DOCS/evaluations/evidence-aware-router/protocol.md).
The package separates routing evaluation, answer support and completion claims,
and supplies SDD traceability and a fresh-context handoff. It authorizes no
implementation, model experiment or production change.

Added the [Windows Source Navigation API release verification](/DOCS/releases/2026-11-17-prod-1447pm-source-navigation-verification.md)
after the operator's Linux deployment. Deployed HTTP/SQL checks pass and the
corpus remains intact. The initial Compose timeout and later six-container
recovery are recorded as owner-reported pending original logs and SSH/container
inspection; operational completion is left for owner review. No code or
deployment changes were performed by this verification.

## 2026-11-16

Implemented the #379 file navigation foundation with the owner-accepted
response/scan/query/deadline limits; added the
[API contract](/DOCS/architecture/source-navigation-api.md) and
[implementation verification](/DOCS/test_results/2026-11-16-379-source-navigation-implementation.md).
Local PostgreSQL fixtures and read-only local HTTP access to Linux evidence
were verified without a deployment. The
[future-agent decision register](/DOCS/notes/brainstorm-20261116-future-agent-architecture.md)
and [earlier direction proposal](/DOCS/notes/20261116-direction-after-375-377-agent-over-local-index.md)
remain exploratory; #282 remains deferred.

Added the accepted [ADR-055 source-navigation supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md)
and [AG0 issue draft](/DOCS/proposals/2026-11-16-ag0-source-navigation-issue.md).
The supplement separates file access from deferred #282 batch/function-node
access. Filed [#379](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/379)
and posted its reconciliation cross-reference to #282 after resolving the
sandbox/keyring credential mismatch. That initial preparation did not implement
endpoints; implementation followed the owner's subsequent approval above.

Added the [#379 frozen range-read protocol](/DOCS/evaluations/2026-11-16-379-source-range-protocol.md)
and [Linux PostgreSQL assessment](/DOCS/test_results/2026-11-16-379-postgresql-source-ranges.md).
The infrastructure diagnostic recommends scan-work limits for review, verifies
the motivating file's retained source, and records the missing large-file,
cold-cache and peak-memory evidence. It does not change the accepted API scope.

## 2026-11-14

Added the [#359 primary development case results](/DOCS/test_results/2026-11-14-359-primary-development-case-results.md)
and the [#359 final report and recommendation](/DOCS/test_results/2026-11-14-359-final-report-and-recommendation.md).
The recommendation is a proposal and is not authorized. The primary raw
records are indexed in `raw-index.json`.

Added the [#359 held-out `mealie` results](/DOCS/test_results/2026-11-14-359-H-mealie-held-out-results.md).
The public questions (PR #366) and the revealed expected chains (PR #367,
stacked on #366) are committed through those PRs, not this one. The raw
records are indexed in `raw-index.json`.

Added the [#359 C7 results](/DOCS/test_results/2026-11-14-359-C7-evidence-selection-results.md)
and the revealed sealed files under `DOCS/evaluations/359-C7/` (byte-identical, marked `-text`).
The raw records are indexed in `raw-index.json`.

## 2026-11-13

Froze the [#359 evidence-selection protocol](/DOCS/evaluations/2026-11-13-359-route-grounded-evidence-selection-protocol.md)
on merge at `45f34e1` and added the [Codex handoff](/DOCS/notes/20261113-359-codex-independent-evaluation-handoff.md)
for the sealed C7 and held-out (`mealie`) ground truth. Added the
[#359 diagnostic harness](/DOCS/evaluations/2026-11-13-359-diagnostic-harness.md)
and the public primary-case files under `DOCS/evaluations/359-primary/`.

## 2026-11-12

Added the [#345 round 3 results](/DOCS/test_results/2026-11-12-345-round3-repro-and-retrieval.md): cache-controlled reproducibility, and
the Step 0 retrieval candidates captured with stubbed generation
(`scripts/retrieval_candidates_345.py`). The raw records are indexed in
`raw-index.json`.

Added the [#345 round 2 results](/DOCS/test_results/2026-11-12-345-round2.md)
and round-2 evidence files and plan under `DOCS/evaluations/inference-pilot-345/`,
whose `.gitattributes` pins LF so the hashes are stable. In `raw-index.json`,
round 1's raw entries are marked deleted locally.

Added the [#345 inference pilot results](/DOCS/test_results/2026-11-12-345-inference-pilot.md)
and its reviewed inputs under `DOCS/evaluations/inference-pilot-345/`
(the implementation context and answer key). The raw records are indexed in
`raw-index.json`.

Added [LLM Provider-Request Capture and Replay](/DOCS/deployment/llm-provider-request-capture.md)
(#344): an opt-in, off-by-default diagnostic for the step from llm_service
to the provider, plus a replay tool. It does not change generation;
inference-configuration experiments are tracked separately in #345.
Added the [inference-side handoff](/DOCS/notes/20261112-inference-baseline-and-provider-capture-handoff.md),
which moves agent working memory (verified facts, open hypotheses, access
boundaries and the pending operator action) into the KB so that Claude Code
and Codex resume from the same record. It is linked from `DOCS/status.md`.

Added the [#346 deployment and #345 Step 0 runbook](/DOCS/deployment/2026-11-12-capture-deploy-and-step0-runbook.md)
and the [draft #345 inference-baseline protocol](/DOCS/evaluations/2026-11-12-inference-baseline-protocol.md).
Updated the handoff note: #346 merged, #344 closed, deployment facts verified.

## 2026-11-11

Accepted [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) (owner) and
merged PR #339 (#337). Deployment and clean re-ingestion remain deferred.

Added the [final CI-06 independent verification](/DOCS/audit/2026-11-11-ci06-pr339-final-verification.md)
at `770e3c9` and the [supplied assessment](/DOCS/notes/2026-11-11-ci06-final-review-assessment.md).
Recorded the recommendation to accept ADR-056 and merge subject to current CI;
corrected the delivery report's count-versus-expression wording and recorded the
open evaluation-cache follow-up (#340). ADR acceptance, merge and deployment state are
unchanged by these documentation updates.

Revised proposed [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) after
the independent CI-06 review: no stored-passage truncation, generation-fenced
reuse, explicit reuse-identity limits and a clean-rebuild rollout (owner
decision). Added the pre-registered
[CI-06 delivery evaluation protocol](/DOCS/evaluations/2026-11-10-ci06-delivery-evaluation-protocol.md)
and a note in ADR-040 on its relationship to ADR-056.

## 2026-11-10

Added the [independent CI-06 review of PR #339 and proposed ADR-056](/DOCS/audit/2026-11-10-ci06-pr339-independent-review.md)
and linked it from the audit index. The review distinguishes live model
counterexamples, source-confirmed lifecycle defects, and evaluation gaps;
recommends holding the PR and retaining the ADR as proposed. It does not amend
the ADR, specifications, implementation, or deployment state.

Proposed [ADR-056: embedding-input contract](/DOCS/adr/ADR-056-embedding-input-contract.md)
(issue #337, CI-06) with its [investigation](/DOCS/audit/2026-11-10-ci06-embedding-input-coverage-investigation.md)
and [measurements](/DOCS/test_results/2026-11-10-ci06-embedding-input-coverage-verification.md):
stored passages are the exact embedding input, sized to the model's real limit,
and the reuse gate re-embeds generations built under the old contract. Proposed,
implemented on a branch for review; not deployed.

Accepted the [CI-01 repository graph snapshot contract](/specs/005-production-correctness/contracts/repository-graph-snapshot.md)
and amended ADR-050/051 and the WP-R3/WP-R5 specifications: one generation-identified
read snapshot, preferred export-scoped repeatable-read transaction, explicit
availability and expected-generation semantics, cache validation, and separate
whole-request freshness fences. Specification work only; application changes
remain unauthorized and real PostgreSQL acceptance evidence remains outstanding.

Accepted the [documentation-conventions proposal](/DOCS/proposals/2026-11-10-documentation-conventions.md)
(issue #332): document types and authority, placement, discoverability and the
investigation-to-implementation path, and amended the
[OKF standard](/DOCS/standards/okf-documentation.md) with the accepted sections.

## 2026-11-08

Added the [E1 handoff note](/DOCS/notes/20261108-e1-control-baseline-and-candidate-handoff.md)
and updated `DOCS/status.md` and the roadmap (issue #325): the frozen named-symbol-first
mechanism spec (PR #324) and the decision to treat it and statement-level delivery as
separate experiments.

Recorded the [E1 held-out control baseline](/DOCS/test_results/2026-11-08-e1-held-out-control-baseline.md)
(issue #321, goal #294): 24 control executions, 12/12 final-context hashes reproduced, primary
function in the pool in 10/12 and delivered in 7/12. Preserved the independent verification report
unmodified. A baseline only: no candidate, no P1-P4 evaluation, no GO/NO-GO.

## 2026-10-12

Formalized [README accuracy and product documentation policy](/DOCS/standards/readme-accuracy.md):
the README describes current product behavior; milestones, issues and progress
remain in `DOCS/status.md`. Added an applicable accuracy check to the PR template
and linked the policy from the contributor guidance and documentation index.
Project licensing declarations must match Apache-2.0 in `LICENSE`.

## 2026-10-10

Accepted [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)
to distinguish development/regression repositories from held-out
generalization tests after the separate #240 and `py-coding-agent` results.
The owner approved the evaluation methodology; any retrieval changes
remain separate decisions.

## 2026-09-18

Accepted [ADR-052](/DOCS/adr/ADR-052-evidence-delivery-context-selection.md)
after WP-R4/#167 merged to main via PR #192. Added
[the quality evaluation record](/DOCS/test_results/2026-09-18-wp-r4-quality-evaluation.md):
the frozen 8-question set run against both WP-R4 and the legacy runtime,
plus a clean-context control, found WP-R4 net positive with no blocking
findings — resolved after switching the eval harness from a local CPU
Ollama (which failed four times on real-PostgreSQL crashes, a
misconfigured service URL, embedding timeouts, and a memory-pressure
process kill) to the Tailscale-reachable production Ollama.

Added a new Phase 6 roadmap tranche to
[`07-Roadmap.md`](/DOCS/audit/07-Roadmap.md) (13 prioritized issues,
#196-#208) superseding `spec.md`'s old "blue-star work remains deferred"
placeholder.

Consolidated project-status tracking to a single location: archived the
top-level `status/` directory (10 dated pre-rename snapshot files,
untouched since the repository's first commit) into
`docs-archive/status-snapshots-2025-2026/`. `DOCS/status.md` was already
documented as the single continuously-updated status doc (see the
2026-09-14 entry below); this closes the gap between that stated intent
and the file tree. Updated `CLAUDE.md`'s documentation map and
`DOCS/index.md`'s Status/Historical sections accordingly.

## 2026-09-17

Added proposed [ADR-052](/DOCS/adr/ADR-052-evidence-delivery-context-selection.md)
and [WP-R4 verification record](/DOCS/test_results/2026-09-17-wp-r4-evidence-delivery.md),
linking passage/context contracts to issue #167 and its uncompleted quality gates.



Added proposed [ADR-051](/DOCS/adr/ADR-051-generation-aware-graph-cache.md)
for WP-R5's narrowed scope (#168): keys `rag_orchestrator`'s graph cache on
`(repo_id, generation_id)` via a new cheap `GET /v1/repos/{repo_id}/generation`
endpoint, LRU-bounds it, and records explicit non-goals (no vector-store
generation filtering, no live two-service HTTP round-trip test). Linked to
[freshness.md](/specs/005-production-correctness/issues/freshness.md).
Merge/CI validation pending.

Split WP-R5/#168 into three separately-tracked issues after reconstructing
it post-R3: #168 itself narrowed to generation-aware query/graph-cache
freshness only, ingestion source-revision provenance (Git ref/resolved
SHA/config fingerprint) moved to new issue #180, and evaluation
three-revision (runtime/corpus/ground-truth) provenance moved to new issue
#181. The original #168 text bundled all three under one acceptance list;
they are different correctness domains with different owners and don't
belong in one implementation unit. `specs/005-production-correctness/issues/
freshness.md` and `spec.md`'s tracking table updated to match. No
implementation for any of the three yet.

Added proposed [ADR-050](/DOCS/adr/ADR-050-repository-lifecycle-consistency.md)
for WP-R3 repository rebuild/delete lifecycle consistency (#166), linked to
the programme's [acceptance and rollout tasks](/specs/005-production-correctness/issues/lifecycle.md).
It persists `repo_id` on `ingestion_requests` independently of graph rows,
adds a repo-scope mutation lock, and corrects generation resolution to match
`persist_graph`'s actual atomic-replace behavior rather than assuming a prior
generation stays servable during a rebuild. Merge/CI validation pending.

Accepted [ADR-049](/DOCS/adr/ADR-049-ingestion-ownership-recovery.md) for
WP-R2 ingestion ownership/recovery (#161), linked to the programme's
[acceptance and rollout tasks](/specs/005-production-correctness/issues/recovery.md).
It distinguishes job ownership from R3 corpus consistency and records explicit
legacy-worker rollout requirements. Merged via PR #177 (`12cf75d`).

## 2026-09-14

Added [`DOCS/status.md`](/DOCS/status.md) — a new top-level, single,
continuously-updated status doc (language/codebase-graph support, RAG
quality results, known issues), distinct from the abandoned `status/`
dated-snapshot directory and from this file's own documentation-
structure-governance scope. Motivated by WP-L5 (issue #134) shipping:
`README.md` had accumulated ADR/issue/`WP-L*` references and status
prose that belonged in a dedicated doc instead, so those moved here and
`README.md` now links to it. `DOCS/index.md` updated with a `## Status`
entry pointing to it.

## 2026-09-13

Added `DOCS/patterns/` — a new top-level category for reusable,
framework-agnostic architecture patterns worth taking to other projects,
distinct from `DOCS/adr/`'s this-repo decision records. First entry:
[Three-Layer Model/Provider Configuration](/DOCS/patterns/three-layer-model-config-pattern.md),
extracted from WP-M6/WP-M7's dynamic model catalog + runtime model policy
work in `llm_service`
([LLM Provider Plan](/DOCS/audit/06-LLM-Provider-LiteLLM-Plan.md)).

## 2026-09-12

Promoted `DOCS/releases/` from a template-only folder to an explicit production
release-record bucket in `DOCS/index.md`. The first successful audited Docker
Compose production release is
[prod-2026-09-12](/DOCS/releases/2026-09-12-prod-release.md); the failed
`827c9cdc` promotion remains linked as part of the release audit trail.

## 2026-08-30

Adopted OKF v0.2 as the standing documentation standard. Added
`DOCS/standards/okf-documentation.md`; `CLAUDE.md` and `DOCS/index.md`
now point to it. New knowledge-bearing docs must comply going forward;
legacy docs migrate opportunistically on substantial edit, not in bulk.
See [issue #75](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/75) /
[PR #76](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/76).

## 2026-08-27

Retrofitted `DOCS/adr/` and added `DOCS/index.md` using the frontmatter
+ `[[wikilink]]` pattern `DOCS/audit/` had already independently
established, generalizing it into the repo's first cross-directory
documentation convention. See
[PR #63](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/63).
