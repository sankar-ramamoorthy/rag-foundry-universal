---
title: "PostgreSQL storage for declaration occurrences"
date: 2026-12-02
type: test-result
status: complete
related:
  - "[Declaration projection](/DOCS/test_results/2026-12-02-occurrence-projection.md)"
  - "[Unified artifact graph](/DOCS/adr/ADR-030-unified-artifact-graph.md)"
---

# PostgreSQL storage for declaration occurrences

## Owner decision — 2 December 2026

The owner selected indexed JSONB blocks for file-scoped declaration inventory. This closes the storage comparison. The initial recommendation favored individual rows for direct SQL inspection. On review, the immediate operation was paging through a known file. Blocks delivered comparable page latency with lower storage and replacement costs, and a page requires only a small amount of ordinal arithmetic.

| Decision | Selected approach |
| --- | --- |
| Structural analysis ownership | Ingestion owns persisted structural facts for downstream consumers. |
| Canonical artifact IDs | Preserve existing identities for graph relationships, retrieval, embeddings, incremental reuse and citations. |
| Declaration occurrence IDs | Supplement artifact IDs with file-local occurrence ordinals scoped to the repository generation. Owner ordinals refer to occurrences in the same file and generation. |
| Persistence | Store ordered declaration occurrences in indexed PostgreSQL JSONB blocks anchored to the existing file artifact. |
| Initial block size | Up to 64 declarations per block. Block size is an internal setting. Only size 64 was benchmarked. |
| Embeddings per occurrence | No per-occurrence embedding is required. Existing artifact-level embeddings suffice for this design. |
| Existing Python inventory | Retain the verified inventory until ingestion demonstrates equivalent scope, ordering, ownership, ranges, empty results and failure behavior. |
| Graph identity defects | Document and address collisions, lost ownership edges and ambiguous targets independently. A successful inventory lookup proves only that the occurrence survived. |

**How paging works.** With zero-based ordinals, a 50-item page starting at 100 needs blocks 1 and 2, which cover ordinals 64–191. The reader returns ordinals 100–149. An owner at ordinal 35 is in block 0 at position 35. Keep the generation in the cursor and keep block boundaries internal. A count limit bounds the number of entries decoded; existing byte and execution budgets still apply.

**Publication guarantee to verify.** When a file shrinks from ten blocks to eight, readers of the new version must see exactly its eight blocks. A cursor from the previous generation must be rejected. The benchmark checked stale-generation rejection after commit. Concurrent publication, rollback, deletion and unchanged-file reuse still need verification through Foundry. Direct cross-file symbol-name search is a separate capability with different indexing requirements.

## Measured costs

PostgreSQL 16.4 on Windows, disposable loopback database, ordinary logged tables. All three layouts contained the same 21,072 synthetic declarations in 149 files. The largest file contained 10,000. Three fresh loads rotated the order of the candidates. The table reports medians across those loads. Each page time is the median of three per-run medians of 25 warm reads, including client decoding. Times include local client and database work.

| Layout | Total relation bytes | Bytes per occurrence | Bulk load and commit | Replace dense file and commit | First 50 | Last 50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Indexed rows | 3,194,880 | 151.6 | 540 ms | 383 ms | 0.648 ms | 0.514 ms |
| One JSONB array per file | 516,096 | 24.5 | 112 ms | 49 ms | 15.953 ms | 15.597 ms |
| JSONB arrays of up to 64 | 860,160 | 40.8 | 92 ms | 45 ms | 0.529 ms | 0.475 ms |

Rows cost about **111 MB extra per million live declarations** over blocks at this measured density (decimal MB). At ten million, the difference would be about 1.11 GB. These are scaled estimates for one live copy. Replicas, backups, retained revisions, extra indexes and space for replacing old tuples increase capacity requirements. The synthetic names repeat, which helps JSON compression. Longer, less repetitive names can change the ratio.

The difference in median bulk load time was **448 ms for 21,072 declarations**. Replacing the 10,000-declaration file after one rename took **338 ms longer** with rows than with blocks. Write-ahead log growth for the full load was 3,243,936 bytes for rows, 370,664 for whole-file JSON and 436,896 for blocks. For the replacement it was 2,303,728, 139,672 and 181,816 bytes respectively. WAL reflects this isolated cluster's checkpoint state. The timings cover persistence of precomputed declarations, including serialization and foreign-key checks. Foundry's end-to-end ingestion overhead remains unmeasured.

## What the comparison exercised

- Each layout used the same parent UUID and generation filter, foreign key, and primary index on file UUID and ordinal (block number or zero for JSON). Each occurrence retained name, owner ordinal, kind and nullable start and end lines. The shared parent relation was excluded from the size calculation. Heap, indexes and TOAST were included before churn.
- The corpus had 128 files of eight declarations, 16 of 128, four of 2,000 and one of 10,000. All writes used PostgreSQL COPY in a transaction. The edit replaced the dense file as a unit and advanced its parent generation in the same commit. All three rejected the stale generation afterward and returned the renamed declaration under the new generation.
- Client assertions checked both pages field-for-field, including ownership and unknown ranges. Rows used an indexed ordinal range. Blocks fetched only intersecting blocks (at most two for a 50-item page). Whole-file JSON fetched and decoded 10,000 items to answer either page. A server-side JSON slicing strategy would require its own evidence on detoasting and bounded work.
- The experiment measured single-client, warm, file-scoped access with one index. It did not exercise concurrent readers during a Foundry publication, unchanged-file reuse, vacuum under sustained churn, cold I/O, historical snapshot retention or an API-level byte cap. The common parent-generation switch models a fence only. Full product lifecycle and performance checks belong in implementation acceptance. [Reproducible runner](/scripts/compare_occurrence_postgres.py)

## Decision and limits

Use the existing file artifact as the anchor and interpret occurrence and owner ordinals within the same file version and generation. Keep coverage status at file scope so a verified empty inventory remains distinguishable from missing, partial or legacy data. A navigation occurrence may survive a graph collision or carry an unknown range. Measure graph ownership and edge targeting independently. Existing artifact identity continues to govern relationships, vectors, reuse and citations. [Identity assessment](/DOCS/notes/2026-12-02-canonical-identity-dependencies.md)

ADR-030 explicitly excludes separate code-specific entity tables. Record a narrow clarification or amendment for supplemental occurrence metadata during specification, before introducing a schema migration. The selected blocks carry navigation facts for the existing file artifact. Graph nodes and edges remain under the unified graph model. [ADR-030](/DOCS/adr/ADR-030-unified-artifact-graph.md)

No production declaration count, change distribution or acceptable ingestion budget was supplied. For sizing, multiply live occurrence count by the measured bytes per occurrence, account for retained copies, and compare against available capacity. For acceptance, compare baseline and supplemented full, unchanged and changed-file ingestion on a representative repository. Include wall time, WAL, on-disk growth after repeated edits, unchanged-file reuse, and correct generation visibility on publish, rollback and deletion. Agree the tolerances before that run. Use those tolerances to assess the selected block layout in production-like conditions.

To reproduce, create an isolated local database named `occurrence_bench`, set `OCCURRENCE_BENCH_DSN` to its loopback connection string (host `127.0.0.1`), and run `python scripts/compare_occurrence_postgres.py` with psycopg 3. The runner creates and drops a uniquely named schema for its trials.
