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
  - "[Handoff and review, section 13](/DOCS/notes/2026-12-03-phase-6-declaration-occurrence-handoff-and-review.md)"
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
