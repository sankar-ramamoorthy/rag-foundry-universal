---
title: "Why two FastAPI apps stopped repository ingestion"
date: 2026-11-29
type: investigation
status: complete
related:
  - "[Phase 6 defect #459](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/459)"
  - "[Route registration identity](/DOCS/adr/ADR-058-route-registration-identity.md)"
---

# Why two FastAPI apps stopped repository ingestion

## What the operator saw

Two attempts to ingest OpenWorker reached the graph write and failed. PostgreSQL reported `ON CONFLICT DO UPDATE command cannot affect row a second time`. The write rolled back. Since this was the first ingestion, the repository orientation endpoint returned 404. The lab recorded both attempts in its November 29 handoff. The failing jobs' exact source revisions were unavailable.

## How we found the offending rows

The database message narrowed the search to rows **within one insert statement**. An existing row from an earlier attempt was a poor explanation because updating an existing row is the purpose of the upsert. The SQL log showed a JSON filename, but only as the first parameter in the batch. It gave us no evidence that JSON extraction was involved.

We replayed Foundry `4df2da8` against public OpenWorker commit `74e59b3c` and inspected the rows immediately before persistence. Counting by canonical ID **after combining all three graph producers** covered the exact input the database receives. Scanning Python imports alone would miss two of those producers.

| Producer | Proposed rows | Repeated keys |
| --- | ---: | ---: |
| Symbol graph | 67,553 | 0 |
| Structural inventory | 729 | 0 |
| Service topology | 298 | 3 |

Of 68,580 rows, six accounted for all three collisions. The cloud app in `coworker/remote/service.py` and the local app in `coworker/server/app.py` each declared GET on `/v1/settings`, `/v1/capabilities`, and `/v1/health`. Both files lived under `coworker`. Foundry used that directory as its service identity, so both health handlers yielded `route:coworker:GET:/v1/health`. All three pairs fell into the same 1,000-row batch. Repeated Python imports had already been consolidated in the symbol graph.

## What would have gone wrong with a quick fix

Dropping the second row would let the write complete while making one route node stand for two independent endpoints. Keeping both handler edges would tell graph clients that either handler implements that one endpoint. Keeping only one edge would hide a real handler. Smaller batches could make the database accept successive updates to the same row and leave the same identity error in the graph.

## Repair and evidence

The producer now includes the source handler in the route ID. Repeated observations of one handler, method, and displayed path yield one node and one set of edges. A different handler gets its own node, even when both endpoints have the same title. The design and rebuild implications are recorded in [ADR-058](/DOCS/adr/ADR-058-route-registration-identity.md).

A two-file fixture reproduced the original PostgreSQL error through Foundry's graph build and persistence entry point. With the fix, two successive builds each persisted both endpoints and their correct handler and service edges, and the endpoint document IDs survived the rebuild. The fixture also repeats a decorator to check that identical evidence is coalesced. [PostgreSQL regression test](/ingestion_service/tests/api/test_repo_generation_integration.py)

Replaying the corrected graph builders on the same OpenWorker snapshot produced 68,580 distinct IDs for 68,580 rows. Both health registrations survived, one scoped to `coworker/remote/service.py#health` and one to `coworker/server/app.py#health`. A separate run through the normal graph persistence entry point committed the full graph to an isolated PostgreSQL database. Querying the committed rows confirmed all 298 routes. This verified the failing stage locally. Embedding and deployed ingestion were outside the replay.

## A one-minute interview answer

> A repository ingest failed twice on what looked like a database conflict. The important clue was “a second time.” PostgreSQL was telling us that one statement targeted the same row twice. We counted the actual rows going into that statement and traced each duplicate back to its producer. Out of more than 68,000 rows, six came from two FastAPI apps that happened to expose the same three URLs. Our graph treated their shared package directory as the identity of both apps. Dropping duplicates would have made ingestion look healthy while returning misleading handler information. We included the source handler in the route identity, then rebuilt a two-app fixture twice against PostgreSQL and checked the stored edges and IDs. That gave us a test for both the visible outage and the quieter data-quality failure a quick fix would have introduced.
