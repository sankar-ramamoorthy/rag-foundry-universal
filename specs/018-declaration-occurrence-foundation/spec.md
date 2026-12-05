# File-scoped declaration occurrences

**Tracking issue** [#468](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/468), Phase 6 WP1a and the first Java WP2 case.

**Governing decisions** [Approved sequence](/DOCS/proposals/2026-12-02-phase-6-declaration-occurrence-roadmap.md), [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md), [ADR-031](/DOCS/adr/ADR-031-canonical-identity-model.md).

## Observable requirements

1. Ingest the frozen Sample.java. From its ready file snapshot, enumerate the class and both send methods in deterministic source order. Both methods refer to the class occurrence. Their verified source locations are lines 2 and 3. A repeat ingest of the same input yields the same names, order, lexical owners and locations within the new generation.
2. Distinct occurrences survive grouping, repeated names, same-line declarations and unknown locations. Any published location must pass verification against the retained source. Qualification or line number alone cannot distinguish occurrences.
3. Return file coverage and scope independently of the page. A successful empty inventory, incomplete extraction, unprocessed legacy file and unsupported input have distinguishable results. A parser recovery must not imply a complete inventory.
4. Store indexed JSONB blocks of at most 64 occurrences. Test zero, one, 64, 65 and a dense file. Verify owner lookup across a block boundary. A page may start or end within a block. Its cursor identifies the repository, file, generation and continuation position.
5. Enforce limits on requested entries, returned bytes, scanned bytes, queries and execution time. An oversized entry or block produces a bounded explicit outcome. Test a late page with an indexed query and verify bounded work independently of total file length.
6. The normal ingestion writer must persist occurrence evidence for the same repository, file and generation as the graph. Exercise rollback, generation fencing and repository isolation. Prove artifact identity, graph relationships, vector associations and existing citations retain their established semantics.

## Delivery and verification

First capture the Java overloads and lexical owners from the extractor's existing parse, before grouping. Test that the graph still produces one family and the occurrence output distinguishes both members. Next carry the projection through graph building, persist coverage and blocks, and exercise the bounded internal reader against isolated PostgreSQL. Record the measured read work and regression outcomes with the issue.

The WP1b lifecycle matrix is the release gate for product exposure. Public transport, generated clients and retirement of the Python request-time parser follow the separately approved WP3 and WP4 gates.
