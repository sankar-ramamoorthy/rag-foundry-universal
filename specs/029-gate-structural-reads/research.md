# Research: what the four structural reads actually bound (decision D3)

**Spec**: [spec.md](spec.md) (029, issue #592). **Status**: analysis for owner decision D3, 2026-12-24; **revised the same day** after the owner relayed the PeriAgent-side assessment (see "Reconciling the limits by direction"), which corrected two errors in the first revision. D3 is now decided (see "Decision"). **Read-only**: it introduces no limit, selects no value and changes nothing. Nothing was run against a live system; the evidence is the source at `4fa2f13` (`main`) and the existing S1 to S3 and T052 reports.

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
3. For `symbols`, `relationships` and `trace` no byte bound that is both **enforced** and **useful** exists today. The only enforced ceilings are the admission limits of the loaded graph (tens to hundreds of MiB), which is far above any consumer limit. The measured worst cases (44 to 58 KiB) are observations, and nothing in the chain stops a larger one.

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

**What does bound them, indirectly.** (a) Ingestion fails the whole run if any stored artifact's text exceeds `INGESTION_MAX_ARTIFACT_BYTES` (default 1,048,576; `ingestion_service/src/core/config.py:25`, enforced in `codebase_persistence.py` `iter_artifact_pages`), so a name or base expression taken from one artifact's source cannot exceed about 1 MiB. **This is an inference**: I did not verify that every extractor emits only substrings of its artifact. (b) A response can only contain data from the loaded graph, which admission limits to 110 MiB of metadata and 1 GiB estimated. These are real, enforced, and useless as a response bound: a derived worst case from (a) is tens of GiB per page, and from (b) is above 100 MiB, against the runtime's 2,000,000-byte response limit and 128,000-byte prompt budget (owner-relayed, below).

**What was observed.** Relationships with 50 edges and long identities and 64 sites per edge: 44.1 KiB. Trace of 30 nodes: 22.8 KiB with short names, 38.6 KiB with long names, 41.9 KiB with 64 sites, 57.8 KiB with both (synthetic); the relationships and trace figures are route responses measured through the real route on synthetic graphs (S2 and S3 reports). That is a good margin for realistic repositories and is **not a bound**: a repository whose symbol names or base expressions are very long, or a deliberately crafted one, is not stopped by anything on the path. (An earlier revision also cited "47 KiB on HTTPX"; that figure is not a product response size, see the correction below.)

### What happens if a response is too large

Nothing on the path refuses it. The orchestrator returns it, the gate streams it (`proxy_buffering off`, no cap), and the only enforcement is the **receiving client's own** limit. Which limit applies depends on who receives it, which is where the first revision of this note went wrong.

## Reconciling the limits by direction

The first revision compared response sizes with 524,288 bytes and called that "the consumer limit". That was the wrong direction. Spec 023 FR-053 bounds what the **Foundry adapter reads from the runtime** (runtime to Foundry, listener 8081). Structural reads travel the other way: the investigation runtime reads Foundry evidence through the gate (listener 8080), so the runtime's limits are the ones that matter. They were unknown until the owner relayed the PeriAgent-side read-only assessment (the owner's record is LAB commit `63d1e12`). **That assessment was not read here; every runtime figure below is owner-relayed, not verified.**

| Direction | Receiver | Limit | Source | Bearing on structural reads |
|---|---|---|---|---|
| Foundry evidence to the runtime, through the gate | the runtime | 2,000,000-byte response limit; 15 s total timeout | owner-relayed | The transport limit that applies |
| Foundry evidence to the runtime | the runtime | 128,000 bytes cumulative prompt and reply budget (default); earlier tool results are included again in later prompts | owner-relayed | **The binding constraint** |
| Runtime responses to Foundry, listener 8081 | the Foundry adapter | 524,288 decoded bytes (512 KiB) | spec 023 FR-053 | None: the other direction |

Observed sizes (product response bodies) and the enforced `declarations` ceiling against the runtime's two limits:

| Size | Bytes | Of 2,000,000 | Of 128,000 |
|---|---|---|---|
| Relationships, 50 edges, long identities, 64 sites per edge (edges array, S2) | about 45,200 | 2.3% | 35% |
| Trace, 30 nodes, long names, 64 sites per edge (synthetic, S3) | about 59,200 | 3.0% | 46% |
| `declarations` at its enforced ceiling (256 KiB) | 262,144 | 13% | **205%** |

