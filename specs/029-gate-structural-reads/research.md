# Research: what the four structural reads actually bound (decision D3)

**Spec**: [spec.md](spec.md) (029, issue #592). **Status**: analysis for owner decision D3, 2026-12-24. **Read-only**: it introduces no limit and changes none. Nothing was run against a live system; the evidence is the source at `4fa2f13` (`main`) and the existing S1 to S3 and T052 reports.

## The question

The owner asked to keep three kinds of bound apart and to establish whether the existing product operations **enforce** each, rather than relying on observed response sizes:

- **Computational**: how much work one request can cause.
- **Result cardinality**: how many items one response can contain.
- **Serialized response bytes**: how large the bytes on the wire can be.

"Enforced" means a check in code that refuses or stops at the bound. "Observed" means a measurement that happened to be small.

## Summary

| Route | Computational | Cardinality | Serialized bytes |
|---|---|---|---|
| `declarations` | **Enforced** | **Enforced** | **Enforced**: 256 KiB on the body, otherwise `resource_limit` 413 |
| `symbols` | **Enforced** | **Enforced** | **Not enforced.** No output check, no string-length cap |
| `relationships` | **Enforced** | **Enforced** | **Not enforced.** Same |
| `trace` | **Enforced** | **Enforced** | **Not enforced.** Same |

Three results follow, each argued below.

1. Computation and cardinality are enforced on all four routes.
2. Only `declarations` has an enforced byte bound.
3. For `symbols`, `relationships` and `trace` no byte bound that is both **enforced** and **useful** exists today. The only enforced ceilings are the admission limits of the loaded graph (tens to hundreds of MiB), which is far above the 524,288-byte consumer limit. The measured worst cases (44 to 58 KiB) are observations; they sit about 9 times under the consumer limit, but nothing in the chain stops a larger one.

## Computational bounds (all enforced)

| Bound | Value | Where | On reaching it |
|---|---|---|---|
| Request deadline for the graph routes | 18 s (adapter's own is 20 s) | `product_graph_routes.py:75` | `unavailable` with a retry hint |
| Graph wait on a cold graph | effective 11 s (deadline minus 7 s, and no more than the configured 12 s) | `product_graph_routes.py:77`; `product_graph_access.py` `AdmissionLimits.cold_wait_seconds` | `unavailable` |
| Enrichment | at most 5 s | `product_graph_routes.py:76` | the enrichment is reported as limited, not silently dropped |
| Admission: nodes, relationships, metadata, graph bytes | 100,000, 200,000, 110 MiB, 1 GiB (defaults, `PRODUCT_GRAPH_*`) | `product_graph_access.py` `AdmissionLimits` | `resource_limit` before the graph is built |
| Concurrent cold loads, queue | 1, 4 | same | `unavailable` |
| Symbol candidate set | 10,000 | `product_graph.py:157` (check at 265) | a limit, never a truncated list |
| Edges scanned for one anchor | 20,000 | `product_graph.py:288` | `resource_limit` 413 |
| Edges examined by one trace | 100,000 | `product_graph.py:590` | `resource_limit` |
| Declaration checks per symbol result | 8 files, 8 pages each | `product_graph_location.py:49-50` | reported as not checked |
| Declarations: bytes scanned, queries, time | 1 MiB, 32, 5 s | `ingestion_service/src/core/source_navigation.py:68-71` | `SCAN_LIMIT_EXCEEDED` or `DEADLINE_EXCEEDED`, mapped to `resource_limit` |

The 20 s deadline is the gate's operative bound for these reads (D5): the gate's idle read timeout of 330 s on the runtime listener is only a backstop.

## Cardinality bounds (all enforced)

| Route | Item bound | Where |
|---|---|---|
| `symbols` | `limit` 1 to 50 (default 10) else `invalid_request` 400; cursor 4,096 chars | `product_graph_routes.py:84-85, 403` |
| `relationships` | `limit` 1 to 50 edges per page; at most 10 `relation_types` values (5 distinct kinds); list fields in an edge's evidence at most **64** items (`call_sites`, `imports`, `bases`) | `:84, 473, 712`; `product_graph.py:284` |
| `trace` | `max_depth` at most 6 (default 2), `max_nodes` at most 30 (default 12), gaps at most 50, evidence lists at most 64 | `product_graph.py:585-587`; `product_graph_routes.py:992-993` |
| `declarations` | `limit` 1 to 64 per page | `ingestion_service/src/core/declaration_navigation.py` (`read_declarations`) |

These are checks in code that return a limit or an error, so the number of items in a response has a hard ceiling.

## Serialized byte bounds

### `declarations`: enforced

The body is serialized once and refused if over `MAX_RESPONSE = 256 * 1024` (`source_navigation.py:67, 589-600`); the failure is `RESPONSE_TOO_LARGE`, which the product API reports as `resource_limit` 413 (`product_routes.py:67-68`). That is a real byte bound. Two things are **not** established here: the size of the product envelope that wraps the body (fixed fields and a short limitations list, not measured), and that nothing downstream enlarges the body beyond it.

### `symbols`, `relationships`, `trace`: not enforced

No check measures the serialized response (searched `product_graph_routes.py`, `product_graph.py`, `product_graph_access.py`, `product_graph_location.py` for `json.dumps` of a result, `len(...encode())`, `RESPONSE_TOO_LARGE`, `max_response`; the only `json.dumps` calls build cursors and hashes). The cardinality caps limit how many items there are; nothing limits how long each item's strings are:

- The string fields returned are `canonical_id`, `path`, `symbol_path`, `from_id`, `to_id`, `from_path`, `to_path`, `parent_id`, `symbolic_label`, each of up to 64 `bases` entries and 64 import `name` and `alias` values, and `method_name`.
- On output they are checked only to be non-empty text (`product_graph.py:452-453`). No maximum length is applied.
- The input caps (`MAX_QUERY_CHARS` 4,500, `MAX_PATH_CHARS` 4,096) govern what a caller may **send**, not what the index may **return**: a stored identity longer than the input cap can appear in a response even though it cannot be asked for by name.
- Ingestion applies no length cap or truncation to these strings (searched `ingestion_service/src/core/codebase` and `shared` for slicing, `truncate`, `max_len`, name and label caps: none relevant found).

**What does bound them, indirectly.** (a) Ingestion fails the whole run if any stored artifact's text exceeds `INGESTION_MAX_ARTIFACT_BYTES` (default 1,048,576; `ingestion_service/src/core/config.py:25`, enforced in `codebase_persistence.py` `iter_artifact_pages`), so a name or base expression taken from one artifact's source cannot exceed about 1 MiB. **This is an inference**: I did not verify that every extractor emits only substrings of its artifact. (b) A response can only contain data from the loaded graph, which admission limits to 110 MiB of metadata and 1 GiB estimated. These are real, enforced, and useless as a response bound: a derived worst case from (a) is tens of GiB per page, and from (b) is above 100 MiB, against a consumer limit of 0.5 MiB.

**What was observed.** Relationships with 50 edges and long identities and 64 sites per edge: 44.1 KiB. Trace of 30 nodes: 22.8 KiB with short names, 38.6 KiB with long names, 41.9 KiB with 64 sites, 57.8 KiB with both (synthetic); depth-6 trace on HTTPX: 47,107 B on the wire. The ratio of 524,288 to 57.8 KiB is about 8.9. That is a good margin for realistic repositories and is **not a bound**: a repository whose symbol names or base expressions are very long, or a deliberately crafted one, is not stopped by anything on the path.

### What happens if a response is too large

Nothing on the path refuses it. The orchestrator returns it, the gate streams it (`proxy_buffering off`, no cap), and the **consumer's own** limit is the only enforcement. The Foundry adapter's limit is 524,288 decoded bytes (spec 023 FR-053). The investigation runtime's limit is a consumer-side fact not known here; the owner is obtaining it (FR-026, AC-24).

## Request-side limits and a correction to the spec

The request-side caps are enforced: identity 4,500 chars, path 4,096, cursor 4,096, at most 10 relation types. The gate itself limits the request line to its header buffer (`large_client_header_buffers 4 16k`, `default.conf.template:93,118`) and has **no** `error_page` for it. So a request line over the buffer is refused by nginx itself with its own **414**, not by the gate's plain 404.

This matters for structural reads: canonical identities contain `/` and `#`, and a long or non-ASCII identity percent-encodes to up to 3 to 9 times its length (4,500 characters of 3-byte text would be about 40 KiB, over 16 KiB). An ordinary identity is far under the limit. The spec's FR-060 said every refusal is the same plain 404; that is true of the gate's **routing** decisions and not of this nginx-level refusal. FR-060 is corrected in spec.md to say so. Behaviour is unchanged (spec 023 FR-047 keeps request-size handling as without the gate).

## Options for D3 (none authorised; none introduces or changes a limit now)

| # | Option | Effect | Cost or risk |
|---|---|---|---|
| O1 | **No gate ceiling; accept that the three graph routes have no enforced byte bound; make the consumer-side limit evidence a condition of enabling** | Spec as written. Cardinality and computation remain enforced; the byte question is answered by the consumer's own limit. | A response above the consumer limit is rejected by the consumer, not prevented. Residual risk is named, not hidden. |
| O2 | Later, a product-side serialized-byte check on `symbols`, `relationships` and `trace`, the way `declarations` has one | Converts "observed" into "enforced". The gate stays unchanged. | A **new limit** on spec 028's routes: a separate issue and a contract change. Not authorised now. |
| O3 | A gate-level response ceiling | Would bound all routes in one place. | No stock nginx directive that I know of caps a proxied response body (not verified); it would need scripting in the security boundary and would cut a streamed response after its status was sent, a new failure mode. Not recommended. |
| O4 | Admit only `declarations` first (enforced byte bound) and the other three after O2 or evidence | Smallest enforced-only change. | Gives up most of the value now, and revisits the accepted D1 route set. |

**Recommendation**: O1 with the condition above, and file O2 as a follow-up issue the owner may schedule. That keeps this spec free of new limits, keeps D1 as accepted, and states plainly which part of the byte bound is observed. If the owner wants an enforced byte bound **before** anything is enabled, O4 is the way to have it, and D1 would be narrowed to match.

## What this changes in the spec

- D3 row and FR-052: the finding is recorded and the options are listed.
- FR-051 and the assumption about derivable bounds: a finite **enforced** byte bound exists only for `declarations`; the other three are reported as a D3 finding, as FR-051 required.
- SC-005: stated per route (enforced for `declarations`; observed and cardinality-limited for the others) rather than as one derived number.
- FR-060: corrected for nginx's own 414.
- AC-24: unchanged; it is where the consumer-side limit evidence enters.

## Not verified

- That every extractor's emitted strings are substrings of the artifact they came from (the inference in (a)).
- The size of the product envelope on `declarations` and whether the orchestrator adds to the ingestion body.
- Anything about the runtime, its limits and its behaviour on refusal (owner-supplied, not read).
- That no stock nginx directive can cap a proxied response body (stated from memory, not tested).
- Behaviour on a live deployment. Everything here is from source and from the existing measurement reports.
