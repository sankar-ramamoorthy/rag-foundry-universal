---
title: "ADR-063: MCP approval lifecycle"
type: adr
status: proposed
date: 2026-12-25
tags: [mcp, approval, disclosure, usability]
related:
  - "[ADR-061](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md)"
  - "[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[Spec 031](/specs/031-mcp-approval-lifecycle/spec.md)"
  - "[Proposal and alternatives](/DOCS/proposals/2026-12-25-mcp-approval-lifecycle.md)"
---

# ADR-063: MCP approval lifecycle

## Context

ADR-061 requires approval of a specific generation and destination, recorded by
the operator. The pilot's form of that record makes routine use expensive. On
2026-12-25 the owner made friction reduction a first-class product requirement,
without weakening the controls.

## Decision (proposed)

1. **The client may ask; only the user grants.** No MCP operation creates, widens
   or renews an approval, and no automatically answered prompt may.
2. **Approvals are a user-held store**, read on each call, fail closed, with an
   audit record of changes. The adapter remains the enforcement point.
3. **Approved repositories may be listed.** Others are never named or confirmed.
4. **Every tool has a disclosure class**; an unclassified tool is denied, and a
   new class needs a new grant.
5. **The adapter is released and installed independently** of Foundry deployments.
6. **Per-generation approval is interim.** Removing it requires both secret
   screening released and verified (#548), and a new ADR covering changed
   ingestion behaviour and the disclosure risk that screening does not remove.
   Meeting the first does not decide the second.
7. **These controls are not access control** for Foundry. Authentication (#208)
   is a strategic dependency for shared or remote use and for managing approvals
   in the Foundry UI, which is a roadmap objective.

ADR-061 decisions 1 to 5 and 7 to 9 are unchanged.

## Consequences

- One session can read several repositories approved for it, which is wider than
  one per process.
- A process with the user's operating-system rights can still write the store, as
  it can write today's file.
- Two approval forms exist until legacy files are retired.

## Not decided here

- Spec 031's open decisions OD1 to OD4.
- Where approvals live once the Foundry UI manages them, and how callers are
  identified.
- Any change to the interim rule of decision 6.
