---
title: "Project Status"
date: 2026-11-18
type: status
status: current
tags: [status, overview]
related:
  - "[Documentation Index](/DOCS/index.md)"
  - "[Multi-Language Graph Plan](/DOCS/audit/03-Multi-Language-Graph-Plan.md)"
  - "[Audit Overview](/DOCS/audit/00-Audit-Overview.md)"
---

# Project Status

Single evolving snapshot of what's currently shipped, in progress, and
known-broken. **Update this file in place** on substantial changes —
don't create a dated copy of it (that was the old top-level `status/`
directory convention, archived 2026-09-18 into
`docs-archive/status-snapshots-2025-2026/` since it had been abandoned
since the repository's first commit; see `DOCS/index.md`'s "Historical"
section) and don't confuse it with [`DOCS/log.md`](/DOCS/log.md), which
tracks documentation-*structure* governance changes, not feature/project
status.

This is where ADR/issue/PR-numbered detail belongs — `README.md` links
here rather than embedding it, so the README stays a stable reference
document.

## MCP approval lifecycle (2026-12-26, implemented, not released)

The approval process of the MCP pilot is redesigned to remove routine file editing
and restarts ([spec 031](/specs/031-mcp-approval-lifecycle/spec.md),
[ADR-063](/DOCS/adr/ADR-063-mcp-approval-lifecycle.md), #604). Phase 0 is in the
adapter: approval store, commands, `install`, and nine tools
([how to use it](/mcp_server/README.md)). No release tag exists and no client has
been switched over; the release is accepted only after verification against a real
Foundry and a walkthrough on Windows.

## Migration-aware deployment (2026-12-26, implemented, not deployed)

[#191](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/191),
[ADR-064](/DOCS/adr/ADR-064-migration-aware-deployment.md). The ingestion and
vector services start only on the migration head their build carries.
`prod-refresh.sh` checks the database before building and, with `--migrate`,
backs it up, migrates and deploys. The first release carrying this must be run
from its own checkout
([release guide](/DOCS/deployment/production-docker-compose.md)).

## Investigate repository eligibility (2026-12-25, deployed)

Phase 6 A, [#551](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/551).
With no repository list, every ready repository can be investigated, each run
limited by a signed pass to its repository and generation
([spec 030](/specs/030-investigate-all-repositories/spec.md),
[ADR-062](/DOCS/adr/ADR-062-investigate-repository-eligibility.md)). The owner
deployed it on 2026-12-25 and removed the list
([evidence](/specs/030-investigate-all-repositories/t070-results.md): both
preflight stages passed).
T080 remains: end the 0.12.0-draft transition and require the pass with a list
too. A deleted repository's run asks the user to retry
([#601](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/601)).
The guarantee is per pass
([#598](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/598)).

## Read-only MCP pilot (2026-12-23)

Phase 6 A (AG1), [#571](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/571)
under [#570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570),
[spec 027](/specs/027-mcp-pilot-tools/spec.md),
[ADR-061](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md) (accepted).
`mcp_server/` is a separate local stdio package with five read-only tools over the
supported product API 0.11.0: `open_repository`, `orient_repository`, `find_files`,
`list_declarations`, `read_source`. It is an external product API client, adds no
Foundry endpoint and calls no model. Verified by offline unit, contract and integration
tests (a fake Foundry whose every response is validated against the published OpenAPI schemas; its own CI job), and by a run against an isolated local Foundry holding a synthetic repository (T043).
See the [completion report](/DOCS/test_results/2026-12-23-571-mcp-pilot-completion.md).
**Real clients (2026-12-23):** Claude Code 2.1.357 and Codex 0.179.0 each discovered all five tools
without a model (T040, discovery only; [report](/DOCS/test_results/2026-12-23-571-t040-discovery.md)).
Both clients then called all five tools on the same HTTPX generation in separate
authorized T041 runs. [Claude Code 2.1.357](/DOCS/test_results/2026-12-23-571-t041-claude-code-httpx-timeout.md)
and [Codex CLI 0.180.0](/DOCS/test_results/2026-12-23-571-t041-codex-httpx-timeout.md)
each returned citations verified against the pinned checkout. This satisfies
SC-001 for these clients. T042 remains deferred. MCP-2 and the MCP-4 benefit
evaluation remain outstanding (protocol section 7A frozen, 7B deferred).

**MCP-2 (structural navigation): S0 to S3 merged (#587, #588); closeout and HTTPX rows done.**
[#578](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/578),
[spec 028](/specs/028-mcp-structural-navigation/spec.md) (spec, research and decisions,
plan, proposed product API and tool contracts, acceptance matrix). Characterization of
graph traversal stays in [#572](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/572).
S0 (foundations on synthetic fixtures) was conditionally approved and its two review
findings are fixed; S1 (the `symbols` route and `find_symbols`, product API 0.12.0) is
accepted after independent verification; S2 (the `relationships` route and
`get_relationships`, product API 0.13.0, with the #572 characterization note) is
accepted and its four review findings are fixed; S3 (the `trace` route and
`trace_symbol`, product API 0.14.0) is merged. The closeout (T050, T051) drove all
eight tools through the real stdio adapter against an isolated local stack holding a
synthetic repository: 29 of 29 checks across two generations, stale handling, every
cited call-site line verified against the source. The HTTPX rows (T052, model-free,
read-only, on the deployed host) followed: 7 of 8 reproduce and the eighth differed
only because the quickstart's expected line numbers were wrong (corrected). Not done
and not authorised: real-client checks on the structural tools, any hosted model, any
benefit claim (that is MCP-4). Evidence:
[S0 characterization, measurements and limits](/DOCS/test_results/2026-12-23-578-s0-foundations.md),
[S1 route, tool, event-loop and deadline measurements](/DOCS/test_results/2026-12-23-578-s1-symbols.md),
[#572 edge characterization](/DOCS/test_results/2026-12-23-572-trace-edge-characterization.md),
[S2 relationships](/DOCS/test_results/2026-12-23-578-s2-relationships.md),
[S3 trace](/DOCS/test_results/2026-12-23-578-s3-trace.md),
[closeout run](/DOCS/test_results/2026-12-24-578-s4-closeout.md),
[HTTPX rows](/DOCS/test_results/2026-12-24-578-t052-httpx-rows.md).

## Readable configuration and manifest files (2026-12-21)

Phase 6 [#547](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/547),
[spec 025](/specs/025-configuration-source-read/spec.md): listed configuration
and manifest files are stored for reading only, after credential screening, and
labelled as configuration. Ask does not search them. Verified by unit,
PostgreSQL and UI tests and a
[screening evaluation](/DOCS/test_results/2026-12-21-547-configuration-screening.md).
Not deployed. Repositories need ingesting again, and the
[live checks](/specs/025-configuration-source-read/quickstart.md) are open,
including whether the investigation service accepts the new values. Screening
other content is
[#548](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/548).

## Repository ingestion skips symbolic links (2026-12-21)

[#552](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/552):
ingestion read through symbolic links, including ones pointing outside the
checkout. It now skips every link. Verified by unit tests on Linux. Not
deployed: a running deployment still follows links until this is released, and
content already stored through a link stays until that repository is indexed
again.

## Readable Markdown and citation source kinds (2026-12-21)

Phase 6 [#430](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/430),
[spec 024](/specs/024-markdown-source-read/spec.md): repository Markdown is
readable through source navigation without re-ingestion, every citation says
whether it cites code or documentation, and investigation findings backed only
by documentation are shown as not confirmed in code. Verified by unit,
PostgreSQL and UI tests. Not deployed. The live checks in the
[quickstart](/specs/024-markdown-source-read/quickstart.md) are open, including
whether the investigation service accepts a Markdown file type and the added
`source_kind` field on source reads. Related work
not started: configuration files
[#547](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/547)
and secret screening
[#548](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/548).

## Investigate model selection (2026-12-20)

Phase 6 [#439](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/439)
covers [per-run selection and accounting](/specs/023-periagent-investigate-v1/runtime-model-selection.md).
React switched between two installed Ollama models with the same running
services. Both returned accounting and neither produced findings. Hosted
acceptance and answer evaluation remain open. This does not close Spec 023.

## Native Linux networking (2026-12-18)

The owner accepted [T314 networking](/specs/023-periagent-investigate-v1/verification.md#t314-acceptance)
and [T315 runtime mount validation](/specs/023-periagent-investigate-v1/verification.md#t315-acceptance)
under #519 and #535 within their local, disposable verification scope.
T316 adds [persistent Linux release settings](/DOCS/deployment/production-docker-compose.md#persistent-linux-refresh)
and a model-free refresh option. Both issues remain open.
T317 supports selecting a compatible production PG15 image for an existing cluster.
The external runtime capability and response limits have separate offline evidence.
Host policy, actual connectivity, deployment, T307, remaining T310 and
integrated verification are still operational prerequisites. G1–G6 remain open.

## Phase 6 ingestion correctness

The [OpenWorker ingestion defect #459](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/459) affects repositories with overlapping FastAPI routes under one directory. The fix scopes each route to its handler. A local graph replay found 68,580 distinct IDs for 68,580 OpenWorker nodes, and a PostgreSQL regression covers two successive builds. [Incident analysis and interview account](/DOCS/notes/2026-11-29-openworker-route-collision.md)

## Source navigation (Phase 6 / AG / AG0)

For [issue #394](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/394),
the local Custom RAG implementation was tested against deployed ingestion,
vector retrieval and Ollama. With Custom set to 8,192 bytes, the 16,384-token
Qwen3:4b runner received 8,153 evidence bytes in 11 whole passages. The
Gradio callback displayed five distinct sources matching the captured request.
With a primary HTTP 503 injected locally, a real Granite4:350m fallback with
a 4,096-token window received 1,312 bytes in two passages and displayed one
source. The full prompt bounds were 8,663 and 2,001 tokens respectively,
with 2,048 tokens reserved for output in each case. Every passage matched
its manifest hash. The tests used Ollama 0.32.1 without capacity profiles;
the Qwen runner was temporarily loaded at 16,384 for the wide-window test.
See the [acceptance contract](/specs/010-custom-evidence-capacity/spec.md)
and [configuration guide](/DOCS/deployment/rag-evidence-budgets.md).

Issue #388 connects explicit single-file Python function inventories to
Gradio and the repository RAG endpoint. A local API handler against the
deployed ingestion service returned 13 functions for
`rag_orchestrator/src/retrieval/codebase_utils.py`, with verified completion
and zero model calls. The Gradio repository query also accepts Auto, Compact,
and Custom evidence budgets for ordinary RAG.

Issue #390 adds conversational inventory wording such as “What functions
does ingest.py have?” and a spelling hint for unmatched basenames. A deployed
control using “What functions are in ingest.py?” returned eight definitions
with zero model calls.

Issue #392 sets the Gradio Custom prefill to 4,096 evidence bytes and
explains the model capacity requirement when a larger request is rejected.

The [ordinary RAG budget comparison](/DOCS/test_results/2026-11-17-386-context-budget.md)
records #386's mocked provider checks and offline passage delivery. Live
answer quality for the new budget modes remains unevaluated.

The documentation-only [#382 architecture/evaluation package](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/382)
proposes an [evidence-aware router](/DOCS/proposals/2026-11-17-evidence-aware-execution-router.md)
and [SDD experimental contract](/specs/009-evidence-aware-execution-router/spec.md)
with [twelve development cases and independent scoring](/DOCS/evaluations/evidence-aware-router/protocol.md).
The [#384 experimental Python slice](/DOCS/test_results/2026-11-17-384-execution-policy.md)
exercises deterministic inventory and H-3 with mocked dependencies. The quality
experiment still awaits a frozen manifest and model and spending approval.
The existing #207 evidence gate and separate #282 scope remain intact.

[#379](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/379)
implements file discovery and exact stored-source reads in `ingestion_service`.
The [API contract](/DOCS/architecture/source-navigation-api.md) and accepted
[ADR-055 supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md) record
the owner-approved bounds and current-completed-generation-only behavior.
#282 remains deferred batch/function-node access. RAG answering is unchanged.

The [implementation verification](/DOCS/test_results/2026-11-16-379-source-navigation-implementation.md)
records 41 focused passing tests, 286 root tests, 508 ingestion unit tests
(4 existing skips), and 39 existing PostgreSQL regression cases. Ruff and
scoped Pyright pass; whole-repository Pyright still reports 417 diagnostics,
none in the new source-navigation/diagnostic files. An isolated local 5 MiB
fixture verifies early-read success and explicit late-read scan exhaustion.

Local HTTP calls through the new source-only router against the unchanged Linux
database retrieved the full `codebase_utils.py` module in `f7641840`: 274 lines,
13 functions, hash matching its source revision. The
[pre-implementation assessment](/DOCS/test_results/2026-11-16-379-postgresql-source-ranges.md)
remains the record of real-corpus performance (largest stored file 604 KiB).
True cold-cache cost and backend transient peak memory remain unmeasured.
The operator subsequently deployed the release reporting `e958052` /
`prod-2026-11-17-1447pm`. The [Windows live-verification record](/DOCS/releases/2026-11-17-prod-1447pm-source-navigation-verification.md)
captures 41 passing assertions against the deployed HTTP API and read-only SQL
health, with the existing repository/generation/counts intact. Four API services
report the expected SHA. OCI labels (including Gradio), Docker health states and
the original Compose timeout/recovery logs remain pending SSH access; operational
completion awaits owner review. Codex performed no deployment or data changes.

The [future-agent register](/DOCS/notes/brainstorm-20261116-future-agent-architecture.md)
preserves exploratory questions; it selects no controller, memory or delegation
architecture and authorizes no agent implementation.

## CI-06 embedding-input coverage

Development is paused pending the owner's Linux session. Resume with the
[technical evidence and Linux handoff](/DOCS/notes/2026-11-11-ci01-ci06-technical-evidence-and-linux-handoff.md):
read-only runtime inventory and evidence preservation precede any separately
authorized cleanup, deployment or re-ingestion. The
[two-day retrospective](/DOCS/notes/2026-11-11-two-day-engineering-review.md)
records the reasoning behind this stopping point.

[#337](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/337):
[PR #339](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/339)
merged; **not deployed** (deployment and clean re-ingestion deferred,
operator-owned). Under the legacy contract about
10–12% of artifact text reached no embedding input. Accepted
[ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) makes every stored
passage the exact model input: exact 800-character line windows for repository
artifacts, fitted units for uploads, `truncate: false` with the model's
rejection as the final guard (a rejected passage is split, never truncated),
and incremental reuse fenced to the expected prior generation. The
[independent review](/DOCS/audit/2026-11-10-ci06-pr339-independent-review.md)
findings R1–R5 were reproduced and resolved; a pre-registered bounded delivery
evaluation passed (see the
[CI-06 evidence](/DOCS/test_results/2026-11-10-ci06-embedding-input-coverage-verification.md)).
Owner decision: existing indexes are rebuilt cleanly at deployment. Resume from
the [CI-06 handoff](/DOCS/notes/2026-11-10-ci06-embedding-input-contract-handoff.md).
The [final independent verification at 770e3c9](/DOCS/audit/2026-11-11-ci06-pr339-final-verification.md)
recommended acceptance and merge; the owner accepted ADR-056 on 2026-11-11 and
the PR merged after green CI on its final commit. Reporting wording is
corrected; the evaluation-cache defect remains a nonblocking follow-up (#340).
Related: #313 (rest of CI-03), #338 (uploaded Markdown/Docling section path
fails on `main`).

## CI-01 graph snapshot consistency

[#335](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/335):
implementation delivered through
[PR #336](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/336)
on `fix/ci01-generation-bound-graph-export`. The owner authorized publication,
remote CI verification, diff review and merge; the PR records the final CI and
merge state. Not deployed. The approved
[contract](/specs/005-production-correctness/contracts/repository-graph-snapshot.md)
binds export owner/status/nodes/edges to one read-only repeatable-read snapshot,
identifies the generation, fences expected generations and validates cache loads.
Direct TRACE/IMPACT exposes snapshot identity and separates unavailable from absent.
Existing whole-request RAG/evidence fences remain in place.

Real PostgreSQL concurrent rebuild/delete/completion/cleanup and HTTP client/cache
verification are recorded in the
[CI-01 evidence](/DOCS/test_results/2026-11-10-ci01-graph-snapshot-verification.md).
Repository-wide Pyright still has existing failures; local focused checks and
the baseline comparison are disclosed there. No staged publication, historical
graph API, ready zero-node publication, vector-filter change or quality claim.

## Phase 6 tooling debt

The [December 22 Pyright measurements](/DOCS/test_results/2026-12-22-pyright-baseline.md) explain
why local Python commits can fail despite green CI. The [baseline investigation
#567](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/567)
is deferred alongside [local and CI enforcement #520](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/520).
The hook and dependencies are unchanged.

## README maintenance and validation records

The [README accuracy policy](/DOCS/standards/readme-accuracy.md) is formalized and
the [PR template](/.github/pull_request_template.md) includes applicable product,
validation, setup and license checks. The README now describes the bounded
evidence API, separates supported formats from demonstrated reliability, and
states current behavior-grounding and document-corpus isolation limits.
Historical benchmark narrative is retained here and in its source reports.

The README and `LICENSE` already agreed on Apache License 2.0. The five service
Dockerfiles incorrectly declared MIT in OCI image labels; their source labels
are corrected to `Apache-2.0`. Existing deployed images were not rebuilt or
relabeled by this maintenance change. Third-party licenses are unchanged.

Historical measurements, not current accuracy/performance guarantees:

- The [August ten-question baseline](/DOCS/test_results/2026-08-27-wp-q0-rag-quality-baseline.md)
  used five code and five document questions: expected evidence in 7/10 top-five
  vector results versus 9/10 after graph expansion, and a recorded 9/10 answer
  pass rate. Expansion increases the candidate pool; this is not an equal-sized
  final-result comparison or independent generalization evidence.
- The [September eight-question passage comparison](/DOCS/test_results/2026-09-18-wp-r4-quality-evaluation.md)
  found at least partial expected-substring matches in 5/8 improved-delivery
  answers versus 3/8 legacy answers. Full matches were 3/8 in both. This is a
  different question set, not a longitudinal accuracy trend.
- The [synthetic component benchmark](/DOCS/test_results/Phase-1-Exit-Report.md)
  used 2,000 files, 56,000 artifacts and 104,000 relationships: extraction/graph
  construction 42.7 s, persistence 25.7 s, chunking 54,000 artifacts 1.2 s,
  filtered vector search at k=10 61.7 ms p95. Historical CPU Ollama embedding
  throughput was about 2.2 chunks/second. These component measurements do not
  establish current end-to-end latency, practical CPU-only operation or
  million-artifact scale.

## Language / codebase graph support

- **Python** — tree-sitter-based extraction, the production default
  since WP-L5 (issue #134, [PR #135](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/135)).
  The legacy stdlib-`ast` extractor is retained as an automatic + manual
  rollback path (`PYTHON_TREESITTER_ENABLED` /
  `PYTHON_TREESITTER_AUTO_FALLBACK` env vars); see the WP-L5 section of
  [`DOCS/audit/03-Multi-Language-Graph-Plan.md`](/DOCS/audit/03-Multi-Language-Graph-Plan.md)
  for the rollback mechanism and parity evidence. Since #311 (PR #312,
  2026-11-08) both Python extractors store a decorated function or class
  with its decorator lines (the stored text starts at the first `@`);
  `span`/`lineno` still describe the `def`/`class` line (open question
  #314), and previously ingested repositories keep their old text until a
  `force_full_rebuild=true` re-ingest (reuse-identity gap, #313).
- **TypeScript / JavaScript** — tree-sitter-based extraction, shipped
  (WP-L2, issue #83).
- **Rust** — tree-sitter-based extraction, shipped (WP-L3, issue #130,
  [PR #131](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/131)).
- **Java** — tree-sitter-based extraction, shipped (WP-L4, issue #132,
  [PR #133](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/133)).
- **Retrieval `language` filter** on graph-aware queries — shipped
  (WP-L6a, issue #85), pulled forward ahead of WP-L3/L4 to validate
  WP-L2 against a real mixed-language repo.

## RAG quality

**Inference side (2026-11-12, #344/#345):** provider-request capture (#344,
PR #346) is deployed and off by default. The #345 Step 0 capture showed
production running Qwen3:4b at an **effective `num_ctx` of 4,096** through
LiteLLM 1.109.1's `ollama/` route (flattened prompt, `options: {}`). A
[10-generation pilot](/DOCS/test_results/2026-11-12-345-inference-pilot.md)
found the following. With reviewed implementation evidence, the model
produced a correct `/v1/rag` execution trace in 4/4 runs. With the evidence
production retrieved, it correctly declined in 6/6 runs. So the failing
query is an **evidence-selection failure (#342), not a model-capability
failure**. The correct evidence (17 KB, 3,959 prompt tokens) does not fit
today's 4 KB evidence budget or the 4K context. At 8K the context overflows
silently with `done_reason: stop`; 16K fits, using 4.75 GiB of VRAM.
[Round 2](/DOCS/test_results/2026-11-12-345-round2.md), at 16K, found the
following. Distracting documentation did not stop the trace. The `ollama/`
and `ollama_chat/` adapters showed no demonstrable difference. The omitted
`/api/embed` step is inconsistent salience, not missing evidence. Seeded runs
are not reproducible across sessions, probably because of the prompt-cache
state. [Round 3](/DOCS/test_results/2026-11-12-345-round3-repro-and-retrieval.md) confirmed in a controlled test that the same
request gives byte-identical output only when the cache state is the same.
It also found that the Step 0 retrieval pool contains no implementation code
at all: 38 Markdown chunks. The implementation witnesses rank 676 to beyond
2,000 by vector similarity, and graph expansion added nothing. That is a
#342 ranking failure, which a larger #194 budget alone cannot fix.
Overflow diagnostics are tracked separately in #349. No production
default has changed, and no tuning has been proposed. Further runs need
authorization, and the
[draft protocol](/DOCS/evaluations/2026-11-12-inference-baseline-protocol.md)
is not frozen. Resume from the
[inference-side handoff](/DOCS/notes/20261112-inference-baseline-and-provider-capture-handoff.md).

**Retrieval side (2026-11-12, #342/#354):**

- **Discovery.** The read-only
  [A/B/C discovery diagnostic](/DOCS/test_results/2026-11-12-342-abc-discovery-diagnostic.md)
  (#353, #355) found the following on the Step 0 question:
  - vector and identifier search find 0 of 11 implementation functions in the
    top 20;
  - source full-text, with a broad OR over the question's terms, finds at best
    2 of 11, and only with a path-role filter plus fusion;
  - the route named in the question anchors correctly, but the graph trace
    stopped at hop 2.
- **Cause.** Service-local `src.` imports were never resolved: 1,245 CALL edges
  stayed placeholders. #354 fixes this at ingestion (PR #356, merged
  2026-11-12; ADR-032 amendment: nearest project-root marker; the
  repository-root reading always wins). #354 stays open until the
  re-ingestion check.
- **Validation.** On a disposable `8e06335` corpus,
  [validation](/DOCS/test_results/2026-11-12-354-import-resolution-validation.md)
  shows 1,245 placeholders fall to 18, with no real node ID changed, no real
  edge lost, and 36 of 36 sampled edges verified against source.
- **Re-ingested and re-measured (2026-11-13).** The owner deployed #354 and
  incrementally re-ingested the self-repo (generation `8cbedbb9`, commit
  `9f039c4`). The [trace rerun](/DOCS/test_results/2026-11-13-342-post-354-trace-rerun.md)
  shows `rag_endpoint → run_rag` is now an exact edge, and the trace from
  `POST /v1/rag` reaches 7 of 13 chain nodes (1 before). The live graph matches
  an in-memory fix-on build at the same commit exactly.
- **Remaining gaps, outside #354:** functions passed to `asyncio.to_thread`,
  abstract dispatch, route-level HTTP, and the 300-node trace cap.
- **#359 C7 results (2026-11-14).** The frozen protocol ran on three routes
  that Codex sealed independently
  ([results](/DOCS/test_results/2026-11-14-359-C7-evidence-selection-results.md)):
  - 3 attempted, 2 evaluable, and 0 pass end to end in any arm or budget;
  - the primary arm G2 fails at 4 KB and at 16 KB;
  - the minimum evidence for both evaluable routes exceeds 4 KB, so the 4 KB
    budget cannot hold these traces;
  - at 16 KB, the main loss is discovery across service hops;
  - `GET /v1/models` is ambiguous across two services;
  - a nested-function indexing gap is recorded separately.

  These are protocol-valid development diagnostics. The C3 scanner returned
  exit code 4 on four generic terms, and the owner ruled them false positives
  on #359. The held-out `mealie` run is still required.
- **#359 held-out `mealie` results (2026-11-14).** The same frozen strategy
  ran on three Codex-sealed routes in `mealie` @ `1624c22` (generation
  `611fce96`)
  ([results](/DOCS/test_results/2026-11-14-359-H-mealie-held-out-results.md)):
  - E2E: 0/3. Stage RI resolved no route (2 `unresolved_route` from router
    prefixes, 1 `no_route_node`);
  - ORACLE-ENTRY: 0/48 cells, identical in G0–G3, both units and both
    budgets;
  - every loss is not discovered, and none is a budget cut. Discovery stops
    at the entry handler, whose onward calls are stored as external symbols;
  - 57/57 witnesses are indexed and source-valid.

  **The frozen strategy does not generalize to this repository.** The C3
  scanner returned exit code 4 on four generic terms, and the owner
  manually adjudicated them as false positives on #359. The scope is three
  questions in one repository, two of which share helpers.
- **#359 primary development case (2026-11-14).** `POST /v1/rag`, a
  previously studied development case and not validation
  ([results](/DOCS/test_results/2026-11-14-359-primary-development-case-results.md)):
  - RI resolves the correct handler, and discovery reaches 94 functions;
  - every cell fails. G2 supports 2–4 of 12 core relationships, and G3 up
    to 5/12;
  - 7 core relationships are not discovered (dispatch into the embedder, the
    far side of the HTTP hop), and 1 is cut by budget, which `run_rag`
    consumes;
  - A0 (today's path) delivers documentation: 0/12.
- **#359 final report and recommendation (2026-11-14,
  [report](/DOCS/test_results/2026-11-14-359-final-report-and-recommendation.md)).**
  - No traversal strategy or budget increase has demonstrated
    generalization.
  - Proposed, not implemented or authorized: report route-identification
    status and execution-chain completeness explicitly at query time.
  - That proposal is kept separate from the architectural work on route
    composition and call-target resolution.
- **Next:** the owner decides on the recommendation. Ranking, budget and
  generation changes are not authorized.
- Resume from the
  [retrieval-side handoff](/DOCS/notes/20261112-code-intelligence-342-354-handoff.md).

**Decision, 2026-10-14:** the
[code-evidence experiment protocol](/DOCS/evaluations/2026-10-14-code-evidence-experiment-decisions.md)
is agreed for experiment design, baseline capture and local prototypes only.
Direct PostgreSQL inspection is complete for the three inspected LightRAG
functions; the [forensic report](/DOCS/test_results/2026-10-13-lightrag-implementation-forensics.md)
confirms stored implementation coverage and evidence-selection/delivery losses.
The [E1 manifest](/DOCS/evaluations/code-evidence-e1/README.md) now freezes six
cases across two diagnostic repositories. The
[completed baseline](/DOCS/test_results/2026-10-14-code-evidence-e1-results.md)
records all six actual generation requests: targets discovered 6/6, selected
5/6, present in final context 3/6; operations covered 6/26 and dependency
expressions 6/20. All contexts fit 4096 bytes and none passes the complete
evidence/answer gate. Local prototype definitions are prepared, but the first
unchanged control timed out downloading LightRAG's full graph before any
selector arm ran. Prototype quality and full semantic efficiency remain
unverified; no production candidate is proposed.
The [4096-byte feasibility oracle](/DOCS/test_results/2026-10-21-e1-4096-byte-evidence-feasibility.md)
(#264/#265, offline, knows the frozen witnesses, so a bound and not a selector
result) shows the cap is not the binding constraint: exact witness statements
fit in all six cases (0.7-2.0 KB). Cheapest whole stored chunks fit in 5/6 (F3
needs 7,397 B; L1/L2 have 129 B slack). The passage-only contract's contiguous
windows are infeasible in 4/6 even with an oracle, and stored chunks are not
source-faithful (stripped indentation, normalized blank lines). The open
problem is evidence granularity; statement-level delivery versus a bounded
multi-step workflow is undecided and unimplemented.
The [structural-context oracle](/DOCS/test_results/2026-10-28-e1-structural-context-feasibility.md)
(#276, offline, oracle-selected evidence) adds the enclosing signature and
branch/loop/`try` headers to each witness statement, with explicit omission
markers and verbatim source lines only. That fits 4096 bytes in all six cases
(L1/L2 with 170 bytes of slack, so marginally), but adding the local definitions
the statements read exceeds the cap in three of six (L1, L2, F3). Signatures are
the largest structural cost (up to 27% of a case). Whether a selector can find
this evidence without knowing the witnesses is untested.
The #276 [statement-level delivery contract](/DOCS/evaluations/code-evidence-e1/statement-level-contract.md)
(delivered-block format, required structure rules R1-R7, selector boundary,
scoring, fallback behaviour, and the ADR-054 held-out plan) and
[ADR-055](/DOCS/adr/ADR-055-node-text-read-endpoint.md) (a bounded,
generation-fenced node-text endpoint, since no current API returns a node's
source) are **accepted, and the contract frozen, as of 2026-10-28** (checksum
recorded; nothing is implemented). Still open at that point: the held-out repositories
and cases were not yet chosen or written (done since, below), and the experiment stayed
blocked on a trustworthy control replay (#270). The GO pass rate is fixed by the frozen
[addendum](/DOCS/evaluations/code-evidence-e1/statement-level-contract-addendum-go-rate.md)
(2026-10-28, checksum recorded): on 12 held-out cases over 3 repositories, GO needs
at least 10 passing the delivery gate, at least 5 wins over the unchanged control, at
least 3 of 4 per repository and no regressions; answer correctness does not decide it,
and GO only permits designing a larger independent evaluation. The held-out
[stratification and selection declaration](/DOCS/evaluations/code-evidence-held-out/stratification.md)
(#281) is frozen before any repository is chosen (quotas, a deterministic first-qualifying
selection rule, validity-only exclusions, the owner as independent second reviewer);
the held-out repositories are now selected by that rule (pypa/hatch, pallets/werkzeug,
pdfminer/pdfminer.six; see the
[selection record](/DOCS/evaluations/code-evidence-held-out/selection-record.md)), and the 12 held-out
cases are written, independently reviewed by the owner and **frozen on 2026-10-28**
([README](/DOCS/evaluations/code-evidence-held-out/README.md); checksum recorded).
**All three held-out corpora are now ingested, certified and pinned (2026-11-08):** the
[held-out corpus pin](/DOCS/evaluations/code-evidence-held-out/held-out-corpus-pin.json)
(#315, PR #316) records, per repository, the `ready` generation, the frozen commit
(werkzeug: the verified snapshot, #305), node and chunk counts, and that all 17 frozen
function texts hash to the manifest; each fact is marked measured, fetched, inferred,
reported or unverified. Not established: the embedder digest used at ingestion (only the
current host digest, equal to the contract, is recorded) and the deployed runtime SHA at
ingestion time. The pre-registration is merged (PR #304). Getting there found and fixed
a Python extractor defect (below, #311). See the
[work record](/DOCS/notes/20261108-e1-held-out-corpus-certification-and-decorator-fix.md).
**The frozen control has run (2026-11-08):** the control harness (#317, PR #320) replayed the 12
cases twice, 24/24 executions, 12/12 final-context hashes reproduced; the primary function was in
the candidate pool in 10/12 and delivered in 7/12 (primary presence only, not the S3-S6 delivery
gate, which is unscored). Recorded in the
[control baseline](/DOCS/test_results/2026-11-08-e1-held-out-control-baseline.md) (#321, PR #322).
The named-symbol-first mechanism specification is frozen
([spec](/DOCS/evaluations/code-evidence-held-out/mechanism-spec-named-symbol-first.md), #323,
PR #324); **the candidate is not implemented and has not been run**. Named-symbol-first (#275)
and statement-level delivery (#276) are treated as separate experiments and the GO criteria are
not changed. Resume from the [E1 handoff note](/DOCS/notes/20261108-e1-control-baseline-and-candidate-handoff.md).
Separately, the E1 development cases F1-F3 lost their pinned generation to a re-ingest on
2026-10-28 and the corpus now holds answer-bearing documents; the owner decided to exclude
such documents from ingestion (#291) and to run F1-F3 on a clean corpus rebuilt from commit
`109f12d8` (#292) — see the
[decision note](/DOCS/notes/20261028-e1-dev-corpus-and-exclusion-decision.md). The clean corpus
was ingested 2026-10-31 and recorded in
[dev-corpus-pin.json](/DOCS/evaluations/code-evidence-e1/dev-corpus-pin.json) (commit
`109f12d8`, 10,293 nodes, function hashes match; embedder digest matches the contract (inferred); one
path-pattern match unexplained; awaiting owner approval). No F1-F3 run happens before that approval and a trustworthy control (#270).
Measure discovery, evidence delivery and answer faithfulness separately, keep
the 4096-byte cap fixed, and combine only independently successful mechanisms.
No retrieval-policy merge or production deployment is authorized. #254 remains
parked with its candidate unmerged; C1 stays separate and #243 stays untouched.

WP-R4/#167 on `fix/wp-r4-evidence-delivery` (commit `cbb84d7`): passage
selection, final-context provenance and generation-scoped retrieval are
implemented and code-reviewed clean against ADR-052, with full local
mechanics coverage. The frozen 8-question quality-evaluation gate
completed 2026-09-18 against the Tailscale production Ollama with a net
positive result (WP-R4 beat legacy 5/8 vs. 3/8; the one case WP-R4
scored worse was root-caused to intended, documented budget-strictness
behavior, not a defect) — see
[mechanics](/DOCS/test_results/2026-09-17-wp-r4-evidence-delivery.md) and
[quality evaluation](/DOCS/test_results/2026-09-18-wp-r4-quality-evaluation.md).
No production/deployment validation is claimed (separate #171 gate).

- The WP-Q0 baseline (issue #49; full evidence in
  [`DOCS/test_results/2026-08-27-wp-q0-rag-quality-baseline.md`](/DOCS/test_results/2026-08-27-wp-q0-rag-quality-baseline.md))
  measured 70%→90% Recall@5 from graph expansion over raw vector search
  alone.
- Follow-up retrieval-quality fixes and a second evaluation round
  (issues #64, #65, #79, #89, #91) are tracked in that same test-results
  doc and
  [`DOCS/test_results/2026-09-03-rag-retrieval-quality-linux-tailscale-baseline.md`](/DOCS/test_results/2026-09-03-rag-retrieval-quality-linux-tailscale-baseline.md).
  #91 (same-relation-type candidate overload) remains open.
- **Doc-type-aware seed tie-break** (issue #142, fix for #141): a
  self-ingested Markdown eval doc's near-verbatim question text could
  outrank the real implementation it discussed badly enough to exclude
  it from the seed search's `top_k` entirely. Fix is merged, flag-gated
  off by default (`DOC_TYPE_TIE_BREAK_ENABLED`) — live re-verification
  on 2026-09-15 found the original repro no longer reproduces post
  corpus drift, so this stays `investigate`, not `validated`; see
  [`DOCS/test_results/2026-09-14-doc-type-tie-break-issue-141.md`](/DOCS/test_results/2026-09-14-doc-type-tie-break-issue-141.md).
- **HNSW post-filter under-recall** (issue #150): a `repo_id`-filtered
  vector search could silently return far fewer rows than requested
  (confirmed capped at ~28 regardless of `LIMIT`, once the shared
  multi-repo `vector_chunks` index made the filter selective enough).
  Fixed via pgvector iterative index scans
  (`hnsw.iterative_scan=relaxed_order` + `max_scan_tuples=20000`),
  restoring full recall at ~17-24ms — see
  [`DOCS/test_results/2026-09-15-hnsw-iterative-scan-issue-150.md`](/DOCS/test_results/2026-09-15-hnsw-iterative-scan-issue-150.md).
- **Optional cross-encoder reranker** (WP-S8, issue #152): implemented,
  flag-gated off by default (`RERANK_ENABLED`), request-overridable
  (`RAGQuery.rerank`/`SimpleRAGQuery.rerank`) for A/B comparison without
  a redeploy. Built deliberately *ahead of* the reranker decision gate's
  own evaluation requirement — see
  [`DOCS/notes/20260915-reranker-built-ahead-of-evaluation-gate-decision.md`](/DOCS/notes/20260915-reranker-built-ahead-of-evaluation-gate-decision.md)
  for why. **Plumbing exercised live; quality benefit remains unvalidated** —
  the [September 15 run](/DOCS/test_results/2026-09-15-wp-s8-rerank-evidence-survival-run.md)
  was contaminated and had insufficient clean cases. The reranker decision in
  [`DOCS/audit/09-Retrieval-Technique-Decision-Gates.md`](/DOCS/audit/09-Retrieval-Technique-Decision-Gates.md)
  stays `deferred/NO-GO` as a *default* pending clean, pinned, matched-budget
  comparisons accounting for issue #150's recall fix.

## Repository-overview answer quality (#240)

The [per-request controls follow-up](/DOCS/notes/20261010-issue240-per-request-overview-controls.md)
was merged via [PR #246](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/246)
and is deployed at `f344bd58`. It adds explicit Gradio query mode and
request-local feature overrides while retaining the current API defaults when
overrides are omitted. The [production matched frozen comparison](/DOCS/test_results/2026-10-10-issue-240-per-request-controls-production-verification.md)
passed 11/11 with claim selection and structured answers on, canonical
selection off, against ready generation `854e8484`; the same-generation
flag-off baseline passed 2/11. Gradio serves the controls with default-off
values. ORIENT reports a parsing gap for `docker-compose.prod.yml` because
of its `!override` tag, so structured Compose evidence in this run covers
`docker-compose.yml` and `docker-compose.test.yml` only. Parsing and
effective-configuration coverage are tracked separately in
[issue #251](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/251).

**Merged to `main` via [PR #244](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/244)
on measured self-repository evidence; the frozen answer/source gate passed
11/11.** The merged implementation has an opt-in HTTP
structured-answer path for Q1-Q4. Ingestion captures a credential-stripped
Compose relationship snapshot with source-byte hashes in the ready
generation; a generation-matched read endpoint serves it. The orchestrator
validates typed ORIENT/graph/Compose facts and renders Q2-Q4 without asking
the model to restate them. Unrelated queries retain the existing retrieval
and generation path; the new flag defaults off.

The Q1 follow-up renders all required inventory facets directly from
generation-matched ORIENT data, including the full language and manifest lists
and recorded gaps. It passed the new-generation frozen HTTP comparison.

The exact-source preservation correction orders explicitly named,
already retrieved source passages before the final context-byte budget pass
when repository-overview claim selection is enabled. It does not change
retrieval, chunk caps, source policy, or the budget. Read-only local replays
against the same pinned generation, `top_k=10`, `rerank=false`, and
`ollama/Qwen3:4b` put the C2 fixture README and C3 exact method into the
final manifest and citations; both answers satisfied their requested facts.
Focused tests confirm the frozen Q1-Q4 query strings leave context ordering
unchanged.

The [C1 correction and full frozen rerun](/DOCS/test_results/2026-10-10-issue-240-c1-fix-frozen-verification.md)
identify answer synthesis as the historical-label loss stage. A bounded,
answer-side qualification now labels one unambiguously requested dated note
only when that note survived final context and its own retrieved text calls
the incident historical. The focused C1 repeat and the complete 11-case
candidate HTTP pass on ready generation
`efd94377-679d-494d-84af-53b00c83f487` passed. Q1-Q4 were unchanged;
Q5-Q7 and C2/C3 retained their required sources and correct answers. This
C1 correction was verified with a local orchestrator against the deployed
ingestion, vector, and LLM services. The subsequent deployed runtime was
verified in the production matched comparison above.

The [October 10 matched 11-case comparison](/DOCS/test_results/2026-10-10-issue-240-new-generation-http-comparison.md)
used new ready generation `efd94377-679d-494d-84af-53b00c83f487` from
deployed ingestion runtime `1b8f4f5`, including its persisted Compose
snapshot endpoint without an adapter. Candidate Q1-Q7 and C2/C3 passed
their frozen answer/source checks. **C1 failed its historical-label check:**
the requested note survived and the answer's central fact was correct, but
the candidate omitted the explicit historical label present in the matched
baseline. That failure is superseded by the bounded correction above. The
new generation recorded repository source commit `7a805d5b`, and its Compose
byte digests differed from the October 8 adapter capture. The
[independent Compose source check](/DOCS/test_results/2026-10-10-issue-240-source-snapshot-verification.md)
has now verified both production-ingested Compose digests against exact Git
bytes at that recorded source commit. The October 8 adapter used different
bytes; source-byte equivalence between those runs is not claimed. The latest
feature branch was the tested candidate runtime, not the proven ingested
repository subject. The measured #240 gate supported the merged PR; wider
repository generalization ([issue #243](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/243))
and full source provenance (#180) remain separate work.

The [matched 11-request comparison](/DOCS/test_results/2026-10-08-issue-240-http-structured-comparison.md)
on ready generation `f873147c-a1d1-4891-bb98-972672db8e9a` (source
`7a805d5b3cee031c44fbe0d9b8048065ce8ef039`) found Q2-Q4 passing
validated structured checks. Q5 at both k values, Q6, and Q7 had the corrected
canonical purpose in final context and correct answers. Q1 remained
incomplete; C2/C3 retained baseline exact-source misses without answer
regression. The production ingestion service has not deployed the Compose
endpoint, so the read-only quality run used a source-verified evaluation
adapter for that one route. A database-backed HTTP test verified the new
handler locally. Those October 8 findings are superseded by the October 10
new-generation comparison and corrected full rerun above.

Earlier evidence remains in the [October 4 authority comparison](/DOCS/test_results/2026-10-04-issue-240-corrected-corpus-authority-comparison.md),
[typed-fact runs](/DOCS/test_results/2026-10-04-issue-240-typed-fact-experiments.md),
and [standalone structured prototype](/DOCS/test_results/2026-10-04-issue-240-structured-answer-validation.md).
The [frozen protocol](/DOCS/evaluations/2026-10-03-issue-240-frozen-overview-quality.md)
and [restart handoff](/DOCS/notes/20261003-issue-240-restart-handoff.md)
retain the earlier generation's history.

## Cross-repository live evaluation (#243)

**Prioritization decision, 2026-10-12:** #254 is deliberately deferred with its
acceptance gate still failed/open; its current research sequence is complete.
The unmerged candidate, source snapshots and failing regression gates are
preserved. C1 remains separate and #243's held-out evaluation stays untouched.
See the [deferral and architectural requirements](/DOCS/notes/2026-10-12-issue-254-deferred.md).
The immediate focus is the [D0 document-RAG baseline](/DOCS/evaluations/2026-10-12-document-rag-baseline.md):
four synthetic documents and twelve frozen development questions, covering
evidence, citations, tables, multi-passage reasoning and abstention.
No end-to-end document score is claimed; execution is currently blocked by the
Markdown upload/IR defect described below. The
[post-deployment preflight](/DOCS/test_results/2026-10-12-document-rag-post-deploy-preflight.md)
now verifies deployed/runtime and indexed source `109f12d`, ready generation
`60d5ed0a-a294-4276-890f-741d7cad5c41`, and all four frozen source-byte hashes.
Their sixteen root-document chunks have `source_type: code`, so the document
pipeline excludes them; repository re-ingestion does not fulfill document upload.
No baseline answers have been requested and no retrieval policy has been changed.

Docker is now available and an isolated local stack has been initialized.
The [first document upload fails](/DOCS/test_results/2026-10-12-document-rag-local-ingestion-blocker.md):
`MarkdownSectionExtractor` emits `ExtractionResult`, but `run_with_sections`
still iterates legacy dictionary artifacts. One upload was accepted then failed;
three uploads and all twelve answer requests remain unexecuted. A narrow
upload/IR integration repair with identity/relationship/text/terminal-status
regression coverage is the immediate blocker. No runtime fix, prompt change or
retrieval-filter workaround was applied; the local diagnostic stack is stopped
with its data retained.

The agreed **Document Intelligence Quality** workstream has separate gates:
run the twelve frozen Markdown cases, diagnose blocking defects, then evaluate
native PDFs, scanned documents and complex tables with parser/retrieval/generation
failures distinguished. Proceed afterward to a narrow read-only MCP evidence
pilot. Broader scalability follows these priorities unless an operational
regression intervenes. #254 and #243 stay deferred.

The [Python coding agent re-ingestion evaluation](/DOCS/test_results/2026-10-10-py-coding-agent-real-repo-verification.md)
uses its own ready generation and source commit, separate from the #240
frozen 11-case pass. Ingestion represented all 99 tracked Python files and
all 573 top-level classes/functions and immediate methods checked against
the pinned Git source. The graph has 3,388 nodes and 4,606 relationships.
Retrieval and answer quality did not generalize reliably: natural cross-file
questions favored historical notes or backup code over current methods, and
an explicit request for the indexed architectural diagram missed that
document. Repository Overview mode incorrectly treated code-flow questions
as structural inventory requests, removed all retrieved passages, and
answered that indexed `py_mono` files were absent. No retrieval or policy
correction has been applied for this separate evaluation.

The bounded diagnostic follow-up is
[issue #254](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/254),
which traced this to two independent, now-fixed retrieval-pipeline
defects — [issue #257](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/257)
(structural discovery: a class reached via non-DEFINES expansion never
had its own DEFINES children explored, even when the query explicitly
named one and the edge existed) and a context-allocation follow-up
(seed-first `document_order` exhausted the byte budget before an
explicitly-named, already-fetched method's chunks were ever reached).
Both are merged ([PR #258](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/258),
[PR #259](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/259))
and **production-verified** for normal-mode queries: `agent.py#Agent.run`
is now discovered, fetched, prioritized into final context, and cited
directly in the generated answer — see the
[production verification record](/DOCS/test_results/2026-10-11-issue-254-257-production-verification.md)
for the full before/after pipeline-stage table, deployed SHA, and live
response evidence.

**Not resolved by this fix, both tracked separately under #254:**
The [October 12 matched overview control comparison](/DOCS/test_results/2026-10-12-issue-254-overview-control-comparison.md)
completed 30 pinned requests. Overview questions improved from 1/8 to 8/8;
strict full-suite acceptance was 10/11 versus 2/11, with a false historical
attribution preventing an unqualified 11/11. Claim selection alone removes
the current `Agent.run` evidence for the explicit-path flow question and
produces false code-absence answers; normal and overview flag-off retain
it. The no-code-regression gate fails. The method phrasing retains evidence
in all four arms but answers still confuse `Agent.run` with `Skill.run`.
No production policy was changed. A subsequent
[local policy candidate](/DOCS/test_results/2026-10-12-issue-254-policy-candidate.md)
completed another 30 matched requests: it classifies the explicit code-flow
question as behavior, preserves current implementation and exact CLI evidence,
and retains all eight overview passes. Its answer gate still fails: R1 invents
prompt-to-tool parsing and omits result feedback, the simpler method answer
does not explain the loop, and C1 adds unsupported historical detail. The
candidate is unmerged and undeployed; 397 passing local tests do not override
that live result. The subsequent
[bounded loop-completeness diagnosis](/DOCS/test_results/2026-10-12-issue-254-loop-evidence-completeness.md)
separates missing provider/feedback passages (indexed but below the three-chunk
artifact fetch cut) from exact `main`/full CLI passages (fetched but excluded
by remaining byte capacity). It corrects the candidate report's earlier
chunk-count attribution for `main`. File-level startup and CLI handoffs do
reach the generation payload, while the full current agent loop does not;
the new answer also misattributes delivered agent dispatch to the LLM. C1's
unsupported historical detail remains an independent grounding defect. No
classification, prompt, retrieval setting, budget or production change was
made during this diagnosis. The subsequent
[fixed-cap complete-evidence experiment](/DOCS/test_results/2026-10-12-issue-254-complete-evidence-experiment.md)
fits all five requested normal-flow transition witnesses in 4024 of 4096
evidence bytes, using verbatim pinned source excerpts. Six matched generation
calls preserve question, model, prompt template and policy envelope. Input-memory
and result-feedback explanation each improve from 0/3 to 3/3, but full factual
and actor-attribution acceptance remains 0/3 due to omissions and residual errors.
The manual oracle omits some state dependencies, including constructor system-memory
initialization, so it does not isolate all remaining failures as model-only.
No production policy or budget change was made; #243 remains deferred.
The [separate automatic-coverage and grounding investigations](/DOCS/test_results/2026-10-12-issue-254-separated-investigations.md)
also fail their bounded gates. An offline query-seeded Python AST selector fits
3952 bytes but omits feedback/startup and loses branch relationships. Six
frozen-evidence generation calls test an explicit answer contract: factual
obligations score 7/15 control versus 4/15 treatment, actor attribution 9/15
versus 8/15, and full-loop acceptance 0/3 in both. This contract gives no
demonstrated grounding improvement; initializer dependencies remain unresolved.
The candidate remains unchanged, unmerged and undeployed; C1 stays separate
and #243 remains deferred.
The original deployed/local seed-set discrepancy
from the earlier diagnostic checkpoint also remains an unresolved
diagnostic observation (embedding model, code path, and ANN determinism
were each individually ruled out as causes; the remaining candidate,
incremental-generation retag-timing drift, was never proven). These
repositories remain development/diagnostic data under
[ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md).

## Incremental ingestion & snapshot lineage

Issue #196 (WP-S6, spec `specs/006-incremental-ingestion-lineage/`):
re-ingesting a repository re-parses/re-resolves the whole graph every
time (ADR-036's deterministic-rebuild guarantee, unchanged), but skips
re-chunking/re-embedding files whose content hash is unchanged from the
prior generation, and records queryable per-generation snapshot
lineage. All three user stories (US1 fast reuse, US2 lineage query,
US3 delete correctness) plus the cross-cutting equivalence proof are
merged to main:

- **US1 (fast re-ingestion) + Foundational persistence** — PR #212
  (Phases 1-3): `persist_graph` upsert-by-`(repo_id, canonical_id)`
  keeps a surviving node's `document_id` stable across generations
  (R1), full repo-scoped relationship replace every generation (R2,
  reused-but-unchanged nodes' stale edges don't survive on node-reuse
  alone), and a content-hash-based `snapshot_diff` classifier gates
  which files skip re-embedding (FR-006, all-or-nothing on a chunking/
  embedding config-version match).
- **US2 (lineage queryable)** — PR #213 (Phase 4): `GET /v1/repos/
  {repo_id}/generation` extended with `commit_sha`, `ingested_at`,
  `parent_generation_id`, `is_incremental` (`contracts/repo-generation-
  lineage.md`), populated only when `generation_status == "ready"` (the
  contract originally said the literal string `"completed"` — that
  value never comes out of `db_utils.generation_status()`'s actual
  ADR-051 vocabulary; corrected in the contract, quickstart, and source
  comments alongside Phase 5/6 work, no runtime behavior change).
- **US3 (deletions never orphaned) + equivalence proof** — Phase 5/6:
  a deleted file's file-level *and* symbol-level canonical IDs leave no
  `document_nodes`/`document_relationships`/`vector_chunks` rows behind,
  and an unrelated unchanged caller's edge to a symbol the deleted file
  used to define re-resolves to `EXTERNAL_SYMBOL:` on the next
  generation, not stale graph state (`test_incremental_deletes.py`).
  The FR-012/SC-002 acceptance bar — incremental ingestion's end state
  equals a clean full rebuild's end state for the same target commit —
  is proven automatically (`test_incremental_equivalence.py`):
  equivalent `(canonical_id, relation_type)` edge sets and
  `(canonical_id, chunk_index, chunk_text)` vector tuples between a
  baseline full ingest and a full-then-incremental ingest reaching the
  same target state via a scripted add/change/delete edit. 15/15 tests
  green against real Postgres + a real `vector_store_service` process.
  Merged to `main` via [PR #214](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/214),
  CI green. Issue #196 closed 2026-09-19 (manually — the PR body had no
  auto-close keyword).
- **#180** (ingestion source-revision provenance) is *not* closed by
  #196 — verified against its acceptance criteria rather than assumed
  subsumed (spec.md's explicit instruction): #196 satisfies only
  "resolved SHA queryable"; pinned-ref admission/rejection, dirty-
  `local_path` disclosure, and an exposed config fingerprint remain
  open, see [issue #180 comment](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/180#issuecomment-5735599046).
- SC-001 (a ~2,000-file fixture, 1 file changed, re-ingest completes
  under 30s) has local evidence (`test_incremental_performance.py`,
  opt-in `slow` marker) but no production-scale/Linux validation —
  same disclosed gap pattern as the WP-R* production-correctness track
  below.

## Repository intelligence (ORIENT)

Issue #197 (blue-star tranche, priority 2/13, named by the
[2026-09-07 repository-intelligence audit](/DOCS/audit/2026-09-07-repository-intelligence-architecture-audit.md)
as the strongest fix for "semantic top-k can't reliably answer 'what is
this repository'" questions): an MVP deterministic repository-structure
inventory, merged to `main` via [PR #215](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/215)
(stacked on #196's branch, since it keys facts by `(repo_id, generation)`
using #196's `ingestion_id`/`commit_sha`; retargeted to `main` and
re-verified green after #214 merged). Issue closed automatically.

- **`ingestion_service/src/core/codebase/structural_inventory.py`** —
  pure, deterministic walk/classify/find pipeline: per-language file
  counts, manifest presence (`pyproject.toml`/`package.json`/
  `Cargo.toml`/`pom.xml`/`requirements.txt`), Docker Compose service
  declarations (dockerfile path, container name, best-effort `command:`
  entry point), heuristic test/docs directory locations, and an explicit
  gap/unknown list (unparseable Compose YAML, unresolvable entry points)
  — no LLM call anywhere in the ingestion-time path.
- **`IngestionRequest.structural_summary`** (migration
  `20260919_orient_inventory`) — a generation-aggregate JSON blob,
  computed once per ingestion and read directly by the query endpoint;
  same generation always returns the same JSON. Inventory-only
  `FILE`/`MANIFEST`/`SERVICE` graph nodes are also persisted (for future
  TRACE/IMPACT traversal), built inside `_build_and_persist_graph` and
  merged into the single `persist_graph()` call — `persist_graph` deletes
  any `canonical_id` absent from the node set it's given, so a second,
  separate call would have silently deleted the symbol graph's own
  nodes. A hard canonical-ID collision rule (a `FILE`/`MANIFEST` node is
  only emitted for a path not already indexed by the symbol graph)
  guarantees no duplicate `MODULE`/`MARKDOWN_MODULE` identity.
- **`GET /v1/repos/{repo_id}/orient`** — 404 with no completed
  generation, 409 when a generation predates this feature
  (`structural_summary IS NULL`) rather than serving an empty/wrong
  inventory.
- Verified two ways: 4 integration tests against real Postgres
  (404/409/deterministic-response/re-ingestion-supersedes-prior-
  generation), and `build_structural_inventory()` run directly against
  this repository's own checkout — correctly found all 6
  `docker-compose.yml` services with real dockerfile paths/container
  names, all 5 `pyproject.toml` manifests, and recorded
  `docker-compose.prod.yml`'s unparseable `!override` YAML tag as an
  explicit `compose_parse` gap instead of crashing. No live two-service
  HTTP round trip (a running `rag_orchestrator` actually calling a
  running `ingestion_service`) or production deployment is claimed.
- **Not yet done, deliberately deferred out of #197's scope**: ORIENT is
  not reachable from `rag_orchestrator`'s query path — `run_rag()` has no
  mode concept today and every existing seam only activates after vector
  search has already run. Tracked as fast-follow
  [issue #216](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/216).
  TRACE/IMPACT (#3) and a general agentic investigator (#12) remain
  separately scoped, not started.

## Evidence sufficiency (#200, Stage A in progress)

Per the [Phase 6 handoff](/DOCS/proposals/2026-09-19-phase-6-sufficiency-authority-handoff.md),
#200 (bounded evidence-sufficiency) is implemented before #199
(authority/subject/provenance) as a mechanical-only first pass, with
authority-aware sufficiency deferred to a Stage C follow-up once #199
exists. See [spec 007](/specs/007-bounded-evidence-sufficiency/spec.md).

- **Slices A0 (spec) and A1 (pure assessor) done**:
  `rag_orchestrator/src/retrieval/evidence_sufficiency.py` classifies
  ORIENT facet, TRACE start/target, and IMPACT start/candidate-set
  obligations as `satisfied`/`missing`/`unknown` from already-computed
  results — pure functions, no I/O, no retry, not wired into any request
  path yet. `trace_impact.py`'s `TraceResult` gained a `depth_limited`
  field (distinct from the existing node-count `truncated`) so a target
  cut off by the depth cap is distinguishable from one genuinely absent
  from a fully-explored frontier. 20 new unit tests
  (`tests/test_evidence_sufficiency.py`), plus 2 more in
  `tests/test_trace_impact.py` for `depth_limited`; full `-m unit` suite
  and `ruff`/`pyright` clean.
- **Slice A2 (bounded repair + generation fence) done**:
  `rag_orchestrator/src/retrieval/evidence_workflow.py` adds the pure
  one-repair control loop (`run_orient_workflow`/`run_trace_workflow`/
  `run_impact_workflow`) — TRACE is the only mode with an obligation-
  driven repair in Stage A (extend a depth-limited frontier to the
  server ceiling, at most once); ORIENT has no repair capability yet and
  reports gaps honestly; IMPACT's candidate-set obligation is always
  satisfied so nothing there ever needs repair.
  `rag_orchestrator/src/core/evidence_service.py` adds the I/O adapters
  (`run_orient_evidence`/`run_trace_evidence`/`run_impact_evidence`),
  each reusing `service.py`'s `_query_generation`/`_verify_generation`
  ready-generation pattern (ADR-052) around the work, plus a new
  `get_cached_graph_with_generation` in `codebase_utils.py` so a TRACE/
  IMPACT fence has a generation to check against (the plain
  `get_cached_graph` never exposed one). ORIENT's response is also
  cross-checked against the resolved generation before use, since
  ingestion_service's ORIENT payload carries its own `ingestion_id`.
  21 new unit tests (`tests/test_evidence_workflow.py`,
  `tests/test_evidence_service.py`); full `-m unit` suite (249 passed)
  and `ruff`/`pyright` clean.
- **Slice A3 (API surface) done**: `POST /v1/repos/{repo_id}/evidence`
  (`rag_orchestrator/src/api/v1/routes.py`), body `{mode: orient|trace|
  impact, start?, relation_types?, direction?, max_depth?,
  required_facets?, required_target?}`. Structured evidence response
  only — no generation, no explanation (that's A4). Per-mode input
  validation (400 on unsupported field combinations or an out-of-ceiling
  `max_depth`); a missing/ambiguous start or an unmet obligation is a
  normal 200 result (`status="partial"`/`"needs_clarification"` in the
  body), never an HTTP error — only infra/lifecycle failures (repo not
  ready, generation changed mid-request) raise. Existing `/orient`,
  `/trace`, `/impact` GET endpoints are untouched single-pass
  primitives. 10 new route-level tests (`tests/test_evidence_endpoint.py`);
  full `-m unit` suite (259 passed) and `ruff`/`pyright` clean.
- **Slice A4 (optional explanation generation) done**: an optional
  `explanation_query` (plus passthrough `provider`/`model`) on the
  request triggers exactly one `/generate` call, made only after the
  workflow's final, generation-verified assessment is in hand — never
  mid-repair, never more than once. The prompt context is a
  deterministic rendering of the finalized `EvidenceAssessment` itself
  (obligations, evidence identities/kinds/relations, reason codes) —
  the same structural facts the response already reports, not raw
  source text (that remains `/v1/rag`'s job). `status="needs_
  clarification"` or zero evidence items skips generation entirely with
  an explicit `skipped_reason`, rather than asking the model to explain
  nothing. Existing `model_used`/`model_alias`/`fallback_from`
  observability survives into the response's `explanation` object.
  9 new tests (`test_evidence_service.py`, `test_evidence_endpoint.py`);
  full `-m unit` suite (264 passed) and `ruff`/`pyright` clean.
- **Slice A5 (live verification) — reduced-scope pass done, full gate
  still open**: ran `POST /v1/repos/{repo_id}/evidence` live over HTTP
  against a real local docker-compose stack and a freshly-ingested
  corpus (`shared/`, 67 nodes — this repo's own full ~5,100-node graph
  was impractical to embed locally in this pass, ~4.5h at measured
  throughput). 11 cases across ORIENT/TRACE/IMPACT, the bounded repair
  (observed firing for real: depth-1 request → `unknown` → repaired to
  the server ceiling → target found), the A4 explanation phase (one
  real `/generate` call, grounded answer), and input validation all
  passed. **Same day, the owner deployed `main` @ `292cc89` (through
  PR #230) to the Tailscale production instance and ingested this
  repository's full checkout there** (`repo_id=f7641840-...`,
  645 files, 8881 nodes) — 5 more live cases were run against that real,
  full-scale corpus over the actual production HTTP surface, all
  passing, including a genuinely ambiguous bare-name TRACE result and a
  real `/generate` explanation citing exactly the correct external-gap
  symbols. See
  [test results](/DOCS/test_results/2026-09-19-stage-a5-evidence-sufficiency-live-verification.md)
  for both passes' full case tables and — importantly — what neither
  establishes: the handoff's full frozen 12-16 case, two-repository,
  false-sufficient-rate release gate was still not run (INCONCLUSIVE,
  not claimed passed) — production now holds one of the two required
  corpora at full scale, which is a head start on that gate, not the
  gate itself.

**Stage B (#199, source authority/subject/provenance) — B0 and B1 done.**
[ADR-053](/DOCS/adr/ADR-053-source-authority-provenance-model.md)
(status: proposed) and
[spec 008](/specs/008-source-authority-provenance/spec.md) record the
five-facet contract (origin/role/subject/derivation/validity, no
composite score).

- **B1 (migration + deterministic producer + persistence) done**:
  migration `20260919_node_provenance` adds a nullable JSON `provenance`
  column to `document_nodes` (additive; old/null rows read as every
  facet `unknown`). `ingestion_service/src/core/codebase/
  provenance_classifier.py` is a pure, deterministic
  `classify_node(relative_path, doc_type, text)` — path-convention rules
  for role (test/example_fixture/historical/design/configuration/
  documentation/implementation/unknown_mixed), fixture-path override for
  subject (embedded_subject vs. selected_repository), declared-only
  Markdown frontmatter `status:` for validity, `source` derivation
  (no generated-summary producer exists yet). Wired into the single
  node-upsert chokepoint (`CodebaseGraphPersistence.persist_graph`, so
  every language/extractor gets it uniformly) and into
  `create_document_node` (the document-upload path). Recomputed on
  *every* upsert, including a reused/unchanged row, so a future
  classifier-version bump reaches existing nodes without forcing
  re-embedding. No LLM call anywhere. Origin is not duplicated —
  existing `repo_id`/`canonical_id`/`relative_path`/`source`/
  `ingestion_id`/`doc_type`/`content_hash` columns remain that facet.
  14 new tests (12 pure classifier + 2 real-Postgres integration
  confirming persistence and reclassification-on-reused-row); local
  `-m unit`/`-m integration` suites green, `ruff` clean, migration
  applied cleanly against local dev Postgres and verified live
  (`shared/` re-ingested, `provenance` populated correctly per row).
- **B2 (transport to context/manifest) done — transport only, by
  explicit owner constraint: no ranking/filtering/source-preference/
  sufficiency-policy/prompt-policy/generation-behavior change.**
  `provenance` now reaches the exact selected context (ADR-053's bar),
  following the same flat-then-`source_metadata`-nested lookup shape
  `canonical_id`/`doc_type` already use at every hop: ingestion-time
  chunk metadata (`codebase_ingest.py`, computed from the identical
  `(relative_path, doc_type, text)` triple the persisted `DocumentNode`
  row uses, so it never drifts) → vector store `source_metadata`
  passthrough (no vector_store_service change needed — already a
  generic JSON blob) → new `provenance_from_metadata()` helper
  (`codebase_utils.py`) → new `RetrievedChunk.provenance` field →
  `prepare_chunks_for_agent`'s chunk dict → `build_final_context_
  manifest`'s manifest entries. Live-verified: a real `/v1/rag` query
  against the local stack returns `final_context_manifest` entries each
  carrying the correct `provenance` envelope, with selection/ordering
  identical to before this change. 9 new tests
  (`test_provenance_transport.py`), explicitly asserting provenance
  reaches each hop *and* that it does not affect selection_reason or
  ordering; full `-m unit` suites green (273 in `rag_orchestrator`),
  `ruff` clean.
- **B3 (measured rollout, shadow phase) done — diagnostics only, no
  policy, by explicit owner constraint.** An optional `claim_type` on
  `POST /v1/rag` (`implemented_behavior`/`design_rationale`/
  `test_contract`/`repository_overview`) triggers
  `provenance_diagnostics.py::diagnose_manifest`, a pure, deterministic,
  per-manifest-entry concern list — never a score, never a filter.
  Omitted (default): zero code runs, response shape unchanged. Live-
  verified: identical `final_context_manifest`/chunk selection with and
  without `claim_type` on the same query (proves zero contamination);
  invalid `claim_type` rejected 422 before retrieval runs. **Real
  finding, not synthetic**: querying `claim_type=repository_overview`
  surfaced `shared/smoke_repo/` (a self-documented live-smoke-test
  fixture) with **no concern raised** — the Stage B1 classifier's
  fixture rule only matches `fixtures/`/`examples/` path segments, so
  this corpus has zero `example_fixture`/`embedded_subject` rows at
  all. See
  [test results](/DOCS/test_results/2026-09-19-stage-b3-provenance-shadow-diagnostics.md).
  11 new tests (`test_provenance_diagnostics.py`); full `-m unit` suite
  (284 passed), `ruff`/`pyright` clean.
- **`smoke_repo/` classifier gap fixed**: `provenance_classifier.py`'s
  fixture rule now also matches `smoke_repo`/`smoke_tests` directory
  segments (`CLASSIFIER_VERSION` bumped `role-subject-v1` →
  `role-subject-v2`), scoped to exactly the observed gap, not broadened
  to unobserved patterns. Live re-verified after re-ingesting `shared/`:
  `smoke_repo/`'s 15 nodes now read `role=example_fixture`/
  `subject=embedded_subject` (0 before), the other 252 nodes'
  classification unchanged, and the `repository_overview` diagnostic now
  correctly flags `embedded_subject_in_overview` for that content. 2 new
  classifier tests.
- **Not yet done**: a fuller B3 pass against a fixture/test/design-rich
  corpus (production already has the full self-repo ingested, which
  would exercise every rule — this pass used only the small local
  `shared/` corpus).

## Stage C: authority-aware sufficiency (`#200` follow-up to `#199`) — done, scoped

Reuses Stage B3's exact rules (no new policy) applied to TRACE/IMPACT
evidence instead of `/v1/rag`'s manifest. Closed a real prerequisite gap
first: Stage B2 only transported provenance into the vector-retrieval
path, not the separate in-memory graph TRACE/IMPACT/ORIENT consume —
`GraphNode` (ingestion_service) and `Node` (rag_orchestrator) both gained
a `provenance` field, mirroring B2's pattern, no new I/O added.

`evidence_authority.py::assess_authority` is opt-in via `claim_type` on
`POST /v1/repos/{repo_id}/evidence` (TRACE/IMPACT only; ORIENT rejects
it, 400 — its facets aren't individually-sourced artifacts this model
attaches to). Never gates, filters, or replaces Stage A's mechanical
`assessment` — both are always visible together (or `authority` is
`null` when omitted). **Live-verified, both halves of the handoff's
exact Stage C acceptance criterion**: `smoke_repo/dogs.py#Dog` (a real
fixture) mechanically `satisfied` but `authority_unqualified` under
`claim_type=implemented_behavior`; the same fixture `authority_qualified`
under `claim_type=test_contract` (an explicit, example-appropriate
claim). See
[test results](/DOCS/test_results/2026-09-19-stage-c-authority-aware-sufficiency.md)
for the full case table and explicit scope limits (only 2 of the
handoff's 7 obligation-table rows implemented so far: subject fit,
claim-relative role fit + declared validity for `implemented_behavior`/
`repository_overview`; `design_rationale`/`test_contract` still have no
rules by design). 9 new pure tests (`test_evidence_authority.py`) + 4
new route-level tests; full `-m unit` suite (297 passed), `ruff`/
`pyright` clean.

**Follow-up fix: incremental ingestion silently dropped vector-level
provenance.** A real production incremental re-ingestion (after Stage C
shipped) surfaced `unknown_provenance` on every `/v1/rag` manifest
entry, even for files independently confirmed to have correct
`DocumentNode.provenance`. Root cause: Stage B1's `persist_graph`
recomputes `DocumentNode.provenance` on every upsert (including reused
rows), but Stage B2's chunk-level provenance was only ever set on the
re-embed path — an incremental generation reusing an unchanged file's
vectors (`_retag_reused_vectors`) retagged `ingestion_id` but never
touched `source_metadata`, so the vector-retrieval path (`/v1/rag`)
silently went stale while the graph path (TRACE/IMPACT/Stage C) stayed
correct. Fixed: `vector_store_service`'s existing `/v1/vectors/retag`
endpoint gained a narrowly-scoped `provenance_by_document_id` parameter
that patches `source_metadata.provenance` via `jsonb_set` in the same
`UPDATE`, preserving every other key — no new endpoint, no embedding
call. Verified via a new real-Postgres-plus-real-`vector_store_service`
integration test and live re-verification against the local stack
(reproduced the exact bug via a real incremental re-ingest, confirmed
the fix resolves it). See the
[test results follow-up](/DOCS/test_results/2026-09-19-stage-c-authority-aware-sufficiency.md#follow-up-finding-incremental-ingestion-silently-dropped-vector-level-provenance).

**Production-verified 2026-09-20** (PR #237's fix deployed, `main` @
`d7fbf874`): the repository was deleted from production, redeployed,
and re-ingested through the exact sequence that originally exposed the
bug — a fresh full ingest, then a genuinely incremental re-ingest with
`chunks_persisted: 0` (100% vector reuse, zero re-embedding). A full-
corpus database query confirmed **19,490 / 19,490** `vector_chunks`
rows carry `provenance` after that reuse — zero missing — with a real,
diverse role distribution (`documentation` 5637, `implementation` 3389,
`unknown_mixed` 3050, `test` 2888, `historical` 2859, `design` 1565,
`example_fixture` 102). **Stage A (`#200`), Stage B (`#199`), Stage C,
and this regression fix are now production-verified**, not only
locally/unit-tested. See the
[production verification record](/DOCS/test_results/2026-09-20-production-incremental-provenance-verification.md).
This does not substitute for Stage A's still-open formal frozen-
evaluation gate (12-16 case, two-repo, statistical tracking), which
remains separate, not-yet-run work.

## Intent and answer-obligation experiment (#398)

Experimental, offline and local only. No production routing changed. The
[protocol](/DOCS/evaluations/intent-obligations/protocol.md) scores intent,
typed entities, obligations, tool strategy and route independently, with the
regex and supplied-label controls, on 25 held-out development questions. A
local comparison (`398-planning-local-01`, manifest `0e24106d…`, zero hosted
spend) ran on 2026-11-18; see the
[results](/DOCS/evaluations/intent-obligations/planning-comparison-results.md).
Embeddings understood the request far better than the regex (intent 11/25
against 2/25) but made ten incorrect deterministic routes, mainly on direction
and ambiguity. `qwen2.5:1.5b` with a 256-token cap was not usable (nine
held-out outages from truncation). No router is selected. Development labels
and the prompting asymmetry limit what the result supports. Labels were
corrected before any capture ([change log](/DOCS/evaluations/intent-obligations/label-changes.md)).

Next (#400, proposed, unexecuted): a narrow embedding-only follow-up on
directional semantics and compound obligations, with a sealed set and a
zero-wrong-deterministic-route gate. See the
[protocol](/DOCS/evaluations/directional-compound-routing/protocol.md). The
production router stays unchanged.

## Frontend direction (ADR-057, accepted)

The owner accepted React with TypeScript on November 23, 2026, with a dedicated
static frontend container preferred and Vite provisional. Gradio stays
operational during the transition. The first-release spec and implementation plan
await review. See [ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md),
the [frontend API assessment](/DOCS/notes/20261123-frontend-api-assessment.md)
and the [first-release spec](/specs/016-product-frontend/spec.md).

Implementation (issues #432-#440, tracked by #402): #432 added the additive
`/v1/product` read routes and one stable error body, #433 the generation-pinned
Ask, and #434 the committed OpenAPI artifact
(`frontend/openapi/product.openapi.json`, version 0.1.0), the generated
TypeScript types, and contract fixtures. A unit test fails when the artifact
drifts from the app; a CI job fails when the generated types drift or the
fixtures stop compiling. #435 and #436 add the React app (repository picker,
Orient, file search, generation-pinned Ask, shared source viewer with citation
highlighting). #437 packages it as an opt-in Compose service
(`docker compose --profile frontend up --build`, port 8080 on localhost only): static assets plus
a same-origin mapping that proxies only `/v1/product/*` to the orchestrator. The
profile keeps it out of plain `up` and the operator's production refresh. None of
this is deployed; external exposure waits on the access review (#438), and the
the first local run of the verification plan (#440, 2026-11-24, two small
repositories, real models, Chromium) passed all twelve steps (one with a poor
error message); the
[report](/DOCS/test_results/2026-11-24-440-frontend-first-release.md) records the
Markdown limitation it surfaced (#430), the bug it found and fixed (Ask returned
a bare 500),
and the follow-up #450. On the Linux dev host (build 6538e93, equal to main) the HTTP half of the
verification plan passed on two repositories (2026-11-25;
[report](/DOCS/test_results/2026-11-25-440-linux-deployed-run.md)): the browser
steps and the steps that mutate or stop the stack were not run there, because the
frontend port is bound to localhost. The run exposed a duplicate-line defect in the
Orient limits (#453, fix in #454, not yet deployed).
Investigate (#439) is built on Foundry's side and merged, and its HTTP adapter to
the investigation service follows its contract version 0.12.0-draft, the sole
version it reads (owner decision 2026-12-15; correction R1 of spec 023, #439,
offline only) (spec 023
phase 1, #439: ended runs, refusal messages, repository checks, limitations and
rejected citations): the mode is off by default and
[how to enable it](/DOCS/notes/20261124-enabling-investigate.md) is documented.
The adapter is verified against mock transports and contract tests, not against
the real service or a model. Every submission selects the Foundry gateway (spec 023
phase 2, tested offline only; the six integrated gates, from isolation to answer
quality, are all open). The gate and preflight are implemented. Run settings,
accounting and cancellation remain future [Spec 023](/specs/023-periagent-investigate-v1/spec.md)
work. Windows and Linux completed precautionary rotation and retired affected
container configurations on 2026-12-17. The owner accepted each result within
its [local verification scope](/specs/023-periagent-investigate-v1/verification.md#t310-local-credential-remediation-2026-12-17).
T310 remains open for gateway migration and operational checks.
The [access enforcement review](/DOCS/notes/20261124-product-api-access-enforcement-review.md)
(#438, proposed, owner decides) recorded the lack of authentication, caller identity
and rate limits in the orchestrator and ingestion service. At the time, service
ports were published on every interface. The owner decided on 2026-11-24 that the first release
serves a single local user, so the frontend port binds to localhost by default. Since spec 023 slice 1 every published port does, through `FOUNDRY_BIND_ADDRESS` (default `127.0.0.1`); reaching a host's ports from another machine needs SSH forwarding or that variable (see the [release guide](/DOCS/deployment/production-docker-compose.md)). The gateway's caller token lives in the named volume `foundry-gateway-token`. Slice 2 adds the opt-in investigation gate (profile `investigation`, network `foundry-investigation`; see the [release guide](/DOCS/deployment/production-docker-compose.md)), with named IPv4 interfaces and a deployment repository allowlist. After independent review the owner accepted corrected Slice 2 for local mock verification only (#519, #535). G1 through G6 remain open. Bounded adapter reads (#439, spec 023 T313) are accepted after independent review within local verification only; the runtime's corresponding limits are not yet checked. A read-only [preflight](/DOCS/deployment/production-docker-compose.md#investigation-preflight-spec-023-t306) for the deployment (spec 023 T306, #519, #535) is implemented and was accepted after independent review within its offline scope; it has run against no real deployment. Nothing is deployed.
A trusted private network or external exposure is not approved.

## Evidence envelope (#406)

Evidence-bearing orchestrator responses (`/v1/rag`, `/v1/repos/{id}/evidence`, orient, trace, impact) now carry an additive
`envelope` with `schema_version`, `repo_id`, `generation_id`, `commit_sha`, `coverage` and `limitations`. Existing fields are
unchanged. Covered by unit tests with mocked HTTP only; not exercised against the live stack and not deployed (operator-owned).
See the [spec](/specs/011-evidence-envelope/spec.md) and [issue #406](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/406).

## Structured citations (#407)

`POST /v1/rag` responses carry an additive `citations` list next to the unchanged `sources`: one per passage in the final context,
with path, canonical id, generation and passage digest. **Line ranges are null with a stated reason**: definition spans exist in the
extractor IR but ingestion does not persist them. Persisting them is a separate ingestion change (schema, incremental-reuse
retagging, ADR review) and still needs its own issue. Unit tests only; not deployed. See the
[spec](/specs/012-structured-citations/spec.md) and [issue #407](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/407).

## Source read and locate through the orchestrator (#408)

Three read-only GET routes: `/v1/repos/{id}/source/files`, `/source/read` and `/locate`. Files and read proxy the ingestion source
navigation API unchanged (a returned-text digest mismatch is a 502) and add the evidence envelope. Locate matches a path, glob or
basename and returns Python definitions identical to a whole-module AST parse via the verified paged inventory, with zero model calls.
Other languages report `not_covered_language`, not an empty result. Definition-name and semantic search are not included. Unit tests
with a mocked ingestion service only; not run against the live stack; not deployed. See the
[spec](/specs/013-orchestrator-read-and-locate/spec.md) and [issue #408](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/408).

## Persisted verified source spans (#412)

Ingestion now stores a verified one-based line range on each code node (`document_nodes.start_line`/`end_line`, additive
migration `20261121_node_source_span`) and carries it into the passage metadata; `/v1/rag` citations return it. A range is stored
only after the lines are compared to the artifact text; otherwise it is null with a reason (several passages, unverified,
pre-#412 vectors). Overflow pieces get sub-ranges or none. Existing repositories need the migration plus a full rebuild to gain
ranges. **Not run against Postgres** (Docker was unavailable): unit tests only. The #398 frozen corpus now reads a committed copy
of the witnessed source instead of the live file. See the [spec](/specs/014-persisted-source-spans/spec.md) and
[issue #412](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/412).

Live check on the dev host (2026-11-21): the range read back through `/source/read` matched the cited method; only 25.8% of
Mealie passages carry a range. Baseline and follow-ups: [measurement](/DOCS/test_results/2026-11-21-412-mealie-span-baseline.md),
[#416](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/416) (per-window ranges, priority),
[#417](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/417) (same-line prefix).

#416 WP1 and WP2 are implemented (the chunker reports each window's offset and ingestion tags every passage window with a
verified range or an explicit reason; passage text, order, boundaries, embeddings and the chunking version are unchanged). An
offline simulation on the Mealie generation (read-only SQL, nothing deployed or re-ingested) gives 15,619 of 17,676 passages
(88.4%) a range, which is 100% of passages whose artifact range is verified, and all 15,619 resolve against the stored module
text; the other 2,057 are `artifact range not verified` (#417). The live check through `/source/read` needs a rebuild and is not
done. The vector-store range patch (WP3, merged) is a digest-guarded, generation-fenced, atomic patch on the retag request. Reuse wiring
(WP4) and the orchestrator checks (WP5) are implemented in a PR: a reused artifact's windows are recomputed under the unchanged config and
sent with each window's digest, so reused passages gain ranges with no re-embedding; a batch the vector store rejects is retried once
without ranges so reuse never depends on location metadata. An incremental run that reused artifacts states in its progress
(`embed_progress`, returned by the ingestion status endpoint and kept as the final result) what happened to their ranges:
`ranges_outcome` is `patched`, `partial`, `retried_without_ranges`, `unsupported` (older vector store), `not_reported` or
`not_applicable`, with `ranges_requested`, `ranges_patched`, `ranges_skipped`, `ranges_retried_batches` and `ranges_unsupported`.
Reuse succeeding does not imply the ranges were patched. Not deployed and not run against a live repository. See the [spec](/specs/015-per-window-source-ranges/spec.md)
and [plan](/specs/015-per-window-source-ranges/plan.md).

The first live incremental run of #416 failed (vector-store read timeout during the reuse retag) and left Mealie unservable until
a full rebuild; the 15,619-of-17,676 range yield and a clean audit of readable ranges were confirmed on the rebuilt generation. A fix
(one UPDATE per row, smaller requests, explicit timeout handling, and a documented generation-promotion and recovery behavior) is in a PR
and not yet deployed. See [the note](/DOCS/notes/20261122-retag-timeout-and-generation-promotion.md).

Live verification of #416 on the deployed fix (SHA `f2e3f2a`): a no-change incremental ingest of Mealie completed with zero
re-embedding and 17,676 of 17,676 passages patched; 15,619 passages (88.4%, 100% of those with a verified artifact range) carry a
range; the audit (seed 416, 1,000 passages) found no wrong range, with 33 Markdown ranges unverifiable because the source reader
does not serve Markdown; `/v1/rag` citations with a range rose from 1 of 5 to 18 of 19. See
[the results](/DOCS/test_results/2026-11-22-416-live-verification.md).

## Model service dependencies (#507)

`llm_service` pins LiteLLM 1.112.2 in both project files and builds its image
from its own lockfile, so a container start resolves and downloads nothing. A
deployed host picks this up at its next image rebuild. Other services still
resolve at start (#41). See
[the comparison with 1.93.0](/DOCS/test_results/2026-12-07-507-litellm-pin-compatibility.md).

## Inference gateway (spec 022, #516)

**Slice 1, the control plane, is merged (PR #517).** It adds
`llm_service/src/gateway/` and four routes under `/v1/gateway`: pin issue and
limits (caller token) and settings and revoke (admin secret). It holds the
credentials, approved connections, ceilings, signed pins and their verification.
A native Windows run needs `LLM_GATEWAY_STATE_DIR` and `LLM_GATEWAY_TOKEN_DIR`,
or the gateway stays unavailable.

**Slice 2, the completion route, is merged (PR #524, accepted by the owner at
e3675f7).** `POST /v1/chat/completions` runs one model turn under a
pin through an HTTP transport the gateway owns, for the `openai` route with a
custom address only: one attempt, one deadline for the whole of it, a bounded and
decoded reply, no redirects, retries, proxy or certificate environment, TLS
verification on. Usage, finish reason and overflow come from the provider's raw
reply. Verified offline against a mock provider only: nothing has run against a
live provider, and nothing is deployed. At slice 2 the other routes, prices,
capture, cancellation and product integration were not built (slice 3 adds four
routes, below). Ask is unchanged.

Evidence: 835 gateway tests, the 1,067-test `llm_service` suite, ruff, Pyright
unchanged at 637 errors. The owner's source review required four corrections (TLS
context at start-up, a final pin check before dispatch, malformed-Unicode and gzip
integrity), made and verified; proxy and private CA support is tracked in #525. See the
[slice 1](/DOCS/test_results/2026-12-08-516-slice-1-verification.md) and
[slice 2](/DOCS/test_results/2026-12-09-516-slice-2-verification.md) verification
records, [spec 022](/specs/022-tool-capable-gateway/spec.md) and
[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md).
Carried forward, not blockers: live-provider compatibility, DNS and certificate
failure classification, multi-worker start-up, cancellation and capture (since delivered by
slice 6, below).
**Slice 3, the NVIDIA NIM, Groq, OpenRouter and Anthropic routes, is implemented,
verified offline and merged (PR #526, merge commit a730673, 2026-12-11, after the
owner's source reviews).** The three OpenAI-compatible routes share one adapter with a per-provider
profile (path, key variable, settings, overflow signals, reasoning continuation);
OpenRouter sends a fixed `provider` object (`require_parameters`, no fallbacks) on
every request. Anthropic has its own Messages adapter: exact request translation,
`x-api-key` (never Basic), an effective `anthropic-version` in the fingerprint
(default 2023-06-01), thinking blocks carried unchanged, and refusal of any sequence
that cannot be translated faithfully. Errors keep the sanitized envelope; no provider
text or code is returned. Verified against a mock provider only: nothing has run
against a live provider, nothing is deployed, and Ask is unchanged. The owner's
independent source review found four narrow defects, now corrected with tests (an
Anthropic continuation could carry non-thinking blocks, cache usage could be
undercounted, a malformed text continuation was dropped, and an error beside valid
choices was accepted), and a final pass made the thinking-block validator require a
supported type before it looks up a content field. Evidence: 1,412 gateway tests
(596 new), every deliberate break caught (one equivalent), ruff clean, Pyright unchanged at 637, CI green on the last code
commit; see the
[slice 3 verification](/DOCS/test_results/2026-12-10-516-slice-3-verification.md)
and [slice 3](/specs/022-tool-capable-gateway/slice-3-provider-routes.md). The
slice 5 caution: one outbound request from the gateway is not one billed inference.
Whether Ask's NIM calls use the documented `NVIDIA_API_KEY` is tracked in #527.
**Slice 4, native Ollama, is delivered: merged with PR #529 (c1f6b8a, 2026-12-11).** The gateway builds the native `/api/chat` request itself:
name-based tool results in call order (the neutral identifiers validate the sequence
and are never sent), `OLLAMA_API_KEY` never read (a secured endpoint uses what the
registry configures), `num_ctx` only when the pin sets a context window, `think:
false` only for `reasoning: off`, and no overflow claim. **Usage from this route is
never labelled `provider`**: the Ollama documentation does not say whether
`prompt_eval_count` includes `prompt_eval_cached_count`, so the stated counts are kept
with source `unknown` and the runtime's conservative charge applies. Verified against
a mock provider only: 165 new tests (1,576 gateway tests), 25 of 25 deliberate breaks
caught, ruff clean, Pyright unchanged at 637. The owner's source review found one defect,
synthetic tool-call identifiers repeating across turns, now corrected with a regression
over three successive requests (10 further breaks caught); see the
[slice 4 verification](/DOCS/test_results/2026-12-11-516-slice-4-verification.md) and
[slice 4](/specs/022-tool-capable-gateway/slice-4-native-ollama.md). Live behavior
(native identifiers, `tool_name`, `thinking`, truncation, error shapes) is unverified:
the PA-05 live-validation requirements (usage semantics, authoritative usage, the
budget effect of unknown-usage charging, tool choice, native behavior) are recorded in
[slice 4](/specs/022-tool-capable-gateway/slice-4-native-ollama.md).
**Slice 5 closed with PR #531 at d3d8600** (worst-case priced pin
1,706 of 4,096 bytes; [verification](/DOCS/test_results/2026-12-11-516-slice-5-verification.md),
[operator guidance](/DOCS/deployment/gateway-price-declarations.md))
([slice 5](/specs/022-tool-capable-gateway/slice-5-declared-prices.md)). The gateway only
declares and states an administrator's pricing assumption; it computes no cost and
enforces nothing, the runtime owns every budget.
The [Slice 6 specification](/specs/022-tool-capable-gateway/slice-6-cancellation-capture-privacy.md)
(caller-disconnect cancellation, bounded diagnostic capture, privacy) under #516 was approved
by the owner on 2026-12-11 with requirements C1 to C4 and merged as a specification (PR #532).
**Slice 6 is delivered: merged with PR #533 (98bf6eb, accepted at 43c7c6a, 2026-12-12)**,
after three corrections from the owner's source review (writer shutdown,
external-cancellation finalization, quota race). A caller disconnect now cancels the
provider exchange, and gateway completions can be captured
([verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md),
[operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md)).

**All six gateway slices are complete, offline only, and #516 is closed on that basis.**
This is not production readiness. Not verified, tracked in #535: live compatibility of any
route, native Ollama usage semantics, live integration with the external runtime,
packaging and deployment (PA-06, PA-07). Nothing was deployed under these slices. Reported
by the owner for the external runtime (2026-12-12): PA-05a and PA-05b closed, with no live
Foundry integration; PA-05c (monetary accounting) is in specification review and not
authorized ([what remains](/specs/022-tool-capable-gateway/plan.md#after-the-six-slices-not-verified)).

## Known issues

- **Known intermittent CI failure (2026-12-11):** `tests/feasibility/test_offline_guard.py::test_async_connection_to_another_port_is_refused` in the `unit-tests` job fails now and then with `httpx.ReadTimeout`. It failed on main at `3338386` and on the first run of PR #530 (both documentation-only commits) and passed on rerun and on every code head. Recorded as a known flake by the owner; it is not investigated under #516 and a rerun is the response.

**Production-correctness track (WP-R1–R8) is substantially closed.**
R1/#160, R2/#161, R3/#166, R4/#167, R5/#168, R6/#169, and R7/#170 are all
merged to main; only R8/#171 (full pinned-lifecycle Linux validation) and
two narrow follow-ups (#176 post-delete ANN, #191 migration-gate
tooling) remain open. Full per-item detail is below, kept for its
issue/PR-numbered evidence trail. **What comes next is tracked as a new
roadmap tranche, not restated here** — see
[`07-Roadmap.md`'s Phase 6](/DOCS/audit/07-Roadmap.md#phase-6--repository-document-and-coding-agent-intelligence)
and issues [#196](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/196)-[#208](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/208).

- **Open follow-ups from the E1 held-out corpus work (2026-11-08):**
  [#313](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/313)
  (design: make extractor behavior part of the incremental-reuse identity;
  until then an extractor change needs a `force_full_rebuild=true` re-ingest to
  take effect, because reuse compares file bytes and chunking/embedding config
  only), [#314](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/314)
  (design: whether `span` means the definition or the full stored text), and
  [#317](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/317)
  (held-out control harness; merged in PR #320, control executed and recorded in PR #322),
  and [#323](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/323)
  (implement the frozen named-symbol-first candidate; open).
- The [September 16 architecture audit](/DOCS/audit/2026-09-16-repository-architecture-audit.md)
  identifies production blockers now tracked as
  [WP-R1–R8](/specs/005-production-correctness/spec.md): #160 memory, #161
  recovery/admission, #166 corpus lifecycle, #167 evidence delivery, #168
  generation-aware cache freshness (split 2026-09-17; source-revision
  provenance now #180, eval-revision provenance now #181), #169
  health/provenance, #170 blocking I/O, and #171 current-release
  verification. At programme creation, these fixes are
  **planned, not implemented or production validated**. Execution state is in
  the [handoff](/specs/005-production-correctness/HANDOFF.md).
  Planning PR #164 is merged. WP-R6/#169 healthcheck and runtime-provenance
  implementation has [local verification evidence](/DOCS/test_results/2026-09-16-healthchecks-provenance-issue-169.md);
  PR #172 is merged with green CI; Linux validation remains pending.
  #160 has an integrated worker merged in PR #175 with
  [unit/real HTTP and PostgreSQL evidence](/DOCS/test_results/2026-09-17-bounded-ingestion-issue-160.md);
  synthetic Linux RSS and graph/vector parity passed; pinned DocsGPT and
  admission/mutation gates remain open. R2/#161 (ownership/admission/recovery)
  is merged to main via PR #177 (`12cf75d`), with real-PostgreSQL/process-kill
  CI evidence, [recovery/admission tasks and rollout](/specs/005-production-correctness/issues/recovery.md)
  and [accepted ADR-049](/DOCS/adr/ADR-049-ingestion-ownership-recovery.md).
  Linux/live rollout validation remains a separate, still-pending #171 gate;
  do not treat merged CI as production deployment. R3/#166 (repository
  rebuild/delete lifecycle) is merged to main via PR #178 (`351dc56`), with
  real-PostgreSQL CI evidence (including a rebuild-in-progress generation
  test) in [its test-results doc](/DOCS/test_results/2026-09-17-repository-lifecycle-issue-166.md)
  and [accepted ADR-050](/DOCS/adr/ADR-050-repository-lifecycle-consistency.md).
  Its migration's backfill SQL has not been verified against genuine
  pre-#166 historical rows (only against CI's always-empty fresh DB) — a
  disclosed, non-blocking gap. #168 was reconstructed and split on
  2026-09-17 into #168 (generation-aware query/cache freshness, narrowed),
  #180 (ingestion source-revision provenance), and #181 (evaluation
  three-revision provenance) — see
  [freshness](/specs/005-production-correctness/issues/freshness.md).
  #168's narrowed scope is merged to main via PR #183 (`cb36220`), with
  real-PostgreSQL CI evidence in
  [its test-results doc](/DOCS/test_results/2026-09-17-generation-aware-cache-issue-168.md)
  and [accepted ADR-051](/DOCS/adr/ADR-051-generation-aware-graph-cache.md):
  `rag_orchestrator`'s graph cache now keys on `(repo_id, generation_id)`
  via a new cheap `GET /v1/repos/{repo_id}/generation` check, LRU-bounded.
  No live two-service HTTP round-trip test exists yet (disclosed in
  ADR-051); vector-store search still filters by `repo_id` only, not
  generation. #180/#181 remain unimplemented. Linux/live rollout validation
  is a separate, still-pending #171 gate. Other fixes remain planned.
  September 17 follow-up #176 tracks intermittent zero ANN results after bulk
  deletion in CI; production impact and exact cause remain unverified.
  R7/#170 (blocking I/O) is merged to main via PR #185 (delete_repo +
  vector-service routes, `0393d8d`) and PR #186 (query embedding,
  reranker, #168/R5 graph-cache fetch, `372f82a`) — see their
  [PR 1](/DOCS/test_results/2026-09-17-blocking-io-delete-vectors-issue-170.md)
  and [PR 2](/DOCS/test_results/2026-09-17-blocking-io-query-path-issue-170.md)
  test results. `main` at `372f82a` (including #170) was deployed to
  production on 2026-09-18 via `scripts/prod-refresh.sh --deploy`
  (release `prod-2026-09-17-2130pm`) — both deploy attempts hit a
  previously-undiscovered healthcheck `start_period` readiness-gate
  defect (containers marked unhealthy before they finished starting,
  then converged healthy unattended/after manual `docker start`), filed
  as #188 with fix PR #189 (CI-green, not yet merged). Separately, a
  migration audit found production's DB one migration behind the
  deployed code (`20260831_language_col` vs. repo head
  `20260917_repo_id_on_requests`, #166) — `ingestion_requests.repo_id`
  was missing, so `DELETE /v1/repos/{repo_id}` and `POST /v1/ingest-repo`
  were both broken in production for an unknown window predating this
  deploy. Applied and verified 2026-09-18 (`alembic upgrade head`,
  confirmed head/column/indexes/backfill/query-shapes); the missing
  release-process gate (no step compares repo vs. production migration
  heads) is filed as #191. Full account in the completed
  [release record](/DOCS/releases/2026-09-18-prod-2026-09-17-2130pm.md)
  and [R8/#171 live evidence](/DOCS/test_results/2026-09-18-r8-live-deployment-evidence-issue-171.md)
  — image IDs/OCI labels, bind-mount absence, and DB migration head are
  now all confirmed. This is explicitly not #171 closure (that needs a
  full pinned fixture ingest/query/delete/redeploy lifecycle test, not a
  snapshot).

- The NVIDIA NIM free-tier LLM provider is currently broken in the live
  deployment (issues #123, #124) — see
  [`DOCS/notes/20260913-free-provider-live-verification.md`](/DOCS/notes/20260913-free-provider-live-verification.md)
  for current per-provider status.

## Housekeeping (#268)

Tailnet addresses were removed from tracked code, tests and scripts (endpoints
now come from env vars/CLI args) and guarded by
`scripts/check_private_addresses.py` in pre-commit and CI. Raw evaluation
captures moved to the git-ignored `DOCS/test_results/_raw/` with a hashed
[`raw-index.json`](/DOCS/test_results/raw-index.json). Not done by design:
prose docs and already-committed result JSON still mention the old address
(history is left as written); the prototype scripts stay unmerged for an
experiment branch. Two `llm_service` tests
(`test_models_endpoint_universal_without_remote_env`,
`test_no_params_uses_local_ollama_default`) fail on the maintainer's machine
because local configuration changes the default model (`Qwen3:4b` instead of the
expected `phi4-mini:latest`) and adds a `remote` alias; they fail identically
without #268's changes. The overriding config source is not yet identified.

## Graph export event-loop fix (#271)

`GET /v1/graph/repos/{repo_id}` was an `async def` handler running a
synchronous multi-second DB export on the event loop, stalling every other
request to the single-process `ingestion_service` (including `/version`) for
the whole export. It is now a plain `def` (thread pool). Measured locally on a
synthetic 41,635-node / 80 MB-text fixture: a concurrent `/version` probe waited
9.1 s before and 0.8 s after, with a byte-identical canonical response. Export
duration is unchanged (~9.5 s). Two concurrent exports now overlap (peak RSS
606 MB -> 983 MB) where the loop previously serialized them, so memory per
concurrent export is a new exposure; no concurrency limit was added. This does
**not** explain the 120 s+ E1 control-replay timeout, which remains unresolved
([#270](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/270)).
Not deployed; deployment is operator-owned.

## Model service log privacy (#505)

`llm_service` no longer logs questions, context, replies, summaries or provider
error text, and logging is configured at startup. Library debug switches are
ignored, and configured credentials are removed from error replies, the model
list and capture records. This is partial protection, not comprehensive
credential-leak prevention (#511). Older host logs may still hold content and
credentials: see
[the proposed handling](/DOCS/deployment/llm-credential-log-exposure.md).
Other services still log some content at `DEBUG`; see #505 for the follow-up
list. See
[the operator notes](/DOCS/deployment/llm-provider-request-capture.md).

## Raw artifacts and Git (#514)

Raw captures, replay and investigation records and logs must not be committed;
`.gitignore` covers the usual locations. Automated enforcement is
[proposed](/DOCS/proposals/raw-artifact-commit-enforcement.md), not built.

## Production release

- Current pinned deployment SHA and the audited-release history live
  under [`DOCS/releases/`](/DOCS/releases/) — not duplicated here.
