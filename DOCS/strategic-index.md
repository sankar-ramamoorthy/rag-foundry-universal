---
title: "Foundry strategy across four horizons"
date: 2026-12-19
type: doc-index
status: current
tags: [strategy, roadmap, phase-6]
related:
  - "[Preservation register](/DOCS/audit/2026-12-19-strategic-preservation-review.md#10-consolidated-preservation-register)"
  - "[Roadmap](/DOCS/audit/07-Roadmap.md)"
  - "[Current status](/DOCS/status.md)"
---

# Foundry strategy across four horizons

Use this index to find the governing record for each item in the
[December 19 preservation register](/DOCS/audit/2026-12-19-strategic-preservation-review.md#10-consolidated-preservation-register).
The horizons group related goals. They set no delivery order. The
[roadmap](/DOCS/audit/07-Roadmap.md) retains its sequencing, accepted ADRs and
specifications govern decisions and requirements, and [status](/DOCS/status.md)
tracks delivery. No gate, deadline or implementation approval changes here.

## H1 — Code Intelligence V1

Can a user navigate, ask, investigate and verify an answer on the intended revision?

| Register | What to preserve | Governing record or evidence |
| --- | --- | --- |
| P03 | Investigate V1 acceptance remains open, including operational isolation (AC-43), recovery, controls, cancellation, accounting and quality. | [Spec 023](/specs/023-periagent-investigate-v1/spec.md) · [Tasks and gates](/specs/023-periagent-investigate-v1/tasks.md) · [Verification](/specs/023-periagent-investigate-v1/verification.md) |
| P04 | Keep deterministic navigation and Ask useful alongside Investigate. Their quality boundary remains open. | [First release](/specs/016-product-frontend/spec.md) · [Ask assessment in PR #458](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/458) · [Source verification](/DOCS/test_results/2026-11-22-416-live-verification.md) |

### December 19 operational context

The owner relayed the LAB preservation review and its addendum. These are
reported observations from the separate projects, subject to the
[LAB boundary](/DOCS/notes/20261120-lab-boundary-and-communication-folder.md).

- Hosted investigations succeeded outside the Spec 023 sequence. The LAB reported no recorded preflight or declared price. The runs demonstrate integration progress and close none of G1–G6. AC-14 calls for a separate unpriced checkpoint.
- The two deployed PeriAgent fixes still need tracking in PeriAgent. LAB-035 records the LAB side only.
- Action-mode research and unresolved test failures still need tracking in their originating projects. They carry no Foundry acceptance claim.
- Investigate model selection required manual configuration, approval and restarts. Self-service selection remains unfinished (T504). Ask settings have a separate contract under [spec 021](/specs/021-runtime-model-settings/spec.md).

## H2 — Intermediate product evolution

Can users discover evidence reliably, change models and operate Foundry across environments?

| Register | What to preserve | Governing record or evidence |
| --- | --- | --- |
| P05, P06 | Ingestion-owned structure independent of retrieval. Declaration navigation shipped with operational evidence outstanding. Retain the reported storage-churn failure and inconclusive results. | [ADR-030 amendment](/DOCS/adr/ADR-030-unified-artifact-graph.md) · [PR #465](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/465) · [Handoff §14.7](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/6edcd7274635286def7bad18d61d4701d5837384/DOCS/notes/2026-12-03-phase-6-declaration-occurrence-handoff-and-review.md#147-benchmark-report-owner-decision-report-not-yet-written) · [#471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471) |
| P07, P08 | Preserve availability through failed rebuilds. Surface extraction gaps, traversal limits and unavailable evidence to callers. | [Generation incident](/DOCS/notes/20261122-retag-timeout-and-generation-promotion.md) · [Architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md) · [Usability evidence](/DOCS/notes/2026-12-05-openworker-main-rs-agent-evaluation.md) |
| P09, P10 | Runtime settings and administrative ceilings across both modes remain broader than V1. Qualify live providers separately from embedding changes. | [#494](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/494) · [Gateway](/specs/022-tool-capable-gateway/spec.md) · [#535](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/535) · [ADR-056](/DOCS/adr/ADR-056-embedding-input-contract.md) |
| P11, P12 | Revisit portability and the original forecast in January 2027. | [November outlook](/DOCS/notes/20261110-code-intelligence-outlook-and-portability-goals.md) · [Mac setup](/DOCS/deployment/mac-local-setup.md) |
| P16, P17 | Keep E1 ordering and statement delivery separate. Preserve the deferred behavior and overview evaluations and their eligibility rules. | [Control evidence](/DOCS/test_results/2026-11-08-e1-held-out-control-baseline.md) · [E1 decision](/DOCS/notes/20261108-e1-control-baseline-and-candidate-handoff.md) · [#254 and #243 deferral](/DOCS/notes/2026-10-12-issue-254-deferred.md) |
| P24 | Preserve negative results, provenance and reproducibility while keeping sensitive captures out of Git. | [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md) · [Evaluation research](/DOCS/research/2026-10-04-evaluation-and-experimental-method-lessons.md) · [Capture index](/DOCS/test_results/raw-index.json) |

**Original aspirations.** December 15–20, 2026 targeted cloud ingestion and a
query outside the existing Linux environment. The reviews found no recorded
qualification. December 2026–January 2027 targeted Apple Silicon validation
and controlled embedding and generation comparisons. January 2027 was the
review point, with portability lessons in Q1. The March demonstration, May
agent value and November 2027 selected competitiveness targets were forecasts.
No dates have been reset.

## H3 — Foundry as an intelligence service for external agents

Does the same agent perform better with Foundry on unfamiliar repositories?

| Register | What to preserve | Governing record or evidence |
| --- | --- | --- |
| P01, P02 | External agents are first-class consumers. The supported product API and PeriAgent's four permitted legacy reads still need reconciliation. | [ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) · [Original agent proposal](/DOCS/proposals/2026-10-11-roadmap-reorientation-agent-ready-intelligence.md) |
| P13 | Preserve the narrow read-only pilot and the broader discussion of fine-grained tools, consolidated evidence and delegated investigation. MCP remains exploratory. | [December 12 discussion](/DOCS/notes/2026-12-12-mcp-strategic-discussion.md) · [AG1](/DOCS/audit/07-Roadmap.md) |
| P14, P15 | Compare Claude Code and Codex with and without Foundry. Measure the graph's contribution beyond source search and reads. Revealed cases remain diagnostic. | [Agent evaluation](/DOCS/notes/2026-11-12-strategy-notes/06-Agent-Use-Cases-and-Issue-Evaluation.md) · [#359 results](/DOCS/test_results/2026-11-14-359-final-report-and-recommendation.md) · [#375 and #377 interpretation](/DOCS/notes/20261116-direction-after-375-377-agent-over-local-index.md) |

## H4 — Long-term repository, document and enterprise intelligence

How can the same evidence serve document analysis, engineering workflows and historical questions?

| Register | What to preserve | Governing record or evidence |
| --- | --- | --- |
| P18, P19 | The upload defect blocks the frozen Markdown baseline. Retain page and block provenance, structure-aware chunking, selective OCR and native-format evaluation. | [#338](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/338) · [D0](/DOCS/evaluations/2026-10-12-document-rag-baseline.md) · [Document research](/DOCS/research/2026-10-04-document-intelligence-research-lessons.md) |
| P20, P21 | Derive architecture views from traceable facts. Historical comparison and revision-aware impact remain longer-term goals. | [#203](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/203) · [Repository research](/DOCS/research/2026-10-04-repository-intelligence-research-lessons.md) · [Strategic vision](/DOCS/notes/20261110-full-vision-and-strategic-roadmap.md) |
| P22, P23 | Enterprise identity, private repositories and engineering workflows remain deferred beyond the frontend exception. General investigation, memory and delegation retain their separate research gates. | [Enterprise plan](/DOCS/audit/05-Enterprise-Platform-Plan.md) · [#208](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/208) · [#207](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/207) · [Agent architecture discussion](/DOCS/notes/brainstorm-20261116-future-agent-architecture.md) |
