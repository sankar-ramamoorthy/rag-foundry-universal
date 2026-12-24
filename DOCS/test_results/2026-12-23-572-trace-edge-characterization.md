---
title: "#572: what the stored graph and traced_path do with edges (characterization)"
date: 2026-12-23
type: test_result
status: current
summary: "Characterization only: which edges survive persistence and the current trace walk, and what that means for the MCP-2 relationships and trace contracts. No behaviour was changed."
tags: [mcp-2, trace, characterization, relationships]
related:
  - "[Spec 028](/specs/028-mcp-structural-navigation/spec.md)"
  - "[S0 report](/DOCS/test_results/2026-12-23-578-s0-foundations.md)"
---

# #572: edge preservation and trace versus direct adjacency

Phase 6 A, tracking #570. **Characterization and testing only.** No change to the
traversal, `coverage`, an API contract or extraction. Tests:
`rag_orchestrator/tests/test_trace_edge_characterization.py` (17, passing against
current behaviour). Persistence facts come from the S0 characterization
(`ingestion_service/tests/api/test_symbol_persistence_characterization.py`, T001)
and a direct probe of the assembler on a synthetic repository.

## Findings

Each row says what is preserved, what is dropped, and whether it is a defect against an
existing contract (spec 011, ADR-032) or only a property.

| Fixture | Stored graph | `traced_path` | Defect or property |
|---|---|---|---|
| Diamond (A to B, A to C, B to D, C to D) | all four edges | D appears once, attributed to B; the C to D edge is absent | Property. A breadth-first first-discovery tree, by design for an ordered path. Direct adjacency must be a separate operation. |
| Two types, one pair | both edges | one hop; the reported type is whichever type the stored rows were inserted first | **Property with a hazard.** Attribution depends on storage insertion order, not a rule. MCP-2 trace must define a documented, storage-independent order (spec FR-031). |
| Self-loop | kept, with its call sites | dropped (the start is already visited) | Property. Direct adjacency must list it. |
| Cycle | all edges | terminates; the closing edge is not reported | Property. |
| Repeated call sites | one record per (from, to, type) with the sites in one list, repeats kept (`[28, 28, 29, 29]`, count 4) | evidence copied onto the hop in recorded order | Preserved. No cap exists today (spec D6 adds a declared cap with the exact count). |
| Reverse traversal | stored orientation | the hop carries the stored forward edge's evidence; the hop has no from/to, only the parent | Property. The orientation must be inferred from `direction`; the MCP-2 records carry `from_id`/`to_id` explicitly. |
| External symbol | a placeholder node `EXTERNAL_SYMBOL:<name>` | a hop **and** a gap note with fixed text; the placeholder consumes the node allowance | Property today. With 40 placeholders and 3 code callees at `max_nodes` 12 every returned hop is a placeholder (they sort before paths) and the callees are lost. MCP-2 trace keeps placeholders outside the allowance (spec FR-033, acceptance C2). |
| No edge versus unresolved | nothing recorded versus a placeholder | no hop and no gap versus a hop and a gap | Property. A missing relationship is not a gap; only a recorded unresolved name is. |
| Node cap and depth cap | not applicable | `truncated` and `depth_limited` are independent; reaching the cap exactly is not `truncated` | Accurate as designed. |
| Depth-one trace versus adjacency | not applicable | equal for one type without loops; differs with self-loops or several types | Property. |

Declaration occurrences versus identities (T001, already pinned): same-named
definitions collapse into one graph node, so a node is one of several occurrences, not
proof of a unique definition (the reason spec 028 FR-014 refuses `verified_range` without a complete
inventory scan).

None of these is a defect against spec 011 or ADR-032: `coverage` describes traversal
against the configured caps, and the trace walk was built as an ordered first-discovery
path. The mismatch is only that **direct adjacency was never offered**.

## Recommendation (not a change)

1. `relationships` is a separate operation from `trace`. It enumerates stored records,
   not a tree: keeps both diamond edges, self-loops and every type, in a storage-independent order.
2. Reuse nothing from `traced_path`'s attribution. The first-discovery rule in spec FR-031
   (relation types alphabetical, neighbours in identity order) replaces insertion order.
3. Placeholders are gaps outside the node allowance (FR-033, C2).
4. Report resolution per target (FR-050) so a placeholder is "unresolved name", never
   "external dependency".
5. Declare and flag the call-site cap (FR-025); do not clip silently.

The legacy `traced_path` is left as is; any change to it is a separate issue.
