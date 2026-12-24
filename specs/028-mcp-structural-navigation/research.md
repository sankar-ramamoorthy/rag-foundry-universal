# Research and decisions: MCP-2 structural navigation (spec 028)

**Status**: DRAFT for owner review. Issue #578; tracking #570; characterization #572.

Evidence below was read from the code at `dec99ea` (main after MCP-1), and one throwaway probe run in the scratch area (not committed; #572 will pin these behaviours with tests). HTTPX figures are the supplied characterization as quoted in the proposal; they were not rerun and are development examples only.

## 1. What the code establishes

| # | Finding | Where | Consequence |
|---|---|---|---|
| E1 | The legacy trace discovers each node once and skips visited targets before recording any edge. Probe: a diamond A to B, A to C, B to D, C to D traced from A yields hops B, C, D with D attributed to B only; the C to D edge is absent. | `rag_orchestrator/src/retrieval/trace_impact.py`, `traced_path` | Trace cannot stand in for adjacency. `get_relationships` reads edges directly. |
| E2 | Probe: a self-loop A to A is dropped; two relation types between one pair yield one hop whose type is whichever relation map key was inserted first (`CALL` then `INHERITS` gives CALL; the reverse insertion gives INHERITS). | `traced_path` iterates `edges.items()` (insertion order) | Result depends on stored row order. The product trace must fix the type order itself. |
| E3 | Probe: external placeholders are recorded as hops and consume `max_nodes`. With two placeholders and one code callee and `max_nodes=2`, the code callee was never reached and `truncated` was true. Placeholders also sort before lowercase paths (`EXTERNAL_` uppercase), so they are visited first. | `_record_hop`, sort key `canonical_id` | A node cap can be spent on unresolved names. The product trace counts them separately. |
| E4 | `EXTERNAL_SYMBOL:<name>` is one node per spelled name for the whole repository, created for unknown or builtin callees and also when a bare name has more than one global candidate ("ambiguous: surface as external instead of guessing") and for unresolved `self.x`. `EXTERNAL_MODULE:<root>` is created for any import that did not resolve to an indexed module. | `graph_assembler.py` (`_resolve_call_site`, `_resolve_attribute_call`, `_external_symbol_node`, `_resolve_import_target`) | A placeholder is not an external dependency. A reverse walk from a placeholder would join callers from unrelated files and receivers. Placeholders are never anchors. |
| E5 | CALL, IMPORTS and INHERITS edges are aggregated per (from, to) pair at assembly. CALL metadata is `confidence` (maximum over sites), `call_sites` (line numbers, repeats kept) and `count`; IMPORTS is `imports` pairs and `count` (file to module edges); INHERITS is `bases` and `confidence`; OVERRIDES is `method_name`; DEFINES is empty. | `graph_assembler.py` lines near 340, 505, 590, 700 | Whitelists are small and known. IMPORTS anchors are file nodes, so files from `find_files` must work as anchors. |
| E6 | CORRECTED in S0. The relationship table DOES carry `UNIQUE (from_document_id, to_document_id, relation_type)` (`uq_document_relationship`, migration 20260201) and the persister inserts with `ON CONFLICT DO NOTHING`, so the first record wins and a duplicated stored triple cannot arise through persistence (characterization test). The in-memory graph still keeps one metadata entry per triple, so a duplicate in an export built any other way would silently overwrite. | `migrations/versions/20260201_add_document_relationships_table.py`; `CodebaseGraphPersistence`; `CodebaseGraph.add_edge` | Duplicate detection at load stays as cheap defence in depth (reported, never merged) but is no longer an expected condition. A side effect worth knowing: when the assembler emitted two records for one triple, the later one is dropped at persistence without notice. |
| E7 | The graph export selects canonical id, relative path, title, `doc_type` and provenance. It omits `symbol_path`, `start_line`, `end_line`. The orchestrator validates `title` and `doc_type` and then drops them; `Node.lineno` is never set. | `ingestion_service/src/core/db_utils.py` `get_full_graph_for_repo`; `codebase_queries.py` `load_graph_for_repo` | Neither kind nor a verified location is on a cached node today. The smallest fix is three additive, nullable export fields. |
| E8 | **Corrected after review of `16d774a`.** Nodes persist a verified inclusive range (`start_line`, `end_line`, issue #412, NULL when unverified) but **not** a symbol path: `_lower_symbol` and `_lower_import` build the identity from the symbol path and return no `symbol_path` key, persistence reads `node.get("symbol_path")`, so the column is NULL for every node (characterized against a real build, real persistence and the real export, `ingestion_service/tests/api/test_symbol_persistence_characterization.py`). `artifact_type` (CLASS, METHOD, ...) is on the entity and not persisted. `doc_type` for code is a language type (`python source`). File nodes carry `occurrence_count` and `occurrence_coverage`. Same-named definitions collapse into one node whose range is the last definition in Python and the first in Java; exported TypeScript declarations have no verified range. | `shared/models/document_node.py`; `graph_assembler._lower_symbol`; `codebase_persistence.py`; characterization test | The symbol path is derived from stored path and identity and verified by reconstruction (D11). A stored range never proves a unique definition. Kind exists only in the declaration inventory. The code-symbol predicate uses stored `doc_type` and stored `relative_path`. |
| E9 | The declaration inventory entry is (qualified name, kind, owner ordinal, span) per occurrence in 64-entry blocks, read per file with a scan budget. | `ingestion_service/src/core/declaration_navigation.py` | Overload and redefinition detection needs the file's inventory; it is a per-file bounded read, not a graph property. |
| E10 | Existing product reads (`files`, `declarations`, `source`) are bounded ingestion snapshot reads with a budget, called from orchestrator routes that return the product error vocabulary and echo the pin. The graph path (`get_cached_graph_with_generation`) checks freshness on every call, caches one validated graph per repository (LRU by repository count only), loads the whole export through a blocking `requests` call with a 70 second read timeout, and has no admission bound on size. Cache miss loads are not single-flight. | `codebase_utils.py`; `codebase_queries.py`; `source_routes` usage in `product_routes.py` | A new product operation over the cache inherits the cold-load risks; the admission bound, single-flight load and threadpool are required work, not polish. |
| E13 | `get_cached_graph_with_generation` resolves the current generation itself and passes it as `expected_generation_id` to the loader. A caller that checked generation G1 beforehand and then calls it can, after a turnover, receive G2's graph labelled G2; only a caller comparison would notice. Counts read for G1 would not describe G2. | `codebase_utils.get_cached_graph_with_generation` | Admission and materialisation need one explicit generation (D2, FR-060). |
| E14 | `file_content_hashes` identifies file-level nodes by `symbol_path IS NULL`, which today selects every node (symbol and placeholder ids come back with a None hash). Only the `deleted` count in a log line consumes the extra entries. Not changed here; recorded so a future `symbol_path` backfill is not made casually. | `ingestion_service/src/core/db_utils.py`; `codebase_ingest.py` | One reason D11 derives instead of populating. |
| E11 | The MCP adapter's per-request deadline is 20 seconds; the export deadline is 60 seconds and the graph read timeout 70. A cold load can finish after the adapter has given up. | `mcp_server/src/foundry_mcp/client.py`; `db_utils`/`codebase_queries` | Needs the bounded wait in D2. #270 (an unexplained 120 second graph export timeout on one repository) is a standing reason not to promise large repositories. |
| E12 | The product error vocabulary and the MCP allow-list are closed sets. Stale errors carry the current generation under `current_generation_id` (orient) or `generation_id`/`expected_generation_id` (source reads); the adapter drops all of them. | `product_routes.py`; ADR-061 | New routes follow the same shapes; the adapter's allow-list needs no widening for them but needs the new `resource_limit`/`unavailable` hint field handled (D2). |

HTTPX reported scale (development example, not a limit): 2,915 nodes, 3,376 CALL, 1,578 DEFINES, 344 IMPORTS, 81 INHERITS, 55 OVERRIDES, 3 DOCUMENTS edges; 23 of 23 selected symbols had stored ranges, all under partial declaration coverage; 20 call-site locations cross-checked.

## 2. Decisions (each with alternatives; the owner confirms or redirects)

### D1. Where the facts come from

**Decision.** The orchestrator owns resolution, ordering, projection, traversal and consistency over the validated per-generation graph it already caches. Ingestion adds three additive nullable fields to the graph export (`symbol_path`, `start_line`, `end_line`) and cheap size counts (D2). The orchestrator's `Node` gains optional attributes; no legacy behaviour changes.

**Alternatives rejected.**
- *New ingestion SQL operations per route.* Matches the `files`/`declarations`/`source` pattern and gives a one-snapshot pin, but needs per-node adjacency lookups on a table with no `from`/`to` index (a migration, which the proposal rules out), a recursive or iterative trace in SQL, and a second implementation of traversal semantics. Revisit only if large-repository measurement (D2) shows the cache cannot be admitted.
- *Call the legacy graph or RAG routes from the adapter.* Rejected by ADR-059.
- *Compute in the adapter.* Rejected by ADR-061 (no graph logic in MCP).

### D2. Pin, admission and the cold path

**Decision.** Per request, in order: (1) validate ids; check the repository is ready and the generation equals the requested one using the cheap generation snapshot; (2) on a cache miss only, read node and relationship counts and byte volumes for exactly that generation from a new additive size route (`GET /v1/graph/repos/{repo_id}/size?expected_generation_id=`, one read-only snapshot, 409 if the generation is not the ready one). It is separate from the generation snapshot on purpose: that snapshot is read on every warm request and must stay cheap, while the byte volumes need a scan of the repository's relationships and refuse with `resource_limit` above the configured bounds (values set from the S0 measurements, see `measurements`; no value is promised from the HTTPX sample); (3) take the cached graph only if its generation equals the **requested** generation, otherwise start one load, shared by all simultaneous callers for that repository and generation, passing the **requested** generation as the expected generation to the export, so a turnover between steps 1 and 3 is a conflict (`stale`), never the newer graph (E13); the product path does not call the cache's own current-generation lookup, and cold loads of all repositories pass through one global gate (concurrency limit plus a bound on the combined admitted size in flight); the load runs in a worker thread so the event loop is never blocked; (4) wait at most a bounded time (default 12 seconds, below the adapter's 20); if the load is not done, return `unavailable` with `retry_after_seconds` and let the load finish into the cache; (5) compute; (6) enrich (D5); (7) recheck the current generation and return `stale` rather than any result if it moved.

**Why.** It makes admission precede materialisation, bounds cold-start behaviour inside the adapter's budget without a retry in the adapter, and keeps one pin check at both ends.

**Alternatives.** (0) Keep calling the existing cache wrapper and compare the returned generation afterwards: detects the turnover but wastes a full load and admits on the wrong generation's counts. (a) Raise the adapter deadline to 75 seconds: stalls agents and clients have their own shorter tool timeouts. (b) Warm explicitly with a separate "prepare" call: a second operation and a stateful protocol for the agent. (c) Block until loaded: violates the bounded-request rule. Recommended is the one above; `retry_after_seconds` is a new detail key and needs the adapter allow-list entry and a contract line.

### D3. Resolution vocabulary and anchors

**Decision.** Targets are `indexed_target`, `unresolved_name`, or `unresolved_import_root` (FR-050). No state says "external dependency" and none is inferred from confidence 0.0 or a prefix. Placeholders appear only as targets or gaps, carry the stored label as `symbolic_label`, are never anchors, are excluded from name matches, and are never traversed through.

**Why.** E4: the graph records that binding failed, not why. This is smaller than the proposal's "positively evidenced external" and it is all the data supports. An `import` statement existing is positive evidence about a *name in the source*, not about where the module lives.

**Alternative.** Offer an `external_dependency` state when `EXTERNAL_MODULE` is the target. Rejected: the same node is created for local modules the resolver missed (for example under a nested project root).

### D4. Trace ordering and caps

**Decision.** A separate product trace function (breadth-first; relation types alphabetical; neighbours by canonical identity; first discovery wins), with unresolved targets counted outside `max_nodes` against their own gap cap (default 50, reported as `gaps_truncated`). The legacy `traced_path` and `bfs_traversal` stay as they are. A differential test asserts the product trace equals the legacy trace on graphs with one relation type, no placeholders and no equal-depth ties, so reuse is demonstrated rather than assumed.

**Alternatives.** (a) Add parameters to `traced_path` (type order, placeholder accounting): risks silently reordering legacy TRACE results, which Codex's proposal also forbids. (b) Sort placeholders last but count them: still spends the allowance. Chosen option keeps both promises.

### D5. Location and kind

**Decision.** Two tiers. Tier 1 (no extra reads): the node's stored range, returned as `verified_range` with basis `stored_span`. Tier 2 (bounded, same generation, only for the returned page): scan the candidate file's declaration inventory and count occurrences with the node's qualified name. Two found means `multiple_occurrences` and no range, complete scan or not. Exactly one found by a **complete** scan means `verified_range` and supplies `kind` (and, when neither the node nor the declaration has a span, `unavailable` with the kind still given); one found by a scan the bound cut off means `range_unconfirmed` with `declaration_check: scan_incomplete` and no `kind`. Never scanned means `range_unconfirmed`, `not_checked`. A partial or absent inventory is reported as such and never as verified-empty; under partial coverage `verified_range` is unique among recorded declarations only. Bounds: at most 8 distinct files and 8 inventory pages per request, tuned in S1. Required test: an overload whose second definition lies beyond the page budget.

**Why.** E7 to E9: the range is cheap and verified; kind and overload detection are not on the node. This is the smallest projection that meets "never infer a range".

**Alternative.** Ship Tier 1 only first (kind null, `declaration_check: not_checked`). Valid as a first slice if Tier 2 measurement is poor; it would leave ambiguity between overloads unflagged, which is why it is not the recommendation.

### D6. Per-edge call-site cap

**Decision.** Return up to 64 recorded call sites per edge, always with the exact recorded `call_site_count` and a `call_sites_truncated` flag. The cap makes one edge's worst size fixed (about 0.6 KB), so a single record cannot exceed the 24 KiB budget.

**Why.** Without it, one edge with thousands of sites forces a refusal that no page size can fix. It is declared and flagged, like a page limit, not silent clipping. This is a deliberate small exception to "refuse rather than clip"; approved in principle by the owner. The same three fields (`call_sites`, `call_site_count`, `call_sites_truncated`) are used in relationship records, trace hop edges and trace gaps (FR-025), and the count is the length of the recorded list; a stored `count` that disagrees is reported as a limitation.

**Alternative.** No cap; refuse an oversized single edge with an actionable limit and no recourse. Simpler to state, worse for a real high-fan-in function.

### D7. Visibility and approval

**Decision.** The visible class is code symbol nodes, file nodes of code files, and (as targets only) the defined placeholders; one replaceable predicate. Any edge with a non-visible endpoint is removed whole before counting and paging (so no identity, path, call site or confidence of a withheld node reaches a result, including through an incoming query) and signalled only by a boolean `limited_visibility`; no count, no identity. An anchor that is absent, a placeholder or withheld returns one identical `not_found`, so no error distinction reveals a withheld node. Today the five selected relation types touch only visible nodes, so this is a fail-closed guard demonstrated by a fixture, not a behaviour change. The approval record gains an optional explicit field for structural-metadata disclosure; absent, the three tools refuse before any request. Existing records keep the five MCP-1 tools working.

**Alternatives.** Hide the tools unless approved (dynamic tool lists; agents lose discoverability of why): rejected for simplicity, the denial message names the missing approval. Fold into `disclosure_destination`: rejected, it describes where text may go, not what class of data.

### D8. Continuations

**Decision.** Product cursors are opaque base64url, at most 4,096 characters, encode (operation, repository, generation, normalised anchor or query, direction, type set, path filter, last sort key) and resume by keyset, so they survive a smaller page size and cannot shift with insertions (the graph is immutable per generation). The adapter wraps them with the MCP-1 digest scheme (no filters inside the token), so a token is never issued unless it can be consumed.

### D9. Contract versions and PR grouping

**Decision.** Four slices, merged in order, each bumping the additive product contract version (0.12.0 find symbols, 0.13.0 relationships, 0.14.0 trace; S0 changes no published route): S0 foundations; S1 `symbols` + tool + approval field; S2 `relationships` + tool; S3 `trace` + tool; S4 isolated synthetic run, completion report and status. Tool wiring follows its route's contract verification, as the proposal requires. #572's note must land before S2's contract freeze.

### D10. Deferrals accepted from the proposal

Impact analysis is deferred (reverse edges and reverse traces cover the two observed caller questions; "affected set" needs its own semantics). Kind filtering is deferred (D5 provides `kind` only when established). Module-name symbol lookup is not offered: modules are files, found with `find_files` and used as anchors by canonical identity. Name search over Markdown or configuration is out of scope.

### D11. Symbol identity: derive, do not populate (new, from review finding 1)

**Decision.** The orchestrator derives a node's symbol path from its stored `relative_path` and `canonical_id` (identity is `path#symbol_path`, ADR-031) and accepts the derivation only if `build_canonical_id(path, derived)` reproduces the stored identity. File nodes are those whose identity equals their path; import records are source nodes whose symbol starts with `import:`; placeholders are `doc_type external`; Markdown and configuration are excluded by stored `doc_type`. The export gains only `start_line` and `end_line` (additive, nullable); it does **not** gain `symbol_path`.

**Why.** E8 and E14. Deriving works for every existing generation immediately (no re-ingest, no backfill, no migration) and does not change what `file_content_hashes` selects. Populating the column would need an assembler change, a backfill for old generations, and a decision on E14, for no information the identity does not already carry.

**Compatibility requirements for existing generations.** (1) Generations written before #412 have NULL ranges: location is `unavailable`, never inferred. (2) The export additions are nullable and the orchestrator validator accepts exports with or without them (old ingestion, new orchestrator and the reverse). (3) A node whose identity cannot be reconstructed is outside the visible class (fail closed). (4) The `symbol_path` column stays NULL and unused. (5) A future decision to populate it must revisit E14 and this file's characterization test in the same change.

**Alternative.** Populate `symbol_path` in the assembler for new generations: rejected for now (above); it remains available later without changing this contract.

## 3. Open questions for the owner

1. **D6**: accept the declared per-edge site cap of 64 with a flag and exact count? (Recommended: yes.)
2. **D2**: accept the bounded cold wait with `unavailable` + `retry_after_seconds` rather than a longer adapter deadline? (Recommended: yes.)
3. **D7**: accept always-listed tools with call-time denial rather than hiding them without the approval field? (Recommended: yes.)
4. **D5**: Tier 2 in S1, or Tier 1 first? (Recommended: Tier 2 with the stated bounds; fall back to Tier 1 only if S1 measurement is poor.)
5. **Admission bound values** are set from the S0 baseline, not guessed here. The HTTPX sample (about 2.9 thousand nodes) supports no claim about large repositories.
6. **Authorisation** for the HTTPX rows (F3) is not requested here and needs the owner's separate approval and renewed generation approval.

## 4. What this spec deliberately does not do

It does not change `coverage` semantics, the legacy traversal, ingestion identity or extraction, storage or indexes, the frozen evaluation protocol, or #572's scope. If a decision above cannot be met without one of these, the plan stops and returns to the owner.

## 5. Response to the review of `16d774a` (2026-12-23)

| Finding | Outcome |
|---|---|
| 1. Symbol persistence | **Confirmed**, E8 was wrong. Characterization test is S0 task 1 (`test_symbol_persistence_characterization.py`, 11 tests, run against real persistence). Smallest correct solution: derive and verify (D11). |
| 2. Admission and materialisation | **Confirmed** (E13). D2 rewritten: requested generation passed as expected generation; deterministic turnover regression test D1a. |
| 3. Resource bounds | **Confirmed.** FR-061/FR-062 now cover metadata volume, resident graphs and a global cold-load gate; S0 measures metadata-heavy relationships and concurrent cross-repository loads (D2a). |
| 4. Call-site limits | **Confirmed.** FR-021 and FR-025 reconciled; the three fields are shared by edges, hops and gaps. |
| 5. Declaration checks | **Confirmed.** `verified_range` needs a complete scan; new `range_unconfirmed`; test A6. |
| 6. Disclosure | **Confirmed.** Identical `not_found`; edges with a withheld endpoint removed whole; boolean flag only; tests E3, E3a. |

No finding was contradicted by the evidence; one is resolved differently from what the review might expect (finding 1: derive, do not populate), with the reasons in D11.

## 6. S0 review amendments (2026-12-23)

- The product graph accessor keeps its own cache of admitted graphs; the shared legacy cache is never read by product operations (it only counts toward the memory budget and is evicted first). Reason: a graph preloaded into the legacy cache would otherwise bypass admission.
- Publication is ordered: generation lookups carry a ticket taken at issue, the newest ticket wins, a graph is cached only if the newest observation names its generation and never over an entry from a newer observation.
- S2 notes (2026-12-23). (a) #572's characterization landed first (`DOCS/test_results/2026-12-23-572-trace-edge-characterization.md`): the trace walk keeps a first-discovery tree and attributes a two-type pair to whichever type was inserted first, so `relationships` shares nothing with it. (b) Evidence lists beyond call sites (imports, bases) are capped like call sites so no single edge's size is unbounded. (c) The loader gained `duplicate_counts` beside `duplicate_triples` so `stored_record_count` is exact. (d) The hub bound counts visible edges (after the whole-edge removal) so a limit never discloses a withheld edge; classification of at most the admitted relationship count is cheap. (e) Page-size ceiling measured through the real route (see the S2 report): 387 B per edge typical, 530 B with about 100-character paths, 903 B at the 64-site worst; 50 edges fit the 24 KiB budget in the typical case only, so the maximum stays 50 with the adapter naming a limit that fits, and the default 10 fits every measured case.
- S2 review of `8f6a08e` (2026-12-23; Codex accepted the architecture, #572 inclusion, 0.13.0 and the contract decisions). Four findings fixed: (1) a placeholder is identified by Foundry's stated path (none) plus the stored `EXTERNAL_SYMBOL:` or `EXTERNAL_MODULE:` prefix, never by an `EXTERNAL_` spelling, so `EXTERNAL_tools.py` is an ordinary file; (2) the adapter refuses evidence lists over the 64 cap, any null evidence field, an anchor-side path that is not the anchor's own path, incomplete or inconsistent evidence groups and empty names; (3) a refusal's advice is measured against BOTH budgets (evidence, and the complete response with the real request id and a worst-case continuation) and a single record gets no advice to shrink; (4) describing a page runs in a worker thread inside the deadline, and validation inspects only the part of a stored list that can be returned (the exact count is the list's length; an item past the cap is neither returned nor examined). No contract version change.
- S1 review of `dce02cc` (2026-12-23). Accepted: the JSON parse stall (a documented single-user pilot limitation pending Linux measurements), the 18 s route budget with an effective 11 s cold wait and a 12 s hint, the default-off `structural_metadata_approved`, the revised estimator. Four findings fixed: (1) every step after the graph is deadline-bounded, the final recheck is never skipped (FR-064); (2) `occurrence_count_kind` distinguishes an observed lower bound from a total, with an envelope limitation and partial coverage; (3) the adapter accepts a kind with no range, tested against bodies the real route produced; (4) contradictory inventories are refused on both sides (FR-014, FR-084). The additive field is part of 0.12.0, which is still unreleased. Follow-up: a later inventory page that cannot be read ends the scan incomplete and keeps the ambiguity already established (FR-014); contradiction and turnover behave as before.
- Limits are configurable development defaults (`PRODUCT_GRAPH_*`), not a product statement; production sizing is set on the Linux deployment host.
