---
title: "ADR-063: MCP approval lifecycle"
type: adr
status: proposed
summary: "Approved in principle 2026-12-25; amended for final acceptance"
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
   or renews an approval, and no automatically answered prompt may. This
   requirement applies to the MCP interface and the supported approval workflows.
   It is not independently authenticated human presence: a process with the
   user's unrestricted operating-system rights can act as the user.
2. **Repository authorization and snapshot identity are separate.** An
   authorization says what may be disclosed for a repository and which generation
   is currently permitted. A snapshot (repository and generation) is immutable.
   Renewal changes the permitted generation; it never silently advances an
   existing evidence reference to another one.
3. **Approvals are a user-held store**, read on each call, fail closed, with an
   audit record of changes. The adapter remains the enforcement point.
4. **Approved repositories may be listed, within the effective approval scope of
   the current adapter registration**, not the whole store. Others are never
   named or confirmed. Restrictions and client binding narrow that scope; a
   client's reported name is not authentication.
5. **Every tool has a disclosure class**; an unclassified tool is denied, and a
   new class needs a new grant.
6. **The adapter is released and installed independently** of Foundry deployments.
7. **Per-generation approval is interim.** Removing it requires both secret
   screening released and verified (#548), and a new ADR covering changed
   ingestion behaviour and the disclosure risk that screening does not remove.
   Meeting the first does not decide the second.
8. **These controls are not access control** for Foundry. Authentication (#208)
   is a strategic dependency for shared or remote use and for managing approvals
   in the Foundry UI, which is a roadmap objective. Phase 0 adds none.

ADR-061 decisions 1 to 5 and 7 to 9 are unchanged.

## Activation

Accepting this record records the decision. The behaviour it changes takes effect
when the complete Phase 0 release of spec 031 ships, not before.

## Consequences

- Revocation cannot recall evidence already disclosed to an external client or
  model.
- One session can read several repositories approved for it, which is wider than
  one per process.
- A process with the user's operating-system rights can still write the store, as
  it can write today's file.
- Two approval forms exist until legacy files are retired.

## Not decided here

- Where approvals live once the Foundry UI manages them, and how callers are
  identified.
- How a machine other than the Foundry host reaches Foundry.
- Any change to the interim rule of decision 7.
