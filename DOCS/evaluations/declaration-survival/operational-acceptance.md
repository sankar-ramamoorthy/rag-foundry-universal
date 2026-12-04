---
title: "Declaration occurrence costs on a representative repository"
date: 2026-12-03
type: proposal
status: tolerances agreed 2026-12-03; driver and handoff prepared 2026-12-04; paired run not yet executed
related:
  - "[Phase 6 lifecycle acceptance #471](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/471)"
  - "[PostgreSQL layout comparison](/DOCS/test_results/2026-12-02-postgresql-declaration-storage.md)"
---

# Operational acceptance for declaration occurrences

**Tolerances agreed 2026-12-03; the representative run has not been executed.** The figures are in the table below and in #471. The owner reviews results before any representative Linux run. The existing limits on page bytes, query count and execution time already apply. The layout benchmark measured serialization and storage of precomputed occurrences. This run must include extraction and normal ingestion.

## Comparison

Use the same pinned Foundry source tree (`3fcdb07`, the input corpus) for both implementations. Use the parent of the occurrence foundation (`c296ad9`, the head of PR #469) as the baseline implementation and the head of PR #476 as the candidate. #476 is stacked on #475, which is stacked on #473, so it carries the producers, the navigation API and the measurement tooling; record its exact SHA. The candidate's own code is what is measured; the scripts always come from the candidate checkout. Record exact revisions, eligible file and declaration counts, language mix, PostgreSQL version, runner CPU and memory. Foundry supplies a real Python-heavy workload. The five-language fixtures separately establish behavior on the less common languages.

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

## Experimental design

**Question.** What does Phase 6 add to ingestion, in time, worker memory, storage and WAL, and does it leave identity, vectors and bounded reads intact? Baseline `c296ad9` is ingestion without occurrences; the candidate is #476's head. The only intended difference between the arms is the occurrence layer.

**A lifecycle** is one fresh database at one arm's migration head, one vector service, and one private copy of one corpus, used by successive stages and then dropped. There are 33:

| Corpus | Purpose | Paired lifecycles (5 trials x 2 arms) | Churn lifecycle (candidate) |
| --- | --- | --- | --- |
| `foundry` (C1) | Real Python-heavy workload (this repository at `3fcdb07`) | 10 | 1 |
| `c2` | TypeScript, Java and Rust (zod, gson, tracing; [corpus-c2.json](corpus-c2.json)) | 10 | 1 |
| `dense` | One synthetic file with 10,000 declarations: late-page reads, and the only corpus where one file dominates the occurrence data | 10 | 1 |

That is 90 stage processes in paired lifecycles (30 x 3) and 63 in churn lifecycles (3 x 21), 153 ingests in all.

**Inside a paired lifecycle** each stage is a fresh process (so peak RSS is per stage) preceded by `CHECKPOINT`:

| Stage | Operation | What it shows |
| --- | --- | --- |
| `full` | Ingest the tree into an empty database. | Cold cost of extraction and persistence; storage per occurrence; embedded artifact count. |
| *(reads, trial 1, candidate only)* | Page the densest file first, middle, last, then warm repeats; EXPLAIN. | Bounded retrieval: queries, bytes scanned, first versus late page, p95. |
| `unchanged` | Ingest the identical tree again. | Reuse: no new embeddings, no cost from occurrences of untouched files, document UUIDs unchanged within this database. |
| `edited` | Append one declaration to the first source file in sorted order, then ingest. | Incremental cost of changing one file: only that file's blocks should be rewritten. |

Trial 1 runs the baseline arm first and trial 2 the candidate first, alternating, so ordering and cache effects cancel in the paired medians. Both arms ingest byte-identical corpus copies with the same mock embedder; the driver stops if the candidate's occurrence count does not rise by exactly one after the edit.

**Churn lifecycle** (candidate only): `full`, then 20 `edited` stages alternating add and restore on the same file, `VACUUM` after the last. It shows whether repeated replacement of one file's blocks bloats storage.

## How results are compared and read

1. **Pairing.** Trial N of the baseline pairs with trial N of the candidate, per corpus and stage. The statistic is the **median of the five paired deltas** (candidate minus baseline), compared with the bound in the tolerance table; the bound is the larger of a relative and an absolute allowance.
2. **Verdicts** are `pass`, `fail`, `diagnostic` (reported, never gating: RSS per occurrence) or `missing` (no data, exit 2). A `fail` goes to the owner as a decision; it is not an automatic block and not a reason to adjust a bound after seeing the data.
3. **Equivalence is mandatory.** Canonical IDs, relationships, vector rows and the embedded artifact count must be identical between the arms in every pair. A difference is a correctness finding, not noise.
4. **UUIDs** are compared only within one database (unchanged re-ingest keeps all of them), never across the two arms.
5. **Reading the numbers.** Storage and WAL are read together with allocation overhead and full-page images (see above). A per-occurrence figure from a small corpus is dominated by page granularity. Ranges and absolute deltas are reported beside the median. Wall-time deltas are the declaration-specific overhead under a mock embedder, not production ingest cost.
6. **What the run cannot conclude:** production latency with a real embedder; behaviour under concurrent load; Python equivalence with the legacy parser (WP4); anything about corpora not run.

## Known weaknesses to decide before the run

These are properties of the current tooling, stated so the owner can accept or change them first.

1. **No noise criterion.** The verdict uses the median of five paired deltas; ranges are reported but do not affect it. With sub-second stages a 500 ms bound can be dominated by noise. Proposal: mark a measure `inconclusive` when the spread of its paired deltas exceeds the bound itself, and repeat with more trials rather than read the median.
2. **The churn ratio is insensitive.** It divides `declaration_blocks` plus the **whole** `document_nodes` table after churn by the same before churn. `document_nodes` holds file text and dwarfs the blocks, so the ratio sits near 1.0 even if the blocks bloat tenfold. Proposal: use `declaration_blocks` alone (and report its dead tuples and size per edit); judge the `dense` corpus, where one file is the whole occurrence mass, as the meaningful churn result.
3. **Per-occurrence WAL is lenient for `unchanged` and `edited`.** It divides by all occurrences in the corpus although one file changes, so the `max(5%, 64 KiB)` bound is the real check for those stages; the 200 B per occurrence bound is meaningful for `full`.
4. **The baseline arm has not yet run through the runner.** CI exercised the runner only on the candidate. A one-file pre-flight of the driver (both arms, `--trials 1`, tiny corpus) on the Linux host would expose a baseline-path or environment problem cheaply before the 33 lifecycles; it needs the owner's go-ahead like any execution.
5. **One edit location per corpus** (first sorted source file) and five trials per corpus; no warm-up trial, so the first lifecycle is cold. Alternation and the median absorb this, not remove it.

## Runbook (Linux host, after the owner authorises the run)

**Preconditions (check, do not assume).**

1. Authorisation: the owner has reviewed the handoff and said to start. Nothing here runs before that.
2. Two clean checkouts outside the main checkout: baseline at `c296ad9`, candidate at the recorded #476 head. Each has its migrations and the same Python environment (`--python`) with dependencies installed. Run `git -C <checkout> status --short` to confirm both are clean; the driver records both revisions.
3. A dedicated PostgreSQL instance with the pgvector extension, the same major version as the deployed stack, no other clients, loopback only, and a role allowed to create and drop databases. Record `SELECT version()` (the driver does).
4. Corpora built outside the checkouts and digests noted:
   `python scripts/build_occurrence_corpus.py foundry --out /work/c1`, `... c2 --out /work/c2`, `... dense --out /work/dense`. The C2 digest must equal `export.observed_sha256` in [corpus-c2.json](corpus-c2.json), or the difference is explained first. The C2 fetch needs network access to GitHub; nothing else does.
5. Time: the five-trial schedule is 33 database lifecycles (5 trials x 2 arms x 3 corpora, plus 3 churn runs), each with a full ingest, an unchanged re-ingest and an edit. Keep the host otherwise idle and expect a long wall time; run the plan once with `--trials 1` first if a time estimate is wanted (that run is also not authorised until the owner says so).

**Run.** The driver prints the schedule and touches nothing unless `--execute` is given. Print it first and attach it to the report.

```
python scripts/run_occurrence_acceptance.py   --baseline /work/baseline --candidate /work/candidate   --corpus foundry=/work/c1 --corpus c2=/work/c2 --corpus dense=/work/dense   --admin-url postgresql://USER:PASSWORD@127.0.0.1:PORT/postgres   --results "$MAIN_CHECKOUT/DOCS/test_results/_raw/occurrence-run-<date>" --trials 5
# then the same command with --execute
```

For each corpus and trial it creates a fresh database per arm, applies that checkout's migrations, starts a separate vector service (mock embedder, 1024 dimensions), runs `full`, `unchanged` and `edited` in fresh processes, drops the database, and alternates which arm runs first. On trial 1 the candidate also gets the bounded-read measurement (`reads.json`, taken after `full`). Per corpus it then runs one candidate churn sequence of 20 add/restore edits with `VACUUM` after the last (`churn.json`). The edit is one appended declaration in the first source file in sorted order (`run-manifest.json` lists the targets). The driver stops with an error if the candidate's occurrence count does not grow by exactly one after the edit, because that trial would not be valid.

**Compare.** `python scripts/compare_occurrence_runs.py "$RESULTS" --json "$RESULTS/verdicts.json"`. Exit status 2 means samples are missing: repeat them, do not explain them away. Report medians, ranges and absolute deltas with the percentages, and state plainly any tolerance that fails. A failed tolerance goes to the owner as a decision.

**Evidence.** Raw results stay under the main checkout's `DOCS/test_results/_raw/` (git-ignored); run `python scripts/raw_index.py update` and link the index, not the files. Write the report in `DOCS/test_results/` and comment on #471.

**Stop and ask the owner if** the C2 digest differs and cannot be explained; a database or vector service cannot be isolated; the baseline and candidate disagree on canonical IDs, relationships or vector rows (that is an equivalence failure, not noise); migrations fail on the candidate; or any run needs a step this runbook does not describe.

**Known limits, state them in the report.** The mock embedder removes provider latency, so wall-time deltas are the declaration-specific overhead and not the cost of production ingestion. Peak RSS covers the worker process only. The driver runs trials serially on one host; it does not exercise competing ingests (covered by the integration test `test_competing_ingest_and_delete_are_refused_while_a_failing_attempt_owns_the_repository`). The pg15 CI service differs from a tuned instance; record the settings the runner captures. Python-only equivalence of occurrences with the legacy parser is a separate concern (WP4).

The CI job exercises the runner and the reads measurement on a one-file corpus so that they are known to work before the representative run; that smoke proves the tooling, not the cost. The driver is exercised by unit tests of its schedule and edits and by its plan output; its first real execution is the authorised run, so expect to fix a script problem rather than a measurement problem if the first trial fails early.
