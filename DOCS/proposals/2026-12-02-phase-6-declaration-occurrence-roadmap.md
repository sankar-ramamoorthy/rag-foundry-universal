---
title: "Phase 6 declaration occurrences — ADR-030 amendment and delivery sequence"
date: 2026-12-02
type: proposal
status: accepted
tags: [phase-6, ingestion, source-navigation, governance]
related:
  - "[Owner decision and PostgreSQL comparison](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md)"
  - "[Declaration survival diagnostic #464](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/464)"
---

# Phase 6 declaration occurrences

**Owner approval, 2026-12-02.** Apply the narrow amendment to ADR-030. Keep the four work packages as review boundaries, but split delivery into smaller slices. Pair the first persistence slice with one real Java overload case. Release file-scoped navigation once lifecycle tests and one non-Python producer pass. Extend language coverage independently. Python parser retirement has its own evidence gate.

## Approved amendment

ADR-030's Core Model prohibits separate code-specific entity tables. Its rejected alternatives include parallel graph tables and a repository graph stored in JSONB. The selected design introduces a separately indexed relation with lexical ownership data, so relying on an implicit exception would leave future reviewers guessing whether an owner reference can serve as a graph edge. The amendment follows the entity-table prohibition. [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md)

> Ingestion may persist supplemental declaration occurrences as indexed PostgreSQL JSONB blocks owned by an existing file artifact and scoped to its repository and generation. Occurrence references identify individual source declarations and their lexical owners within that file snapshot. Graph artifacts and traversal edges remain in the unified artifact graph under ADR-031. Occurrence references carry no authority for graph edge resolution, embedding identity or artifact citations.

This amendment accommodates the approved storage choice. The initial block size of 64, page encoding and migration belong in the implementation specification. ADR-031 already defines artifact identity, rebuild stability and relationship identity. Changing it would expand the decision beyond the navigation requirement. A graph collision or missing ownership edge remains independently reportable even when navigation returns both occurrences. [ADR-031](/DOCS/adr/ADR-031-canonical-identity-model.md) · [Dependency assessment](/DOCS/notes/2026-12-02-canonical-identity-dependencies.md)

## Delivery sequence and acceptance

### WP1a — Write and read a real file inventory inside ingestion

Pair the foundation with the smallest WP2 Java case. Capture the two overload occurrences before Java groups methods, while the extractor still has both source spans. Anchor the inventory to the file module. Assign deterministic file-local source-order ordinals with a deterministic tie-break for same-line declarations. Store the lexical owner ordinal, kind, name and verified range or unknown location. Validate that owners resolve within that file snapshot. Persist file-level coverage independently of block presence so successful empty, partial, unavailable and legacy inventories are distinguishable. Record the extraction scope and the reason for partial or unavailable results. [Java extractor](/ingestion_service/src/core/extractors/treesitter/java.py) · [Frozen expectations](/DOCS/evaluations/declaration-survival/fixture.json)

**Accept** when a PostgreSQL read returns both Java overloads at lines 2 and 3 under the same class, the graph still exposes its original method-family identity, and existing vector and citation associations survive. Exercise 0, 1, 64 and 65 occurrences, duplicate names, cross-block owners and a missing range. Read by repo, ready generation, file and ordinal cursor. Verify first and late pages issue bounded indexed reads. Set byte, database-work and time limits as well as item limits, including behavior for one oversized record. Keep the cursor independent of physical block boundaries. [Storage evidence](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md) · [Navigation budget and generation checks](/ingestion_service/src/core/source_navigation.py)

### WP1b — Prove publication, incremental reuse and deletion before exposure

The graph writer serializes same-repository rebuilds, upserts surviving nodes with the same document UUID, retags their generation and deletes absent nodes. The ingest route classifies vector reuse after graph persistence and marks the generation complete later. Reusing a module UUID therefore cannot establish freshness of its blocks. Publish blocks, coverage and the file's generation coherently with the graph transaction. Serve them only through the ready-generation check. Start with deterministic regeneration for eligible files if necessary. Reuse old block payloads only when source, extractor/coverage version and prior ownership match. Legacy missing data must remain unavailable or be recomputed. [Graph transaction](/ingestion_service/src/core/codebase/codebase_persistence.py) · [Incremental ingestion and readiness](/ingestion_service/src/api/v1/codebase_ingest.py)

**Accept** through normal ingestion and read paths on isolated PostgreSQL. Compare full, unchanged and changed-file ingests. Shrink a ten-block file to eight, rename and delete files, delete a repository, and ingest identical paths in two repositories. Inject a failure inside the graph transaction and another after it but before readiness. Race readers with competing ingests. Assert complete pages from one ready generation or the documented lifecycle error, rejection of stale cursors, no cross-repo or orphan blocks, and rollback of partial writes. Check canonical IDs, surviving document UUIDs, edge sets, embedding reuse and citation provenance against a baseline. Agree tolerances before measuring ingestion time, peak memory, WAL, storage after churn and bounded read work on a representative repo. The existing synthetic benchmark supplies a comparison point only. [Incremental tests](/ingestion_service/tests/api/test_incremental_ingest.py) · [Source-navigation integration tests](/ingestion_service/tests/api/test_source_navigation_integration.py)

