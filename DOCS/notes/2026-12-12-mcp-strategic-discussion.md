---
title: "Three ways agents could use Foundry through MCP"
date: 2026-12-12
recorded: 2026-12-19
type: note
status: exploratory
source: "Owner recollection of the December 12 discussion, supplied December 19"
tags: [mcp, external-agents, strategy]
related:
  - "[Four horizons](/DOCS/strategic-index.md)"
  - "[External agent API](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[Investigation responsibilities](/specs/023-periagent-investigate-v1/spec.md)"
---

# Three ways agents could use Foundry through MCP

The owner recalled three complementary uses for the Model Context Protocol
(MCP). This record preserves the discussion. It sets no tool names, schemas,
implementation order or access policy.

| What the calling agent needs | Possible interface |
| --- | --- |
| A precise fact for its own investigation | Fine-grained developer and structural tools to locate a declaration, read a range, inspect callers or explore impact candidates. |
| Evidence for a question | Consolidated knowledge retrieval that returns relevant evidence together with source identity, citations and known gaps. The caller can reason over that evidence itself. |
| Help carrying out an investigation | Delegate a bounded question. Submit the investigation, check status by polling, retrieve the result or request cancellation. |

Foundry remains the persistent intelligence and evidence platform. PeriAgent
remains an investigation runtime. MCP would be an additional way for clients
such as Claude Code and Codex to use the versioned [product API](/frontend/openapi/product.openapi.json).
The [accepted API decision](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)
continues to govern the interface. The discussion grants no direct runtime
access and leaves the current gate unchanged.

The [Phase 6 roadmap](/DOCS/audit/07-Roadmap.md) describes a narrower
read-only AG1 pilot. Delegation introduces run state, possible inference
cost and cancellation. Its inclusion here does not expand that pilot or
authorize execution. The [agent evaluation question](/DOCS/notes/2026-11-12-strategy-notes/06-Agent-Use-Cases-and-Issue-Evaluation.md)
still applies. Does the same agent perform better with Foundry on comparable
tasks and matched revisions?
