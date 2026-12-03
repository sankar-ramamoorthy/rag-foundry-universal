---
title: "Declaration occurrence costs on a representative repository"
date: 2026-12-03
type: proposal
status: proposed
related:
  - "[Phase 6 lifecycle acceptance #471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471)"
  - "[PostgreSQL layout comparison](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md)"
---

# Operational acceptance for declaration occurrences

**Decision pending.** Before timing the representative workload, the owner and engineering team need to agree what increase in elapsed time, worker peak memory, storage and WAL they can operate with. The existing limits on page bytes, query count and execution time already apply. The layout benchmark measured serialization and storage of precomputed occurrences. This run must include extraction and normal ingestion.

## Comparison

Use the same pinned Foundry source tree (`3fcdb07`) as the input repository for both implementations. Use the parent of the occurrence foundation (`c296ad9`) as the baseline implementation and the completed producers (`3fcdb07`) as the candidate. Record exact revisions, eligible file and declaration counts, language mix, PostgreSQL version, runner CPU and memory. Foundry supplies a real Python-heavy workload. The five-language fixtures separately establish behavior on the less common languages.

Run each implementation with its matching migration head on an isolated loopback test database. Use separate fresh databases for paired trials, identical Postgres settings, a fresh worker process, and the same counting mock embedder and local vector-store service as the incremental ingestion integration tests. Fixed mock embeddings remove provider latency from the comparison. Preserve normal vector writes, graph publication, source retention and generation readiness. [Worker harness](/ingestion_service/tests/api/test_incremental_ingest.py)

| Stage | Identical input operation in each trial | Record |
| --- | --- | --- |
| Full ingest | Ingest the pinned tree and wait for ready. | Wall time, worker peak RSS, relation sizes including indexes and TOAST, WAL delta, embedded artifact count. |
| Unchanged ingest | Reingest exactly the same tree. | The same metrics plus surviving document UUIDs, vector reuse and new-generation readiness. |
| Changed file | Make one documented edit that adds a declaration to a known file. Repeat a fixed sequence of add/remove edits. | Each generation's wall time and WAL, live and allocated block bytes, dead tuples, final size before and after ordinary vacuum. Confirm stale cursors and removed declarations cannot be read. |
| Bounded retrieval | On the candidate, page through the densest eligible file at the same page size. | First and late page timings, query count, bytes scanned and an EXPLAIN plan for the block range. Check results and owners against independently recorded source expectations. |

Alternate baseline/candidate order and repeat paired trials. Retain raw per-trial measurements and report medians, ranges and absolute deltas alongside percentages. Define whether each memory measurement covers the worker, vector service or database. Separate occurrence heap/index/TOAST allocation from total database growth. WAL measurements must exclude unrelated clients. Missing or noisy samples require repetition before drawing an acceptance conclusion.

## Owner decision to record before execution

The [stage runner](/scripts/measure_occurrence_ingestion.py) uses the same worker and counting embedder at the selected implementation checkout. Invoke it once per stage in a fresh Linux process. Set `DATABASE_URL` to a dedicated loopback database named `occurrence_baseline_test` or `occurrence_candidate_test`. Apply that checkout's migrations, and start its local vector service with the same database URL. Supply the implementation checkout, exported corpus directory, stage and local vector service URL. Use the same corpus directory across stages of a trial because its path determines the repository identifier. The runner preserves the database for the next stage and rejects mismatched repository lineage. Exported trees should contain regular files and directories.

Compare the recorded corpus digests between paired implementations and verify that the full and unchanged stages have identical digests. The final JSON record contains per-table before/after sizes, WAL, worker-process peak RSS, elapsed time, embedded artifact count, generation, source file counts and persisted occurrence count where available. Sample database and vector-service memory separately if they are part of the deployment ceiling. This runner covers ingestion stages; the late-page query plan and vacuum observations remain separate measurements.

| Measure | Acceptance basis |
| --- | --- |
| Full, unchanged and changed-file wall time | Owner-approved absolute or relative increase for each stage, including the minimum meaningful absolute change for short runs. |
| Peak worker memory | Maximum acceptable additional MiB and applicable deployment memory ceiling. |
| Storage | Additional bytes per million live occurrences and acceptable total capacity at the intended retention and replica count. |
| WAL and churn | Additional WAL per full refresh and per edit, with the available replication or backup budget. |

Record the agreed figures in #471 with the target deployment assumptions. Until that decision and the paired run are recorded, operational acceptance remains open and the typed product endpoint remains in draft.
