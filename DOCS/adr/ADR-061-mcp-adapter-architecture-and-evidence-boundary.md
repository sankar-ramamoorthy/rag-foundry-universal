---
title: "ADR-061: MCP adapter architecture and external agent evidence boundary"
date: 2026-12-22
type: adr
status: accepted
tags: [adr, mcp, product-api, agents, authorization, phase-6]
related:
  - "[ADR-059: the product API is the supported interface for external agents](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[ADR-054: evaluation dataset isolation](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)"
  - "[ADR-053: source authority and provenance](/DOCS/adr/ADR-053-source-authority-provenance-model.md)"
  - "[ADR-055 supplement and source navigation contract](/DOCS/architecture/source-navigation-api.md)"
  - "[Product API access enforcement review](/DOCS/notes/20261124-product-api-access-enforcement-review.md)"
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[Issue #571](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/571)"
  - "[Tracking issue #570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570)"
---

# ADR-061: MCP adapter architecture and external agent evidence boundary

**Status: Accepted by the owner (2026-12-23).** The direction was set by the
owner on 2026-12-22 after an independent architecture review; this record is
the durable form. Roadmap: Phase 6 A, AG1.

## Context

External coding agents such as Claude Code and Codex can speak the Model
Context Protocol (MCP). ADR-059 made the product API the supported interface
for external agents. Nothing yet connects the two, and the first adapter will
send repository text to whichever model the client uses. Code is not yet
screened for secrets (#548), so the boundary between what Foundry holds and what
leaves it must be decided before the adapter exists, not discovered from it.

Three independent assessments agreed on the direction. Tool names, budgets, SDK
versions and package layout change more often than the points below, so they are
kept in the spec and plan, not here.

## Decision

1. **MCP is a consumer of Foundry's supported product API.** It reads only through
   the product contract of ADR-059. It does not import orchestrator logic, graph
   code, database models or ingestion internals, and it does not reach the
   investigation gate.
2. **Repository intelligence stays in Foundry's services.** The adapter holds no
   retrieval, graph or ranking logic and no copy of repository content.
3. **The adapter is independently packaged**: its own package in this repository,
   its own dependency lock, launched by the client. It is not a Foundry service and
   adds no listening port or Compose service.
4. **Initial operation is single-user, read-only and local stdio.** Any remote,
   shared or multi-user operation needs a separate access-control decision
   (the access enforcement review, #438 and #208).
5. **Every evidence-bearing operation is pinned to a generation.** The adapter never
   moves to a newer generation by itself.
6. **Repository access and source disclosure need explicit approval of a specific
   repository generation and a disclosure destination**, recorded by the operator
   outside the repository, and renewed for every new ingestion of the repository.
   This holds until the screening of ingested code (#548) is delivered and verified.
7. **MCP tools cannot cause generation or embedding.** No tool may invoke a model
   directly or indirectly. Ask and Investigate are not exposed.
8. **Evidence keeps its provenance, limits and authority.** Results preserve the
   envelope, nullable fields, source kind and digests Foundry returned, claim
   nothing of their own, and are refused rather than clipped.
9. **The adapter's origin is operator-supplied.** It comes from the approval
   record, has no default in code, and is the only origin contacted.

> **Proposed amendment (2026-12-25, [ADR-063](/DOCS/adr/ADR-063-mcp-approval-lifecycle.md); in force only when ADR-063 is accepted and the complete Phase 0 release of spec 031 ships).**
> Decision 6 keeps per-generation approval as an interim rule. ADR-063 replaces
> the one-file form of the record with a user-held store, permits listing
> approved repositories, and states what removing the interim rule requires.

## Consequences

- The product API and its MCP consumer evolve together in one repository, so drift
  between the published contract and the adapter can be caught in CI.
- A re-ingestion makes the approved generation stale. The operator must review and
  approve the new one before any further read. This is deliberate: ingestion and
  screening behaviour can change even when the source commit does not.
- A local process does not prevent a client from sending returned text to a hosted
  model. The approval record states the destination the operator accepted; it does
  not enforce it.
- Failures are authored by the adapter from permitted fields, and they keep both the
  adapter's recovery guidance and Foundry's original error code. Foundry's own stale
  errors carry the unapproved current generation under two different keys, so an
  allow-list, not a filter, protects the approval boundary.
- New read capabilities (symbols, relationships, trace, impact, retrieval) arrive
  as additive product routes first, then as tools, each with its own spec, as
  ADR-059 already requires.

## Constitution check

- Principle II ties service-to-service URLs to `shared/config/service_urls.py`.
  The adapter is not a Foundry service. It is an external client of the product
  API, like the browser frontend. Its origin comes from the operator's approval
  record and is never defaulted or hardcoded, consistent with the rule against
  personal addresses in code. This reading was accepted on 2026-12-22; no
  constitutional exception is needed.
- Principle III does not apply: the adapter changes no retrieval, ranking,
  chunking, embedding, prompt or generation behaviour, so no evaluation evidence is
  required for it. Principle VIII (test-guided development) applies in full: tests
  precede each tool and acceptance is by deterministic tests.
- Principle VII: this record references ADR-053, ADR-054 and ADR-059 and does not
  restate their rules.

## Alternatives considered

- **Call the legacy orchestrator routes.** Rejected: untyped, optional generation,
  contrary to ADR-059.
- **A Foundry-hosted MCP service in Compose.** Rejected for the pilot: a new
  listening surface for a single-user need, with no authentication to put in front.
- **A separate repository.** Possible later; it would split the contract from its
  consumer now.
- **Approving the repository rather than a generation.** Rejected while code is
  unscreened.

## Not decided here

- Tool names and counts after the first increment, and the shape of graph
  contracts (spec and issue per increment).
- Remote deployment and caller identity.
- Whether results may be cached by a client.
