---
title: "MCP-2 S2 (#578): relationships route, get_relationships tool, page-size measurement"
date: 2026-12-23
type: test_result
status: current
summary: "Synthetic-fixture evidence for the independent review that gates S3: direct typed edge enumeration (product API 0.13.0), the get_relationships tool, mutation checks and the measured page-size ceiling"
tags: [mcp, mcp-2, structural-navigation, relationships]
related:
  - "[Spec 028](/specs/028-mcp-structural-navigation/spec.md)"
  - "[Tasks](/specs/028-mcp-structural-navigation/tasks.md)"
  - "[S1 report](/DOCS/test_results/2026-12-23-578-s1-symbols.md)"
  - "[#572 characterization](/DOCS/test_results/2026-12-23-572-trace-edge-characterization.md)"
---

# MCP-2 S2: `relationships` and `get_relationships`

Issue #578 (tracking #570), Phase 6 A. Spec 028 slice S2, tasks T030 to T032.
**Synthetic fixtures only.** No live repository, hosted model, evaluation or push.
Stop for independent review at T033 before S3.

## 1. What was built

- T030: #572 characterization tests (17) and note, before the contract was frozen. Finding that shaped S2: the trace walk attributes a two-type pair to whichever type was inserted first, drops self-loops and the second inbound diamond edge, and lets placeholders eat the node allowance. `relationships` shares nothing with it.
- T031: pure enumeration in `product_graph.py` (`resolve_anchor`, `enumerate_relationships`, `describe_edges`): stored orientation, order by (type, from, to) independent of storage order, whole-edge removal for a withheld endpoint before counting and paging (boolean flag only), a fixed per-type evidence allow-list, no synthesised evidence, 64-item caps with exact counts, resolution from stored node facts, duplicate triples reported with an exact count, a bound on the visible edge set.
- T032: route `GET /v1/product/repos/{repo_id}/relationships` (product API 0.13.0): keyset cursor bound to operation, repository, generation, anchor, direction and type set; same budget structure as `symbols` (graph wait, enumeration, commit lookup, final generation recheck never skipped); absent, placeholder, import, Markdown, configuration and withheld anchors give one constant `not_found` body. Adapter tool `get_relationships` (seven tools), strict models, FR-084 consistency checks (orientation, ordering, resolution against the target, evidence shape and counts, paging), wrapped cursor, approval gate shared with `find_symbols`.

## 2. Results at this working tree

| Check | Result |
|---|---|
| New orchestrator tests (characterization 17, enumeration 46, route 50) | all pass |
| Orchestrator unit selection (`-m "not integration and not docker"`) | 1224 passed (was 1106) |
| `mcp_server` full suite | 483 passed, 12 skipped (live-Foundry ones) |
| Frontend `vitest`, `tsc --noEmit` | 99 passed, clean |
| Artifact and fixtures | `product.openapi.json` 0.13.0, hash re-pinned, five `relationships_*` fixtures asserted equal to real route output |
| `scripts/check_private_addresses.py` | rc 0 |

Mutation checks (each reverted afterwards): removing the endpoint visibility filter fails 12 tests; removing the sort, 14; returning raw metadata instead of the allow-list, 21; removing the adapter's orientation check, 1; removing its evidence check, 6.

## 3. Page-size ceiling (measured through the real route)

120 incoming CALL edges to one anchor, limit 10, 25 and 50, JSON bytes of the `edges` array against the 24 KiB evidence budget:

| Case | Bytes per edge | 50 edges | Largest page that fits |
|---|---|---|---|
| Typical (short paths, 1 to 2 sites) | 387 | 18.9 KiB | 50 |
| Long identities (about 100-character paths, 3 sites) | 530 | 25.9 KiB (over) | 46 |
| Worst (long identities, 64 sites on every edge) | 903 | 44.1 KiB (over) | 27 |

The maximum stays 50 and the default 10 fits every measured case (9.0 KiB at the worst). A page over budget is refused by the adapter with the largest limit that fits; a single edge over budget is reported with no advice to shrink. Windows workstation, synthetic data; nothing here is a product limit.

## 4. Contract reconciliations (recorded in the spec files)

- IMPORTS and INHERITS lists are capped at 64 with exact counts and flags (`imports_truncated`, `base_count`, `bases_truncated`), like call sites, so one edge's size is bounded.
- `stored_record_count` is exact: the loader now records `duplicate_counts`.
- The hub bound (20,000) counts visible edges so a limit never discloses a withheld edge.
- Unrecorded evidence is absent in the response, not null.
- A missing or mistyped query parameter is answered 422 by the framework on every product route; the adapter never sends one.

## 5. Review findings on 8f6a08e and their fixes

Codex accepted the architecture, the #572 inclusion, API 0.13.0 and the contract decisions, and raised four findings. Each has regression tests that fail on the previous code (12 adapter and 8 orchestrator tests) and pass now.

| Finding | Fix |
|---|---|
| A file such as `EXTERNAL_tools.py` was refused as a placeholder (the adapter tested the `EXTERNAL_` spelling) | A placeholder is a target with no path and the stored `EXTERNAL_SYMBOL:` or `EXTERNAL_MODULE:` prefix; a node with a path is ordinary. The fake and the route tests use such a file as an anchor, a source and a target. |
| Upstream evidence validation was too weak | Refused: lists over the 64 cap (flagged or not), null evidence fields (an unrecorded field must be absent), an anchor-side path that is not the anchor's own path (a mere prefix of the identity, as in `docs/a#b.py#Foo.bar`), incomplete or inconsistent list, count and flag groups, empty names, and a far-end placeholder as a source. |
| Recovery advice ignored the complete-response budget and single edges | `budget.fitting_advice` measures the first N edges against the evidence budget AND the complete response as written (real request id, worst-case continuation). A quote-heavy page that fits 24 KiB of evidence but not 64 KiB now gets a limit that delivers (tested by calling with it); a page of one, or whose first edge alone is too large, gets no advice to shrink. |
| Validation of a large stored list ran on the serving event loop | `describe_edges` runs in a worker thread inside the request deadline, and only the part of a stored list that can be returned (at most 64 items) is inspected; the exact count is the list's length. A 150,000-site edge is described in well under 2 s and reports the exact count. An item past the cap is neither returned nor examined, which is stated rather than hidden. |

Checks after the fixes: orchestrator unit selection 1235 passed; `mcp_server` 518 passed, 12 skipped; ruff clean; private-address check rc 0.

## 6. Open for review

- Whether IMPORT records (never edge targets today) should map to `indexed_target`; they do, as stored nodes of the generation.
- The 20,000-edge hub bound is a development default, not measured against a real repository.
- Nothing about real data: the HTTPX rows and real-client checks remain unauthorised.
