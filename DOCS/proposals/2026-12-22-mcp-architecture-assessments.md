---
title: "MCP architecture assessments: what three independent reviews agreed and found"
date: 2026-12-22
type: proposal
status: recorded
summary: "Reconciliation of three independent architecture assessments of the Foundry API surface for the planned MCP server (Claude Code on Windows, Claude Code on Linux, Codex), the staging adopted from them, verified facts, and open decisions. Tracked by #570; the first increment is #571 and spec 027."
source: "The Windows Claude assessment was written by the same session that wrote this document (commit 0e86ce2). The Linux Claude and Codex findings are second-hand: from the owner's pasted comparison and Codex's design handoff. Their full reports are held by the owner and are not in the repository."
tags: [mcp, product-api, ag1, assessment, issue-570]
related:
  - "[Tracking issue #570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570)"
  - "[MCP-1 issue #571](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/571)"
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[ADR-061 (draft)](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md)"
  - "[Codex design handoff](/DOCS/proposals/2026-12-22-mcp-pilot-design-handoff.md)"
  - "[2026-12-12 MCP discussion](/DOCS/notes/2026-12-12-mcp-strategic-discussion.md)"
  - "[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[httpx run analysis](/DOCS/notes/2026-12-22-httpx-investigate-run-analysis.md)"
---

# MCP architecture assessments

Recorded so that the design work does not depend on any one session. Nothing here
is a decision unless it says the owner made it.

## 1. The three assessments

| Assessment | Commit | Evidence |
|---|---|---|
| Claude Code, Windows | `0e86ce2` | Source reading |
| Claude Code, Linux | `bd069d0` (deployment at `5447707`) | Source reading plus live HTTP and SQL diagnostics |
| Codex | `0e86ce2` | Source reading and an HTTP inventory |

The commits differ only in evaluation documentation. Linux live observations came
from a deployment on an older commit than the one it read, so they describe the
deployment, not necessarily the newer source.

## 2. Where they agreed

- Use the supported product API (ADR-059); the MCP server is a thin read-only adapter.
- Require an explicit generation on every read, and an explicit repository allow-list.
- Keep Ask and Investigate out of the first release.
- Add product-API trace and impact with structured ambiguity later, generation-fenced.
- Do not wait for a perfect API: release a first adapter and let use shape the rest.
- Improving static call resolution, and retrieval without generation, come later.

## 3. Where they differed

| Topic | Windows Claude | Linux Claude | Codex staging |
|---|---|---|---|
| Symbol search | near-term | before V1 | MCP-2 |
| Coverage wording | general improvement | V1 defect | follow-on design |
| File discovery and locate | separate tools | one tool | locate is not in the pilot |
| Generation selection | optional, echoed | explicitly required | explicitly required |
| Workflow prompt | defer | include one | none in the pilot |

The staging below is Codex's proposal. The owner has not ruled on the symbol-search
timing.

## 4. Adopted staging (proposed)

| Increment | Scope |
|---|---|
| MCP-1 | Single-user stdio pilot, five read-only tools over product API 0.11.0 (#571, spec 027) |
| MCP-2 | Symbol discovery and graph intelligence |
| MCP-3 | Retrieval without answer generation |
| MCP-4 | Matched with/without-MCP comparison with real coding agents (the AG1 gate) |

Working arrangement the owner described: Codex owns design, contracts and
acceptance criteria; Claude Code implements and tests; the owner approves scope,
repository access, model destinations and release.

## 5. Findings kept for later design (none scheduled)

**Verified by reading source at `0e86ce2`:**

- The product API has no trace, impact or evidence route. They exist only under the
  legacy `/v1/repos/{id}/...` family, without a generation input, and ambiguity is
  a prose 409. (`rag_orchestrator/src/api/v1/routes.py`)
- `locate` matches paths only, and the source-navigation contract excludes symbol
  lookup and code search. There is no cancel route for investigations in the
  product API although the runtime has one.
- `traced_path` records an edge only when its target is first visited, so a trace
  is a breadth-first tree, not every edge. A diamond's second path, or a second
  relation type between the same two nodes, is not returned
  (`rag_orchestrator/src/retrieval/trace_impact.py`, `traced_path`). Whether that
  is a defect depends on what the contract promises; it needs a test first.
- Compose publishes all service ports on loopback by default. The 2026-11-24 access
  review still says every interface; the no-authentication finding stands.
- `DOCS/architecture/source-navigation-api.md` says two endpoints; there are three.

**Reported by the Linux session (second-hand, live deployment):**

- In the indexed httpx repository, 2,879 of 3,376 CALL edges (85.3%) target external
  symbols, and 928 of 1,276 (72.7%) inside `httpx/`. These include legitimate
  third-party and built-in targets, so they are not a failure rate.
- `client.request(...)` and `transport.handle_request(...)` were confirmed as
  unresolved receiver-dependent calls. That is an extraction limitation, separate
  from the investigation agent's navigation shortfall in #565.
- A trace returned `coverage: complete` with eight gap notes.

**Reading of that last point.** `coverage` in the envelope describes traversal
against the configured caps (spec 011), which is correct as defined. It does not say
whether relationships were resolved. A later graph design should expose both
dimensions, and should separate known external boundaries, unclassified external
placeholders and unresolved internal targets, with an explicit unknown denominator.

## 6. Decisions since this was written

Codex's architecture review of spec 027 (2026-12-22), relayed by the owner, decided:
five tools in MCP-1; symbol discovery first in MCP-2, with direct relationships, trace
and impact; evidence retrieval and text search in MCP-3 subject to demand; approval of a
specific generation (renewed on every re-ingestion); `encode/httpx` as the first
development repository, after credential review, with no hosted transmission
authorized; a separate `mcp_server/` package, Python 3.12, the official MCP Python SDK,
local stdio; ADR-061; and an evaluation protocol defined before implementation and
executed as MCP-4. These supersede the corresponding open items below.

## 7. Open decisions (as first written)

- Whether symbol discovery belongs in MCP-1, MCP-2, or ahead of both.
- Approval granularity: the repository, or a specific generation or commit.
- Which repository, and which model-disclosure destination, the operator approves,
  given that code is not yet screened for secrets (#548, parked).
- Where the adapter lives, which protocol SDK it uses, and whether it needs an ADR.
- The roadmap AG1 checklist asks for the agent comparison to be defined before the
  integration is built; spec 027 treats MCP-1 as an interoperability pilot and MCP-4
  as the value gate. The owner confirms that reading.
