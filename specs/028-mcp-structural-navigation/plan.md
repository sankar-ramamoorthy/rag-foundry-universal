# Implementation Plan: MCP-2 Structural Navigation

**Spec**: `spec.md` (028). **Issue**: #578. **Tracking**: #570. **Decisions**: `research.md` (D1 to D10). **Status**: DRAFT; not authorised for implementation.

## Summary

Three product operations over the cached per-generation graph, owned by the orchestrator, with three additive export fields and two size counts from ingestion; three thin MCP tools in the existing adapter; an approval field for structural disclosure. Delivered in four slices in dependency order: exact candidates, direct edges, bounded trace.

## Technical Context

- **Languages and layout**: Python. Orchestrator routes in `rag_orchestrator/src/api/v1/product_routes.py` (new handlers in a new module, `product_graph_routes.py`, registered on the same router, to keep the 747-line route file from growing); graph logic in a new `rag_orchestrator/src/retrieval/product_graph.py`; ingestion export additions in `ingestion_service/src/core/db_utils.py` and its route model; adapter tools in `mcp_server/src/foundry_mcp/tools/`; strict upstream models in `mcp_server/src/foundry_mcp/models.py`.
- **Dependencies**: none new. The MCP SDK stays at 2.4.1.
- **Storage**: no schema change, no migration, no new index (Non-Goals).
- **Testing**: pytest per service; the orchestrator graph logic is pure (a `CodebaseGraph` built from fixtures); product routes tested with a fake ingestion; the adapter against the schema-validated fake and a real stdio subprocess; an isolated synthetic stack for slice S4. CI: existing orchestrator and ingestion jobs, the `mcp-server` job, the contract job (OpenAPI artifact).
- **Constraints**: no blocking I/O on the event loop; MCP budgets 24 KiB / 64 KiB measured on the wire; the 20 second adapter deadline; ingestion owns all database access.

## Constitution Check

| Principle | Assessment |
|---|---|
| I. Canonical identity | Unchanged. The code-symbol predicate and path/symbol split use stored facts; identities are used as opaque data. |
| II. Service and database boundaries | The orchestrator calls ingestion only over HTTP via `shared/config/service_urls.py`; ingestion alone reads the database and adds export fields and counts. The adapter remains an external product-API client (ADR-061, accepted reading). |
| III. Evidence before retrieval changes | Not applicable: no retrieval, ranking, chunking, embedding, prompt or generation change. Recorded in the spec. |
| IV. Model-routing observability | Untouched; no model call. |
| V. Embedding lifecycle | Untouched. |
| VI. Documented issue | #578 under Phase 6 A; tracking #570; characterization #572. |
| VII. Reference ADRs, do not restate | The spec cites ADR-031/032/053/054/059/061 and does not restate them. No new ADR is proposed: no durable boundary or existing decision changes. If the owner redirects D1 to ingestion-side SQL, that is an ADR-worthy change and this plan stops. |
| VIII. Test-guided development | Each slice lists its acceptance tests first (matrix IDs); no implementation without a skeletal failing test. |

No violations; no complexity exceptions.

## Architecture

```
agent -> MCP stdio adapter (approval, validation, budgets, wrapped cursors)
      -> orchestrator product route (pin, admission, resolution, traversal, projection)
      -> ingestion HTTP: generation snapshot (+counts), graph export (+3 fields),
         declaration inventory reads (location tier 2)
```

Orchestrator request order (all three operations), from D2: validate; readiness and requested generation; counts and admission; shared cold-or-warm graph for exactly that generation in a worker thread; bounded wait; compute; enrich; final generation recheck; envelope; response. Any step that finds a different generation returns `stale` and no result.

Product graph module responsibilities (pure, no I/O): `find_candidates(graph, query, path, ...)`; `edges_around(graph, anchor, direction, types, ...)`; `trace(graph, anchor, direction, types, limits)`; the visibility and resolution classifiers; a stable keyset page helper. The legacy `trace_impact` module is imported for types only and is not modified.

## Slices and acceptance

Each slice is one PR (or a stack), merged in order by the owner on green CI on the current head. Matrix IDs refer to `spec.md`.

### S0: Foundations (no published route)

Order matters: the first task is a characterization, because the spec's first draft assumed facts the code did not hold.

