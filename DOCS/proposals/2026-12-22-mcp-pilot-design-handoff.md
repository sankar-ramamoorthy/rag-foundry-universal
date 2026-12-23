---
title: "Foundry MCP pilot: proposed design handoff (Codex)"
date: 2026-12-22
type: proposal
status: proposed
summary: "Codex's proposed design for the first MCP increment (five read-only tools over product API 0.11.0). A proposal pending owner approval; it grants no implementation, publishing, deployment or inference authority. Spec 027 records the requirements derived from it."
source: "Prepared by Codex at design reference 0e86ce2 and supplied by the owner on 2026-12-22. Body below is verbatim."
tags: [mcp, product-api, ag1, proposal, issue-571]
related:
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[Issue #571](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/571)"
  - "[Issue #570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570)"
  - "[Assessments note](/DOCS/proposals/2026-12-22-mcp-architecture-assessments.md)"
  - "[ADR-059](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
---

﻿# Foundry MCP pilot | Proposed design handoff for Claude Code

Design reference [0e86ce2](https://github.com/sankar-ramamoorthy/rag-foundry-universal/tree/0e86ce2963b141907a7e8f6a5436a9b089ec0ef9). Pending owner approval. This brief grants no implementation, publishing, deployment or inference authority. Read CLAUDE.md and check the target commit before implementation. Keep the existing evaluation separate.

## Responsibilities

Owner approves scope, repository access, model destinations and release. Codex owns the proposed tool contracts, sequencing, acceptance criteria and exceptions. Once authorized, Claude Code owns implementation, packaging, fixtures, tests, setup instructions and completion evidence. Resolve routine engineering choices locally. Return for a design decision if a change expands access, adds a Foundry endpoint or alters the evidence contract.

## First milestone increment

Prove interoperability and faithful evidence delivery in a single-user stdio process. Use the supported product API 0.11.0 per ADR-059. One operator-chosen repository is enough. Configure its alias and UUID outside the repo. No need to enumerate other repositories. Never expose raw HTTP, local files, gateway controls, Ask, Investigate or implicit model calls. Keep the adapter independent of ingestion, graph internals and the investigation gate.

| Tool | Inputs in addition to scope | GET below /v1/product/repos/{repo_id} | Required result |
|---|---|---|---|
| open_repository | Optional configured alias, no prior scope | /readiness | repo_id, ready generation_id, nullable commit_sha |
| orient_repository | None | /orient | Counts, language and service hints, manifests, gaps, heuristic fields |
| find_files | Explicit glob, limit 20 by default, max 50, opaque cursor | /files | Original case paths, availability, reasons, line counts, next_cursor |
| list_declarations | Exact path, limit 20 by default, max 64, opaque cursor | /declarations | Occurrences, owner ordinals, nullable lines, coverage, reason, scope, next_cursor |
| read_source | Exact path, one-based start default 1, inclusive end default start + 79, max 200 lines | /source | Exact unmodified text, actual bounds, representation, source_kind, digests, total_lines, complete_file, next_start_line |

All calls after open require explicit repo_id and generation_id. Pin reads to the approved generation. Pass both line bounds explicitly. Describe * as matching within one component, ** as recursive when a complete component. Prevent users from confusing files with symbol search. Preserve evidence envelopes and nullable fields. Distinguish source text, declared configuration and documentation. No inferred claims.

## Guardrails and recovery

- Fixed trusted origin, no redirects, no arbitrary headers or URL overrides. Validate client inputs and matched upstream IDs, path, envelope and returned text digest. Require approved repository snapshot and client/model disclosure destination. Local stdio does not prevent hosted transmission. Deny unapproved scope without discovery leakage. Withheld content stays withheld.
- No implicit upgrade to current generation. Stop on stale, require explicit reopen and reauthorization when applicable. No mixed-generation citation sets. Bind page continuations to the same scope and filters. Do not treat partial or unavailable as verified empty.
- Structured outputs plus compatible text. Start with 24 KiB evidence and 64 KiB serialized total budgets. On overflow return actionable limits, never clipped source or skipped rows. Test escaped Unicode and a single huge line. Report invalid ranges for explicit reads of empty files faithfully.
- Preserve product error codes and safe recovery hints. Handle framework validation and transport errors separately. Withholding may look like 503. No automatic retries. Bound requests, support cancellation, reserve stdout for protocol, avoid logging paths, text, secrets or cursors.

## Implementation order once authorized

1. Confirm issue, branch base and exact client versions. Start with failing tests against synthetic fixtures matching frontend/openapi/product.openapi.json. Record intended package location and locked SDK choice. Build typed product reads and denial tests.
2. Wire the five tools. Record every upstream method and path with a fake. Demonstrate no write, generation, embedding or provider access. Exercise both clients for tool discovery and calls under approved conditions. Report any untested client explicitly.
3. Exercise nested HTTPX-style transport discovery, duplicate filenames, off-page owners, stale turnover, withheld files, malformed upstream data, wrong hashes and a citation across contiguous pages versus a one-line gap. Test a direct 494-571 reread. No access to the external verifier needed.
4. Provide exact setup, test commands, results, outstanding risks, commit and CI evidence. A smoke test proves interoperability only. For AG1, separately approve a matched comparison with and without MCP, same snapshot, permissions, model and budget. Report correctness, citation validity, calls, latency and bytes per client. Follow ADR-054.

## Follow-on design, outside pilot scope

The Linux Claude report describes an HTTPX trace that completed its traversal with eight gaps. Spec 011 defines completion by caps, consistent with rag_orchestrator/src/core/envelope.py graph_coverage. Preserve that meaning. Separately expose unresolved targets, known external boundaries, unclassified external placeholders, extraction scope and unknown denominators. Do not turn a count of external symbols into a resolution failure rate.

Test a self-loop and two relation types connecting the same nodes in both directions. Compare stored edges, depth-one trace and direct adjacency. Test a diamond at depth two. The visited-node check in rag_orchestrator/src/retrieval/trace_impact.py can drop alternate edges. Preserve original edge direction. Determine what survives persistence before promising call-site detail.

For a graph release, compare structured disambiguation of exact and duplicate names against full repository symbol lookup. Require explicit generation on any new product trace or impact projection. Treat impact as candidate effects. Keep embedding retrieval opt-in and dependent on measured need. No new endpoints approved.
