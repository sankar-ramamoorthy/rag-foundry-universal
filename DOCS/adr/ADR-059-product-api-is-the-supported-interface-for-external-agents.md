---
title: "ADR-059: The product API is the supported interface for external agents"
date: 2026-12-04
type: adr
status: accepted
tags: [adr, api, product-api, agents, declarations, phase-6]
related:
  - "[ADR-057: React + TypeScript product frontend](/DOCS/adr/ADR-057-react-typescript-product-frontend.md)"
  - "[ADR-055: source navigation supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md)"
  - "[Source navigation contract](/DOCS/architecture/source-navigation-api.md)"
  - "[Boundary note: LAB and the communication folder](/DOCS/notes/20261120-lab-boundary-and-communication-folder.md)"
  - "[Handoff and review, section 13](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/6edcd7274635286def7bad18d61d4701d5837384/DOCS/notes/2026-12-03-phase-6-declaration-occurrence-handoff-and-review.md)"
  - "[Roadmap Phase 6](/DOCS/audit/07-Roadmap.md)"
---

# ADR-059: The product API is the supported interface for external agents

**Status: Accepted by the owner (2026-12-04).**

Roadmap phase: Phase 6, track A (coding-agent integration), AG0 agent-ready evidence contracts.

## Context

A separate agent project, the LAB, is a customer of Foundry's APIs. Its client reads
through four orchestrator GET routes that predate the product API: `/v1/repos/{id}/orient`,
`source/files`, `source/read` and `locate`. Those routes return untyped bodies, make the
generation optional and pass ingestion error bodies through. The LAB needs a bounded, paged,
generation-fenced list of a file's declarations and left the route to Foundry.

Foundry has two read families on the orchestrator:

- the legacy `/v1/repos/...` routes above, kept for existing callers, and
- the product API under `/v1/product`, introduced for the browser (#432): typed response
  models, a required `generation_id`, one `ProductError` body with a closed set of codes, the
  evidence envelope, a published OpenAPI artifact (`frontend/openapi/product.openapi.json`) and
  contract fixtures. Its version is bumped with any schema change.

Declaration pages (#474, product API 0.5.0) were added to the product API only. They are in the open stack (#474, #475, #476), not yet merged or deployed.

## Decision

1. **External agents consume the product API.** The supported route for a file's declarations is
   `GET /v1/product/repos/{repo_id}/declarations`. The product API is the supported typed
   contract for every programmatic consumer, not only the browser; "browser-facing" describes why
   it exists, not who may call it.
2. **No separate repository navigation endpoint for per-file declarations.** A second namespace
   would carry the same generation, error and paging rules twice.
3. **The legacy family keeps its contracts and gains nothing new.** New read capability is added
   as additive product routes or fields with a product API version bump and a regenerated
   artifact, in line with the first-release plan.

## Consequences

- A consumer that today allows only the four legacy routes needs one more allowed route on its own
  side. Foundry does not instruct it to; the decision is communicated as information.
- A consumer obtains the generation it must pass from the `files` or `orient` responses.
- The product API has no inbound caller authentication, as before. Exposure beyond a trusted
  network remains pending the access-enforcement review in the frontend plan (#208 track); this
  decision does not change that.

## Not decided here

- **Per-file inventory status in the files listing** (the persisted `occurrence_count` and
  `occurrence_coverage`) is one additive way to tell which files have a verified inventory. It is not
  scheduled and would need its own issue and a product API version bump.
- **Files skipped by an extractor failure** are absent from the graph, so no navigation route can
  report them (#478).
- **A repository-wide inventory read** is not justified until the Phase 6 operational acceptance
  (#471) shows what bounded reads cost.

## Publication note, 2026-12-19

The [original record](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/87a366c1a8b009fe513a63bdde7fb342999416aa/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)
comes from [PR #482](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/482). The text above describes the decision
on December 4. Only the handoff link now points to the historical revision.
The declaration work subsequently merged, including [PR #475](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/475).
The [product contract](/frontend/openapi/product.openapi.json) includes declarations.
The [operational acceptance record](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471) remains separate.

**Outstanding reconciliation.** The [Spec 023 gate](/gate/templates/default.conf.template#L36-L39)
allows PeriAgent four legacy reads under `/v1/repos` (orient, source/files,
source/read and locate). It does not expose product declarations. This leaves
a gap between the supported client interface and the runtime's permitted reads.
Any reconciliation must preserve the repository restrictions and model-free
evidence boundary in [Spec 023](/specs/023-periagent-investigate-v1/spec.md)
([#439](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/439), [#519](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/519)).
The single-user access limits still apply. This record changes no routes,
permissions or deployment settings.
