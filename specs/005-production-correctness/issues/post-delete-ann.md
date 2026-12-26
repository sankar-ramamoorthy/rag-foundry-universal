# WP-R3/R4 follow-up: post-delete ANN recall

Tracking: [#176](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/176)
(CI symptom: #607)

Status: reproduced on both pgvector versions; **fallback approved by the owner
2026-12-25**, with the conditions below. Implementation is a separate PR, and
nothing is deployed. Whether a deployed database has ever returned too few rows
is not known.

This is a retrieval correctness defect. A filtered search can return nothing
although matching rows exist, with no error. The existing test that catches it
stays as it is.

## Evidence

### First observation (#160)

Calibration run 35220047904 at d0b6603 ingested and deleted 1,024 + 4,096 + 1,144
benchmark vectors. All 11 ingestion integration checks passed. The following ANN
suite inserted its 60-row fixture and three searches returned zero rows. Earlier
runs without the bulk churn passed.

### Reproduction, 2026-12-25

The CI integration step order, replayed on a fresh database in disposable
containers, then the suite's 60-row fixture and a probe that forces the HNSW
path (30 rows match, 5 requested). When the ANN step is reached the table holds
no live rows and about 6,000 dead ones.

| pgvector | Replays that underfilled |
| --- | --- |
| 1.0.0 (CI's `pg15` image) | 3 of 8 |
| 0.8.1 (the version the running database uses) | 6 of 8 |

In every failing replay:

| Query | Rows of 5 |
| --- | --- |
| as shipped (`ef_search` 100, iterative scan, 20,000 tuples) | 0 |
| `ef_search` 1000, `strict_order`, or scan budget and memory x50 | 0 |
| exact scan | 5 |
| as shipped after `VACUUM` | 5 |

Eight replays are too few to say the two versions differ in frequency. The
reading that dead entries leave live rows unreachable in the graph fits these
results but was not proven by inspecting the index.

### What did not underfill

On 0.8.1, 12 synthetic churn runs (5,000 to 6,000 vectors deleted, then 60 to
5,000 live, table analysed, `k` 20) returned full results with recall 1.0 against
an exact query, before and after `VACUUM`. That includes re-ingesting identical
vectors with the planner using HNSW. So the conditions that trigger it in normal
operation are not established. The observed case is a table emptied and refilled.

## Owner approval and conditions (2026-12-25)

1. The exact-search fallback applies to repository and document retrieval.
2. The 5 s limit is accepted **provisionally**, subject to performance evidence.
3. All repository, generation and document filters are preserved.
4. Legitimate underfill is distinguished from fallback failure.
5. Observability covers fallback frequency, result counts, latency and timeouts.
6. The latency estimate below is not a verified upper bound.

For conditions 4 and 5 the implementation records an outcome for every short
search (confirmed underfill, rows recovered, timed out, failed), returns it to
the caller as an additive response field, and keeps counters the operator can
read.

## Proposed fix

One change in `PgVectorStore.similarity_search`: **when a filtered search returns
fewer than `k` rows, run it again as an exact query and return that result.**

- The exact query has the same `WHERE` clause, built by the same
  `_build_filter_conditions`, and orders by `(vc.vector <=> q) + 0`, which the
  HNSW index cannot serve.
- It runs under a local `statement_timeout` (proposed: 5 s). On timeout the
  search returns the index results it already had and logs a warning.
- Each fallback logs the filter keys and the two row counts. Never the query or
  any content.
- No migration, API, setting or re-embedding change.

### Legitimate underfill

Fewer than `k` rows may really match: a tiny repository, a language with few
files, or a document search with no documents. The exact query then returns the
same rows, and costs one more query each time. It is not cached: a cached "there
are no more" would be wrong after the next ingestion.

### Repository and generation filtering

Both queries use one filter, so `repo_id`, `ingestion_id`, `source_type` and
`language` isolation cannot differ between them. All live callers pass a filter.

`rag_orchestrator` retries a code search without `source_type` when it gets no
rows. Today a false zero triggers that and silently brings in non-code content.
With this fix the retry happens only when no code row matches.

Unfiltered searches are left alone: no caller makes one. `search-by-doc` already
orders exactly within one document.

### Cost

Disposable container, 4 CPUs, 1024 dimensions, synthetic vectors, 72,505 rows,
40 queries each, `k` 20. Both queries return the same columns. Median
milliseconds; a fallback adds the last column to the first.

| Filter matches | Plan of current query | Current | Exact fallback |
| --- | --- | --- | --- |
| 5 rows (legitimate underfill) | filter index | 13 | 12 |
| 500 | filter index | 17 | 16 |
| 2,000 | filter index | 27 | 25 |
| 10,000 | filter index | 74 | 72 |
| 20,000 | filter index | 128 | 124 |
| 40,000 | HNSW | 302 | 304 |
| document search, none | filter index or scan | 24 | 22 |

A fallback adds one exact query to the search that came up short. In these runs
that was at most about as long again. **This is not a verified upper bound:** it
rests on one machine, synthetic vectors, one corpus size and no concurrent load.
The exact query's cost grows with the rows it has to examine, and only the
statement timeout limits it. A document search with no matches scans the table,
so its cost grows with all chunks, not only documents.

### Alternatives not proposed

| Alternative | Why not |
| --- | --- |
| Raise `ef_search`, strict order, larger scan budget | tried; no effect |
| `VACUUM` or `REINDEX` in the delete or request path | blocking; excluded by #176 |
| Autovacuum tuning | narrows the window but does not close it; can follow separately |
| Always search exactly | about the same cost at these sizes, but unbounded as the corpus grows, and discards the index |
| One index per repository | schema and lifecycle change far larger than the defect |

## Limits

- Only underfill is detected. A full result with poor recall is not. The churn
  runs above showed none, which does not rule it out.
- Timings come from synthetic vectors on a development machine, not from a
  deployed corpus.

## Tests and evaluation

Written first, in `vector_store_service/tests/`:

1. Deterministic regression: eligible rows far from the query, nearer rows
   excluded by the filter, `ef_search` 1, iterative scan off, index path forced.
   The index returned nothing in 25 of 25 trials while rows matched.
2. Legitimate underfill returns exactly the matching rows.
3. Rows of another repository or generation are never returned by the fallback.
4. A search that returns `k` rows runs one query and gives today's result.
5. A timed-out fallback returns the index results.
6. The existing tests in `test_ann_index_usage.py` unchanged. The new database
   tests are appended after them: CI runs database tests file by file, and rows
   written in an earlier step would change the conditions those tests meet.

Before merge, under `DOCS/test_results/`: the eight replays on each pgvector
version, the churn recall runs and the latency table, repeated on the change.
A healthy search returns exactly what it does now, so no model evaluation is
proposed.

## Still open

CI and Compose use the floating `pg15` image, now 1.0.0, while the running
database is 0.8.1. Pinning CI to the deployed version would test what runs. This
was not part of the approval.

## Required work and acceptance

- [x] Reproduce with exact-search eligible-row counts and actual pgvector version.
- [x] Compare before and after isolated VACUUM; the original failing test is
      retained.
- [x] Deterministic regression owned by the vector service. Keep benchmark
      databases separate for performance, without hiding this lifecycle case.
- [x] Implement the chosen mechanism. No global blocking VACUUM in a delete route
      and no unbounded scan: the exact query runs under a statement limit.
- [x] Verify recall and latency after large delete and re-ingestion, preserving
      unrelated corpora and service and database ownership
      ([report](/DOCS/test_results/2026-12-25-176-exact-search-fallback.md)).
- [ ] Separate implementation PR, green CI, evidence and target-host check.

Coordinate with #166 (delete and generation), #167 (retrieval correctness), #170
(availability) and #171 (post-delete query in the lifecycle smoke test).