What this shows:

- Against the **transport** limit there is a wide margin: about 34 times for the largest observed trace, about 7.6 times for `declarations` at its enforced ceiling.
- On the runtime's behaviour as relayed (whole results placed in prompts, and again in later ones), the transport limit is **not what binds**; the cumulative budget does. One maximum-size trace or relationships observation would use a third to a half of it, and the byte ceiling `declarations` enforces would be about twice the whole budget, if the whole response were included. Because earlier results are included again in later prompts, a large result may cost its size several times, depending on how the runtime counts that repetition (not known here). This is a property of how the runtime uses a result, not of the result: see the design consideration below.
- So a bound that merely fits the transport limit is the wrong target. The product-side bound the owner has made a prerequisite (#594) has to be chosen with the budget in view. This note selects none.
- The gate cannot help with either limit, and under D3 it adds nothing.

**Design consideration (owner, 2026-12-24; for future PeriAgent work, not a Foundry requirement).** Transport response size, retained evidence ledger size, model-visible evidence size and cumulative prompt consumption are four separate resource boundaries. The whole serialized product response need not be included repeatedly in model prompts. The sizes in this note are transport sizes.

**Measurement correction.** The "47 KiB measured on HTTPX" figure used in the first revision is the T052 `wire_bytes` of the depth-6 trace call. It is the size of the complete MCP JSON-RPC message, in which the result appears twice (structured content and its text copy; `mcp_server/src/foundry_mcp/budget.py`, `wire_size`). It is **not** a product API body and must not be cited as one. For the same call the adapter's structured result was 22,347 B (`structured_bytes`); the product HTTP body for that call was not measured separately. The S2 and S3 sizes above are route responses measured through the real route and stand.

## Other consumer-side facts (owner-relayed) and their consequences

- **Timeout.** The runtime's total timeout for a Foundry evidence read is 15 s; the product graph routes' own deadline is 18 s (effective cold-graph wait 11 s; retry hint 5 s). A request may run 3 s longer than the runtime will wait, so a cold-graph read can end for the runtime as a timeout instead of a product `unavailable` answer with its retry hint, while the orchestrator's load carries on. For `declarations` the ingestion-side budget is 5 s; the orchestrator's total for that route was not established here. The gate's 330 s idle timeout is irrelevant. Nothing is changed here (D5): this is cross-project prerequisite CP-2.
- **Error envelope.** The product error envelope is incompatible with the runtime's current error handling (detail not known here). Gate refusals are a different shape again (plain 404, or nginx's own 414). Nothing is changed here: this is CP-3.
- **Capability discovery.** The runtime hard-codes its evidence capabilities and does not discover them. So there is no runtime-reported structural capability for preflight to compare against (this answers FR-026), and preflight can verify the gate's side only. If the runtime ever hard-codes a structural tool the gate has not enabled, each call is a refusal the model sees and pays for out of its budget. The gate's enabled set and the runtime's tool set must be aligned by the owner: CP-4.
- **Purpose.** Structural evidence will initially serve as navigation leads, with findings verified through source-line citations. Nothing in the gate has to attest that a structural result is true; the product contract already says stored ranges are not verified.

## Request-side limits and a correction to the spec

The request-side caps are enforced: identity 4,500 chars, path 4,096, cursor 4,096, at most 10 relation types. The gate itself limits the request line to its header buffer (`large_client_header_buffers 4 16k`, `default.conf.template:93,118`) and has **no** `error_page` for it. So a request line over the buffer is refused by nginx itself with its own **414**, not by the gate's plain 404.

This matters for structural reads: canonical identities contain `/` and `#`, and a long or non-ASCII identity percent-encodes to up to 3 to 9 times its length (4,500 characters of 3-byte text would be about 40 KiB, over 16 KiB). An ordinary identity is far under the limit. The spec's FR-060 said every refusal is the same plain 404; that is true of the gate's **routing** decisions and not of this nginx-level refusal. FR-060 is corrected in spec.md to say so. Behaviour is unchanged (spec 023 FR-047 keeps request-size handling as without the gate).

