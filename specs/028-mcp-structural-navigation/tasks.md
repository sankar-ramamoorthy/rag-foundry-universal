# Tasks: MCP-2 Structural Navigation (spec 028)

**Issue**: #578. **Tracking**: #570. **Spec**: `spec.md`. **Plan**: `plan.md`. **Decisions**: `research.md`.

**Authorisation**: only **Phase 1 (S0)**, on synthetic fixtures, is authorised. **No product route is published, no adapter tool is added and nothing is merged until the S0 evidence (characterization, measurements, proposed admission limits) has been independently reviewed.** Phases 2 to 5 are listed so the order and tests are visible; they are not started. No live HTTPX access, hosted inference, real-client check or evaluation. Never touch the main development database; scratch databases only.

Format: `- [ ] ID [P] [Story] description with path`. `[P]` = can run in parallel (different files). Tests precede or accompany the code they cover (Principle VIII). Acceptance IDs refer to the matrix in `spec.md`.

## Phase 1: S0 Foundations (no published route) (AUTHORISED)

### Characterization first

- [X] T001 Real ingestion to persistence to export characterization over a four-language fixture, `ingestion_service/tests/api/test_symbol_persistence_characterization.py` (F0). Result: `symbol_path` is NULL for every persisted node; `artifact_type` is not persisted; same-named definitions collapse (last in Python, first in Java); exported TypeScript declarations have no verified range; the export omits ranges; `file_content_hashes` selects every node (E14). Decision D11 follows.
- [X] T002 Re-run T001 against a second fixture that includes a path containing `#`, a nested class, a decorated function and a file with a CRLF checkout; extend the test; record any identity that cannot be reconstructed from stored path and identity (A7 input). `ingestion_service/tests/api/test_symbol_persistence_characterization.py`.

### Ingestion additions (additive, nullable)

- [X] T003 [P] `start_line` and `end_line` added to each node of `get_full_graph_for_repo` and to the export response model; NULL stays NULL; existing export tests pass unchanged (44 passed with the characterization). `ingestion_service/src/core/db_utils.py`, `ingestion_service/src/api/v1/graph.py`.
- [X] T004 [P] A separate additive size route `GET /v1/graph/repos/{repo_id}/size?expected_generation_id=` (not the generation snapshot, which every warm request reads): node and relationship counts, node identity bytes and relationship metadata bytes in one read-only snapshot with the generation identity, 409 on a generation that is not the ready one. Cost recorded in T012. `ingestion_service/src/core/db_utils.py` (`get_graph_size_for_repo`), `ingestion_service/src/api/v1/graph.py`, tests in `ingestion_service/tests/api/test_symbol_persistence_characterization.py`.

### Orchestrator foundations

- [X] T005 `load_graph_for_repo` accepts old and new export shapes and sets, on `Node`, the document type and a well-formed range (a malformed range is dropped, never fatal); `get_graph_size_from_api` reads sizes strictly; legacy consumers unchanged (the existing cache and snapshot tests pass). `rag_orchestrator/src/retrieval/codebase_queries.py`, `rag_orchestrator/tests/test_product_graph_load.py`.
- [X] T006 [P] The visibility and identity module: derive the symbol from stored path and identity, verify by reconstruction, classify code symbol, file node, import record, Markdown or configuration node, placeholder, non-reconstructible (fail closed); the single replaceable visibility predicate. Acceptance A7, E3 (predicate layer). `rag_orchestrator/src/retrieval/product_graph.py`, `rag_orchestrator/tests/test_product_graph_identity.py` (41 tests).
- [X] T007 [P] Duplicate stored (from, to, type) triples are detected at load and exposed on the graph (`duplicate_triples`; reported, never merged); the assembler's one-record-per-pair property is asserted by T001. B8 (detection). `rag_orchestrator/src/retrieval/codebase_queries.py`, `rag_orchestrator/tests/test_product_graph_load.py`.
- [X] T008 The product graph accessor, separate from the legacy cache wrapper: requested generation as the expected generation (never the loader's own current-generation lookup); cache used only for an equal generation; admission from counts and metadata bytes before materialising; single-flight per repository and generation; worker thread; bounded wait returning `unavailable` with `retry_after_seconds`; final generation recheck helper. Tests: **deterministic turnover regression (D1a)** (the current generation moves from G1 to G2 between the readiness check and the load; the request for G1 never returns G2's graph or counts), cold, warm, simultaneous misses, admission refusal (D2). `rag_orchestrator/src/retrieval/product_graph_access.py`, `rag_orchestrator/tests/test_product_graph_access.py` (21 tests; two mutation checks show the identity check and the post-load recheck are each load-bearing).
- [X] T009 The global cold-load gate: concurrency limit and combined admitted-size bound across all repositories; a queued waiter's wait counts against its bounded wait; fairness is not required, bounds are. Tests: N repositories at once with a metadata-heavy fixture (D2a). `rag_orchestrator/src/retrieval/product_graph_access.py`, `rag_orchestrator/tests/test_product_graph_access.py`.