1. **Persistence characterization (done, F0).** Real graph build, real persistence and real export over a four-language fixture: `ingestion_service/tests/api/test_symbol_persistence_characterization.py`. It established that `symbol_path` is NULL for every node, `artifact_type` is not persisted, same-named definitions collapse per language, and the export omits ranges. Decision D11 follows from it.
2. Ingestion: add `start_line` and `end_line` to the graph export (not `symbol_path`); add a separate size route (node and relationship counts, node identity bytes, relationship metadata bytes) read in one snapshot with the generation identity, called only on a cache miss so the warm path stays cheap; additive and nullable. Contract tests on both services; the orchestrator's strict export validator accepts old and new shapes.
3. Orchestrator: `Node` optional attributes (range, document type, derived symbol with reconstruction check); the visibility predicate; duplicate stored triples detected at load and recorded.
4. Orchestrator: a product graph accessor, separate from the legacy cache wrapper (legacy callers unchanged): requested generation passed as the expected generation (never the loader's own current-generation lookup), cache served only on equal generation, admission from counts and metadata volume, single-flight per repository and generation, a global cold-load gate (concurrency and combined in-flight size), worker thread, bounded wait.
5. **Deterministic turnover regression test (D1a)** and concurrent cross-repository load tests (D2a).
6. **Measurements on synthetic fixtures**, recorded in `DOCS/test_results/`: payload bytes, cold and warm load time, resident memory per node and per relationship, **metadata-heavy relationships** (few edges, large per-edge call-site lists and bases), and concurrent cold loads across repositories at two concurrency levels. Output: proposed admission limits (nodes, relationships, metadata bytes, combined in-flight size, global concurrency) and wait default, each with the measurement behind it, for independent review **before any product route is published**. No claim is made for repositories larger than those measured.
- Acceptance: F0, D1a, D2, D2a, B8 (detection), A7, F1 for the export additions. #572's characterization note lands before S2.

### S1: `symbols` and `find_symbols`

- Product route (contract 0.12.0), predicate from stored facts, keyset paging, tier 1 and tier 2 location, kind from the inventory when established.
- Adapter: tool, strict model, approval field `structural_metadata` (or the name the owner prefers), denial path, wrapped cursor, allow-list entry for the hint key, contract hash and route allowlist update.
- Acceptance: A1 to A7, D3 (symbols), D4, E1 to E5 and E3a for this tool, F1, SC-005 for this route.

### S2: `relationships` and `get_relationships`

- Product route (0.13.0), per-type whitelists, orientation, resolution classifier, site cap, duplicate reporting, withheld handling.
- Adapter: tool, model, cursor binding for anchor, direction and types.
- Acceptance: B1 to B8, D3 (relationships), E2, E3, E3a, E4, SC-001, SC-002.

### S3: `trace` and `trace_symbol`

- Product route (0.14.0), the separate trace function and its differential test, gap accounting and the three indicators.
- Adapter: tool and model; no continuation (FR-034).
- Acceptance: C1 to C5, SC-004, E4.

### S4: Closeout

- Isolated synthetic stack run of all eight tools through stdio (F2): calls, payload bytes, latency, failures, missing evidence, code commit, client versions. Completion report under `DOCS/test_results/`, status and roadmap pointers, README. F3 (HTTPX) only if separately authorised, with renewed generation approval and recorded differences. No real-client or hosted-model activity without separate authorisation (T040/T041-style).

## Risks

| Risk | Mitigation |
|---|---|
| Cold load of a large graph exceeds the adapter budget or memory | S0 admission, single-flight, bounded wait, measured baseline; no large-repository promise; #270 remains an open diagnosis. |
| Location enrichment cost on common names | Bounded files and pages per request; names beyond the bound return `range_unconfirmed` (`scan_incomplete` or `not_checked`) with a limitation, never a silent drop and never a uniqueness claim. |
| Many repositories cold-loaded at once | Global cold-load gate and combined in-flight size bound, measured in S0; a queued waiter's wait is bounded. |
| Metadata-heavy relationships with few edges defeat a count-only bound | Admission uses a metadata-volume figure; measured with a metadata-heavy fixture in S0. |
| A hidden second implementation of traversal drifts from legacy | Differential test C4; legacy untouched. |
| Widened export changes the payload size for every legacy consumer | Three small nullable fields; S0 records the payload delta; the orchestrator validator tolerates absent fields. |
| Page of 50 edges exceeds 24 KiB | Default page 10; refusal names a limit that fits; measured in S2 before the maximum is final. |
| Real data discloses names and paths before screening of code exists (#548) | The structural approval field; approval is per generation; no real-data use before it exists. |

## Out of this plan

Impact analysis, any change to #572 scope, any evaluation, any real-client check, and any repository other than synthetic fixtures until authorised. `tasks.md` is generated after the owner accepts the spec, not before.
