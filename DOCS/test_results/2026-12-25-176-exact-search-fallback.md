---
title: "Exact-search fallback for underfilled vector searches (#176)"
date: 2026-12-25
type: test-result
status: accepted
tags: [retrieval, pgvector, correctness, performance, issue-176, issue-607]
related:
  - "[Fix proposal and approval](/specs/005-production-correctness/issues/post-delete-ann.md)"
---

# Exact-search fallback: evidence

**Change**: a filtered vector search that returns fewer than `k` rows is rerun
as an exact query with the same filter, under a 5 s statement limit.

**Summary**: it recovers the rows in every reproduction. Healthy searches are not
changed. **The 5 s limit does not hold for large result sets under concurrency**
and stays provisional.

All runs used disposable containers. Nothing was run against a deployment.

## Recovery

The CI integration test order up to the ANN suite, on a fresh database each
time, then a probe on the forced index path (30 rows match, 5 requested).

| pgvector | Replays | Raw index returned 0 | Fixed search returned 5 |
| --- | --- | --- | --- |
| 0.8.1 (the running database's version) | 8 | 5 | 8 of 8 |
| 1.0.0 (CI's `pg15` image) | 8 | 6 | 8 of 8 |

Every zero was reported as `underfill_recovered`.

A deterministic test (`ef_search` 1, iterative scan off, index path forced) makes
the index come up short on every run. With the change removed, a search for 3
matching rows returns none.

The ANN test file also failed in some replays, on
`test_source_type_filter_uses_typed_column_index` and
`test_language_filter_uses_typed_column_index`. These assert which index the
planner picks. They fail the same way on unmodified `main` (4 of 5 replays on
0.8.1) and are tracked in #620.

## Recall after delete and re-ingestion

12 churn runs on 0.8.1 (5,000 to 6,000 vectors deleted, 60 to 5,000 live,
`k` 20), measured before and after `VACUUM`: 480 searches, none underfilled, no
fallback, mean recall 1.0 against an exact query. These runs did not trigger the
defect, so they show no regression, not recovery.

## Cost at ordinary sizes

pgvector 0.8.1, 4 CPUs, 1024 dimensions, synthetic vectors, 92,505 rows,
40 queries each, `k` 20, one at a time. Milliseconds.

| Filter matches | Outcome | Search, median / p95 | Exact query alone, median |
| --- | --- | --- | --- |
| 5 rows | underfill confirmed | 26 / 28 | 13 |
| 500 | full | 18 / 20 | 17 |
| 2,000 | full | 27 / 29 | 27 |
| 10,000 | full | 73 / 92 | 72 |
| 20,000 | full | 126 / 163 | 126 |
| 40,000 | full | 304 / 324 | 301 |
| document search, none | underfill confirmed | 54 / 67 | 27 |

A full result runs no second query. A short one costs the index query plus the
exact query: about double in the two cases above.

## The 5 s limit

Exact query alone, large sets made by repeating 10,000 synthetic vectors, the
limit raised so that slower runs finish.

| Matching rows | One at a time, median | Eight at once, median / max |
| --- | --- | --- |
| 100,000 | 0.39 s | 5.2 s / 10.5 s |
| 300,000 | 0.74 s | 12.6 s / 33 s |
| 600,000 | 18.3 s | 34.6 s / 35.8 s |

At 100,000 rows, by concurrency, two rounds:

| At once | Median | Over 5 s |
| --- | --- | --- |
| 1 | 0.39 to 0.41 s | none of 4 |
| 2 | 0.43 to 0.44 s | none of 8 |
| 4 | 2.5 to 2.7 s | none of 16 |
| 8 | 5.1 to 5.2 s | 23 and 30 of 32 |

The cost grows much faster than the number of CPUs explains. The cause was not
investigated. The database ran with default settings (`shared_buffers` 128 MB,
2 parallel workers per query) on a host that was also running other services.

What this means:

- A **legitimate** underfill has fewer than `k` matching rows, so it examines
  few vectors and is far from the limit.
- The limit matters when the index has failed **and** the matching set is large.
  Then a fallback can time out, and the search returns what the index found,
  possibly nothing, as today, with `search_status` `fallback_timeout`.
- Keep 5 s for now and watch `fallback_timeout`. To place a deployment on this
  scale, count the largest generation:

  ```sql
  SELECT count(*) FROM ingestion_service.vector_chunks
  GROUP BY ingestion_id ORDER BY 1 DESC LIMIT 1;
  ```

No upper bound on the added latency has been verified.

## What an operator can see

- `search_status` on every search response: `full`, `underfill_confirmed`,
  `underfill_recovered`, `fallback_timeout`, `fallback_error`, `unfiltered`.
- A `search_fallback` log line for each short search: outcome, `k`, row counts,
  both durations, filter keys and error type. No query, filter value or content.
- `GET /v1/vectors/search-stats` on the vector store: searches, fallbacks,
  outcomes, rows recovered, and index and fallback durations, per process since
  start.

## What a caller of the orchestrator can see

A search that did not finish is distinct from one that finished and matched
nothing:

| Caller | Unfinished search |
| --- | --- |
| `POST /v1/rag/simple` | `search_incomplete: true`, with `search_status` |
| `POST /v1/rag` | the same two fields in `retrieval_plan`; envelope `coverage` is `unknown` and a limitation says why |
| Product ask (React UI) | the envelope above |
| Internal evidence search | `search_incomplete` holds the status; absent otherwise |
| Gradio | a notice above the answer |

The wording of the generated answer itself is not changed.

## Not covered

- Only underfill is detected, not a full result with poor recall.
- A code search that returns nothing is still retried without `source_type`,
  including after a timeout. The retry finishing does not clear the report.
- This does not resolve retrieval completeness in general. A search that
  reports no failure can still have missed relevant content: the index is
  approximate, retrieval is ranked and bounded, and unfiltered searches are not
  rechecked.
- No cold-cache run, no deployed corpus, no model evaluation.