### Measurements and proposed limits (for independent review)

- [X] T010 [P] Synthetic export generator and measurement harness: parameterised node count, relationship count, per-edge call-site list length and `bases` size, to build realistic and metadata-heavy exports without a repository. `scripts/measure_product_graph.py` (synthetic data only).
- [X] T011 Orchestrator-side measurements with T010: payload bytes, validation plus build time, resident memory per node and per relationship (cold), warm lookup time, with sizes spanning at least three orders of magnitude up to and past the point where the cold wait would be exceeded; **metadata-heavy relationships** (few edges, thousands of call sites or very large `bases`); concurrent cold loads across repositories at two concurrency levels. Raw captures to `DOCS/test_results/_raw/` (git-ignored) with the index updated by `scripts/raw_index.py`.
- [X] T012 Ingestion-side measurements on a scratch database (scratch DB in a non-production container, created and dropped by the run): persist synthetic graphs of the same sizes, time `get_full_graph_for_repo` and the new snapshot counts including `relationship_metadata_bytes`, record export JSON bytes. Never the main development database.
- [X] T013 Proposed admission limits and defaults (node, relationship and metadata-byte bounds, combined in-flight size, global concurrency, cold wait) each stated with the measurement behind it and the largest size actually measured; no claim beyond it. Report in `DOCS/test_results/2026-12-23-578-s0-foundations.md` with the T001 characterization, the turnover test result and the measurement tables. Commit locally for independent review. **Stop here until reviewed.**

**Checkpoint (S0)**: F0, D1a, D2, D2a, A7, B8 (detection) pass; the export additions are contract-tested on both services; legacy graph consumers' tests are unchanged and green; the report contains persistence characterization, resource measurements and proposed limits.

**S0 review (Codex, on 78cd9d7): conditionally approved; conditions met.** D11, the 12 s cold wait and one concurrent plus four queued loads adopted; limits are development defaults configurable through `PRODUCT_GRAPH_*` (110 MiB metadata, 1 GiB per graph, 1 GiB in flight, 1 GiB cached; production sizing is set separately on the Linux host); the accessor owns its cache and never serves a legacy-cache graph (admission bypass fixed); publication is ordered by observation ticket (G1 can no longer overwrite a newer G2); the shared memory budget counts the legacy cache; the report's estimator and metadata qualifications are corrected. Regression tests are in `rag_orchestrator/tests/test_product_graph_access.py`. **Open for S1:** measure event-loop responsiveness through the real route under a CPU-heavy cold load, and verify the end-to-end request deadline (the adapter allows 20 s, the loader 60 s export plus 70 s read).

## Phase 2: S1 `symbols` and `find_symbols` (DONE locally on synthetic fixtures, awaiting independent review)

- [x] T020 Contract tests first: `frontend/openapi` fixtures and the fake's schema for `symbols` (contract 0.12.0), including the identical answer for absent, placeholder and non-code names (E3a; `symbols` answers `none`, not `not_found`). `rag_orchestrator/tests/test_product_graph_routes.py`, `frontend/fixtures/product/symbols_*.json`, `mcp_server/tests/contract/`.
- [x] T021 Pure candidate search over the graph: exact bare or qualified name, optional exact path, exact canonical lookup, ordering, exact `candidate_count`, none/unique/ambiguous over the whole set, exclusions (import, Markdown, configuration, placeholder, bare file). A1 to A4. `rag_orchestrator/src/retrieval/product_graph.py`, `rag_orchestrator/tests/test_product_graph_symbols.py`.
- [x] T022 Location enrichment: stored range, bounded inventory scan (8 files, 8 pages), `verified_range` only from a complete scan finding one occurrence, `multiple_occurrences` at two, `range_unconfirmed` otherwise, kind only when established; A5, **A6** (an overload beyond the page budget). `rag_orchestrator/src/retrieval/product_graph_location.py`, `rag_orchestrator/tests/test_product_graph_location.py`.
- [x] T023 Product route, keyset continuation, envelope with limitations, generation recheck; D1, D3, D4 at the route. `rag_orchestrator/src/api/v1/product_graph_routes.py`; regenerate `frontend/openapi/product.openapi.json` (0.12.0) and dependants.
- [x] T024 Adapter: strict model, tool `find_symbols`, structural-metadata approval field and denial (E1), allow-listed hint key, wrapped cursor, hash and route allowlist, tests E1 to E5 for this tool. `mcp_server/` (the tool count is now six). Measurements and findings: [S1 report](/DOCS/test_results/2026-12-23-578-s1-symbols.md).
- [ ] T025 Review gate: independent review before merge.