### WP2 — Deliver extractor changes by demonstrated failure

Use the existing extraction pass and capture occurrences at the last point where name, lexical owner and source evidence are still distinct. The shared IR and assembler can continue producing graph artifacts. Introduce the smallest supplemental output needed to carry occurrences to the writer. Compare source expectations, persisted occurrences, verified locations and graph edges separately. [Common IR](/ingestion_service/src/core/codebase/ir.py) · [Assembler](/ingestion_service/src/core/codebase/graph_assembler.py) · [Measured projection](/DOCS/test_results/2026-12-02-occurrence-projection.md)

| Slice | First divergence and regression criterion |
| --- | --- |
| Java, paired with WP1a | Capture overloads before grouping. Assert both ranges and owners without inventing overload-specific CALL targets. |
| Python, ingestion only | Capture syntax ancestry before graph key assignment. Distinguish both local functions under their respective parents, including repeated parent names. Verify the nested decorated async method's definition boundary. Report the surviving graph collision independently. |
| TypeScript and JavaScript, one extractor change set where practical | TypeScript must retain the bodyless interface method under its interface. JavaScript already identifies the bound arrow. Verify its binding range against retained source or return unknown. Keep separate language fixtures and coverage claims even though they share an extractor. |
| Rust, independent slice | Retain the trait signature and the function nested inside main with their lexical owners. Test all four source declarations in the fixture. Declare the syntactic scope explicitly, including the treatment of macro-generated definitions. |

Passing the fixtures proves the named cases. Award complete coverage only for an independently justified scope. A validated partial inventory may ship for a language as soon as its producer and the common delivery gates pass. [Frozen cases](/DOCS/evaluations/declaration-survival/fixture.json) · [Baseline observations](/DOCS/evaluations/declaration-survival/observed.json)

### WP3 — Release bounded file-scoped navigation

Start contract design alongside WP1. Release after WP1b and the first accepted non-Python producer. The current locate route matches paths and fills Python definitions under a per-page attempt budget. A dedicated paged inventory operation for a known file is the smaller compatibility change. Preserve existing locate matching, Python definitions and file pagination. Use ingestion's reader through the orchestrator and typed product surface. Deterministic cross-file symbol-name search would require separate requirements and indexing evidence. [Locate route](/rag_orchestrator/src/api/v1/source_routes.py) · [Product API](/rag_orchestrator/src/api/v1/product_investigate.py)

**Accept** with API and generated-client contract tests. Round-trip repo, file and generation across pages, including a page split within a block. Reject mismatched cursors and stale generations. Show declared scope, coverage and continuation separately: reaching the last page of a partial inventory still means partial. Return unknown locations explicitly. Test verified empty, unsupported language, legacy unavailable, bounded-error responses, and compatibility of current Python and file-read clients. Enable additional WP2 languages independently under the same contract.

### WP4 — Consolidate Python only after differential evidence

Start comparison once Python occurrence capture exists. Keep the request-time inventory serving existing callers while replaying both implementations on identical retained source and generations. Compare exact ordered qualified names, nested ownership, sync/async kinds, definition and decorator boundaries, same-name siblings, empty results, budgets and failures. Include malformed source: the projection recovered a function where the reference parser failed. Record every discrepancy against the existing contract and expand beyond the frozen cases to a representative Python corpus. [Reference implementation](/rag_orchestrator/src/core/execution_policy.py) · [Inventory response consumer](/rag_orchestrator/src/core/inventory_query.py)

**Accept retirement** only when expected completion states and observable results agree, including legacy generations and bounded failures, and the same contract tests pass through locate and the inventory query path. A discrepancy keeps the established Python path in service. WP3 and non-Python releases proceed independently.

## Phase 6 governance

Place the work alongside AG0 source navigation in the existing Phase 6 roadmap. Diagnostic #464 supplies the baseline. The owner approved the amendment, delivery sequence and gates. The first vertical slice is tracked in [#468](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/468). Track lifecycle acceptance separately so a successful fixture cannot authorize public exposure. Create later language and product issues as scope is approved. Each Spec Kit specification should cite its implementation issue and governing ADRs, with observable acceptance tests before or alongside the first change. Use plain-text Phase 6 placement under the repository's existing issue governance. [Roadmap](/DOCS/audit/07-Roadmap.md) · [Constitution](/.specify/memory/constitution.md)
