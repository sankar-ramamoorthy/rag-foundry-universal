---
title: "Declaration occurrence costs on a representative repository"
date: 2026-12-03
type: proposal
status: tolerances agreed 2026-12-03; paired run not yet executed
related:
  - "[Phase 6 lifecycle acceptance #471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471)"
  - "[PostgreSQL layout comparison](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md)"
---

# Operational acceptance for declaration occurrences

**Tolerances agreed 2026-12-03; the representative run has not been executed.** The figures are in the table below and in #471. The owner reviews results before any representative Linux run. The existing limits on page bytes, query count and execution time already apply. The layout benchmark measured serialization and storage of precomputed occurrences. This run must include extraction and normal ingestion.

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

## Agreed tolerances

Each bound is the **larger** of a relative and an absolute allowance, so it does not tighten as repositories grow. A failed tolerance is an owner decision, not an automatic block. The paired comparison applies them to the median of per-trial paired deltas (`scripts/compare_occurrence_runs.py`).

| Measure | Tolerance |
| --- | --- |
| Wall time, per stage and corpus | delta <= max(10% of baseline median, 500 ms) |
| Peak worker RSS | delta <= max(5% of baseline, 50 MiB). **2 KiB per occurrence is a diagnostic, reported and never a verdict.** |
| Occurrence storage | <= 150 B per live occurrence (`declaration_blocks` total plus the `document_nodes` growth), and <= 5% of repository relation growth (informational below 1,000 occurrences) |
| Storage after 20 edits and ordinary vacuum | <= 1.5x a fresh load |
| Incremental WAL per full, unchanged or edited ingest | delta <= max(5% of baseline WAL, 64 KiB), and <= 200 B per occurrence for corpora of at least 1,000 occurrences |
| Database read work | <= 4 queries, <= 1 MiB scanned (a late page reads one or two blocks) |
| Warm page p95 | <= 50 ms (provisional) |
| Late page | <= max(2x first page, first page + 2 ms) |
| Canonical IDs, edges, vectors, embedded artifact count | identical between baseline and candidate |
| Document UUIDs | stable **within incremental ingestion** (one database: an unchanged re-ingest keeps every UUID). Equality **across independently created databases** is not expected and is not compared. |

Reading the normalized figures: PostgreSQL allocates whole 8 KiB pages and writes full-page images of pages first touched after a checkpoint. The runner therefore records allocated heap, index and TOAST bytes beside the live payload bytes (allocation overhead), and WAL both in total and with `wal_fpi x 8192` bytes set aside. Noise floors (500 ms, 5 MiB, 64 KiB) exist for the same reason; a per-occurrence figure from a corpus of a few hundred occurrences is dominated by page granularity and must not be quoted alone.

## What is measured

The question is the **declaration-specific overhead** (candidate minus baseline) of extraction and persistence under a mock embedder. It is not the cost of production ingestion with a real embedder; do not quote it as such.

- **Corpora.** C1 this repository at `3fcdb07` (`build_occurrence_corpus.py foundry`); C2 the pinned multilingual composite in [corpus-c2.json](corpus-c2.json) (TypeScript, Java and Rust; `... c2`); a synthetic dense file (`... dense`, 10,000 declarations) for late-page reads, because Foundry's densest file has 45. The frozen fixtures cover correctness only.
- **Isolation.** A dedicated PostgreSQL **instance** (same major version as the deployed stack, no other clients, one stage at a time), a fresh database per trial pair at each implementation's migration head, and a separate vector-service process per implementation on its own loopback port with `EMBEDDING_PROVIDER=mock`, `VECTOR_DIMENSION=1024`. `pg_stat_wal` is cluster-wide, so a shared instance invalidates the WAL figures; the runner records `client_backends_by_database` and the cluster `system_identifier` as evidence.
- **Trials.** At least five alternating pairs per corpus (baseline first, then candidate first, and so on), after a one-file dry run of each implementation. Stages `full`, `unchanged`, then `edited`, each in a fresh process; the runner issues `CHECKPOINT` first.
- **Peak RSS** is `ru_maxrss` of each stage's own fresh worker process: independent per trial and per stage. It includes harness imports (equal in both arms; `worker_rss_before_stage_bytes` shows them) and excludes the vector service and PostgreSQL.
- **Storage** counts `pg_total_relation_size` of `declaration_blocks` (heap, indexes, TOAST) plus the candidate-minus-baseline growth of `document_nodes` (the two new columns); the all-tables growth is the cross-check.
- **WAL** is incremental: candidate minus baseline for the same corpus and stage, from the LSN difference and from `pg_stat_wal` (records, full-page images, bytes). Total WAL is reported separately.
- **Phase timings** split each stage into graph build, graph persist, embedding and other (`phase_seconds`), so the declaration cost can be read against the whole ingest.
- **Identity.** After each stage the runner digests canonical IDs, relationships and vector rows from the database. `--identity-state` carries the canonical-ID-to-UUID map between the stages of one database for the UUID survival check.

## Runbook (Linux host, after the owner authorises the run)

1. Export the baseline (`c296ad9`) and candidate (`3fcdb07`) checkouts outside the main checkout; build the corpora with `scripts/build_occurrence_corpus.py` and note each digest. The C2 digest must equal `export.observed_sha256` in the manifest, or the difference is explained first.
2. Start the dedicated instance. For each trial and each implementation in alternating order: create `occurrence_baseline_test` or `occurrence_candidate_test`, apply that checkout's migrations, start its vector service, then run `scripts/measure_occurrence_ingestion.py` for `full`, `unchanged` and `edited` with the same `--corpus` directory and one `--identity-state` file per database. Save stdout to `RESULTS/<corpus>/<baseline|candidate>/trial<N>-<stage>.json` under the main checkout's `DOCS/test_results/_raw/`, then run `scripts/raw_index.py update`.
3. On the candidate, after `full`, run `scripts/measure_occurrence_reads.py` (use the dense corpus for the late-page evidence) and save `reads.json`. For churn, apply a fixed sequence of 20 add/remove edits, run the last `edited` stage with `--vacuum`, and save it as `churn.json`.
4. `python scripts/compare_occurrence_runs.py RESULTS --json verdicts.json`. Report medians, ranges and the deltas, and state plainly any tolerance that fails. A missing or noisy sample is repeated, not explained away.

The CI job exercises the runner and the reads measurement on a one-file corpus so that they are known to work before the representative run; that smoke proves the tooling, not the cost.