**S1 review (Codex, on dce02cc): architecture accepted; four findings fixed.** Accepted as a documented single-user pilot limitation: the JSON parse stall. Kept: 18 s route budget, effective 11 s cold wait, 12 s retry hint, default-off `structural_metadata_approved`, the revised estimator (provisional). Fixed: deadline enforcement across every step with the final recheck never skipped, `occurrence_count_kind` (exact versus lower bound), kind relayed without a span (regression test uses bodies the real route served), and contradictory-evidence checks on both sides (FR-084). See [the S1 report](/DOCS/test_results/2026-12-23-578-s1-symbols.md), section 8. S2 stays deferred until this focused review.

## Phase 3: S2 `relationships` and `get_relationships` (DONE locally on synthetic fixtures, awaiting independent review)

- [X] T030 The #572 characterization note landed first (tests and a note only, no behaviour change). `rag_orchestrator/tests/test_trace_edge_characterization.py` (17 tests), `DOCS/test_results/2026-12-23-572-trace-edge-characterization.md`.
- [X] T031 Contract tests; pure edge enumeration (orientation, ordering, self-loop, two types, per-type evidence whitelist, no synthesised zeros, site cap and the three FR-025 fields, mismatch limitation, resolution classifier, duplicate reporting, whole-edge removal for withheld endpoints with only the boolean flag). B1 to B8, E3. `rag_orchestrator/src/retrieval/product_graph.py`, `rag_orchestrator/tests/test_product_graph_relationships.py` (46 tests).
- [X] T032 Route (0.13.0), cursor, measured page-size ceiling against the 24 KiB budget before the maximum is final; adapter tool, models, cursor binding. `rag_orchestrator/src/api/v1/product_graph_routes.py`, `rag_orchestrator/tests/test_product_graph_relationship_routes.py` (50 tests), `mcp_server/src/foundry_mcp/tools/get_relationships.py`, `mcp_server/tests/integration/test_get_relationships.py` (67 tests). Report: [S2 report](/DOCS/test_results/2026-12-23-578-s2-relationships.md).
- [X] T033 Review gate. **S2 review (Codex, on 8f6a08e):** architecture, #572 inclusion, API 0.13.0 and the contract decisions accepted; four findings fixed in the following commit (placeholder identification, strict upstream evidence validation, FR-090 advice over both budgets, bounded evidence validation off the event loop) with regression tests. The owner has said Codex will no longer gate each slice; review is by the owner's call.

## Phase 4: S3 `trace` and `trace_symbol` (NOT STARTED)

- [X] T040 Contract tests; product trace function with the documented first-parent rule, placeholders as gaps outside `max_nodes` with their own cap, the three indicators, gap site fields (FR-025). C1 to C5 including the differential test against the legacy walk on the subset where they must agree. `rag_orchestrator/src/retrieval/product_graph.py`.
- [X] T041 Route (0.14.0) and adapter tool `trace_symbol` (no continuation). `mcp_server/`.
- [ ] T042 Review gate: by the owner's call (Codex no longer gates slices).

## Phase 5: S4 Closeout (T050, T051, T052 HTTPX rows done; real-client checks not authorised)

- [X] T050 Isolated synthetic stack run of all eight tools through stdio (F2): calls, payload bytes, latency, failures, missing evidence, commit and client versions; teardown.
- [X] T051 Completion report under `DOCS/test_results/`, `DOCS/status.md`, roadmap pointer, `mcp_server/README.md`.
- [X] T052 (HTTPX rows only) done 2026-12-24 with the owner's authorisation, model-free: 7 of 8 rows reproduce, the eighth differed because the expectation was wrong (see the T052 report). Real-client checks and any hosted-model activity still need separate authorisation and are NOT done.

## Dependencies

T001 first (done). T002, T003, T004 can proceed in parallel after it. T005 needs T003. T006, T007 can run in parallel after T005. T008 needs T004, T005, T006. T009 needs T008. T010 can start immediately. T011 needs T008, T009, T010. T012 needs T003, T004, T010. T013 needs all of T001 to T012. Phases 2 to 5 wait for the S0 review.

## Commit and review policy

Commit locally per logical step so each is reviewable; do not push or open a PR until the S0 report is reviewed; stage explicit paths only; no attribution trailers. The pre-commit pyright hook fails repo-wide at baseline (#520); a skip is requested from the owner for each commit that needs one.