## Decision (owner, 2026-12-24)

D3 is decided:

1. **No new response ceiling and no custom response-processing logic at the investigation gate.** This rejects O3.
2. **Enforceable serialized response bounds at the product API are required before the corresponding structural operations are enabled through the gate.** This is O2 as a prerequisite, with O4 as the staging: only `declarations`, which has one, is eligible now.
3. **The missing product-side bounds are recorded as a prerequisite follow-up issue for owner scheduling:** #594.
4. **No new limit is introduced or selected at this stage.**
5. Default-off activation is retained.
6. Timeout compatibility and error-envelope compatibility are recorded as cross-project activation prerequisites (CP-2, CP-3).
7. Confirmed by the owner the same day: the stricter staged reading of D1 (blocked operations are technically ineligible; `declarations` may be eligible; no structural capability is authorized for activation until the applicable prerequisites are closed), and the revised D3 and CP-1 to CP-5 as accepted.
8. The PeriAgent-side assessment is sufficient for architectural planning and is not verification evidence; closing spec 023 FR-053 or any prerequisite requires executed tests and controlled integration verification.

## Options considered for D3 (record of what was weighed)

| # | Option | Effect | Cost or risk |
|---|---|---|---|
| O1 | **No gate ceiling; accept that the three graph routes have no enforced byte bound; make the consumer-side limit evidence a condition of enabling** | Spec as written. Cardinality and computation remain enforced; the byte question is answered by the consumer's own limit. | A response above the consumer limit is rejected by the consumer, not prevented. Residual risk is named, not hidden. |
| O2 | Later, a product-side serialized-byte check on `symbols`, `relationships` and `trace`, the way `declarations` has one | Converts "observed" into "enforced". The gate stays unchanged. | A **new limit** on spec 028's routes: a separate issue and a contract change. Not authorised now. |
| O3 | A gate-level response ceiling | Would bound all routes in one place. | No stock nginx directive that I know of caps a proxied response body (not verified); it would need scripting in the security boundary and would cut a streamed response after its status was sent, a new failure mode. Not recommended. |
| O4 | Admit only `declarations` first (enforced byte bound) and the other three after O2 or evidence | Smallest enforced-only change. | Gives up most of the value now, and revisits the accepted D1 route set. |

**The recommendation made before the decision (O1) is withdrawn.** It rested on a consumer limit that was the wrong one and would have enabled the three graph routes with their byte bound only observed. The owner's decision above is stricter and is the one in force.

## What this changes in the spec

- D3 is decided; D1's accepted route set is **staged**: eligible now `declarations`; blocked until its prerequisite closes, per operation, `symbols`, `relationships` and `trace` (#594).
- FR-001 is split into the eligible set and the blocked operations, which no configuration can enable; FR-020 names the operations to enable; FR-051 becomes an admission precondition; FR-052 forbids response-processing logic at the gate; FR-025 and FR-026 reflect hard-coded runtime capabilities.
- A new section, "Cross-project activation prerequisites" (CP-1 to CP-5), records what must be true across the two projects before anything is enabled.
- SC-005 and AC-15 are restated; AC-24 is extended; AC-25 to AC-27 are added; the AC-40 arithmetic is restated for the staged set.
- The wrong-direction use of the 524,288-byte limit is removed; FR-053 of spec 023 is cited only for what it says.

## Not verified

- That every extractor's emitted strings are substrings of the artifact they came from (the inference in (a)).
- The size of the product envelope on `declarations` and whether the orchestrator adds to the ingestion body.
- Anything about the runtime. Its limits, timeout, prompt budget, error handling and capability handling are owner-relayed from an assessment that was not read here. The owner has ruled that the assessment is not verification evidence for spec 023 FR-053 ("a statement is not enough") or for any activation prerequisite.
- How the runtime counts earlier tool results that are included again in later prompts against its 128,000-byte budget.
- Whether 2,000,000 bytes is measured on decoded bytes.
- What error shape the runtime's handling expects.
- The product HTTP body of the T052 HTTPX trace call (only the MCP message and the adapter's structured result were recorded).
- That no stock nginx directive can cap a proxied response body (stated from memory, not tested).
- Behaviour on a live deployment. Everything here is from source and from the existing measurement reports.
