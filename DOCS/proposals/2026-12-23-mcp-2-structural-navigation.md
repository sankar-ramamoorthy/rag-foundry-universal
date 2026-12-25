---
title: "MCP-2 structural navigation for coding agents"
date: 2026-12-23
type: proposal
status: proposed
tags: [mcp, phase-6, structural-navigation, graph, product-api]
related:
  - "[MCP tracking issue #570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570)"
  - "[Traversal characterization #572](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/572)"
  - "[ADR-059, supported external interface](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md)"
  - "[ADR-061, MCP boundary](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md)"
  - "[MCP-1 tool contracts](/specs/027-mcp-pilot-tools/contracts/tools.md)"
---

# MCP-2 structural navigation

## Decision requested

Add three read-only operations to the supported Product API and expose each as one MCP tool. Keep all five MCP-1 tools. A coding agent should be able to find a graph identity, inspect the actual indexed edges around it, and follow a bounded static trace. When the graph stops, the agent should know which source lines to inspect and what remains unknown.

This is a design for Phase 6 A under [#570](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/570), pending owner approval and feature issue assignment. [#572](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/572) remains characterization only. Claude Code owns specification, implementation choices and delivery. Codex reviews the resulting contracts and implementation independently. No implementation, release or evaluation is authorized by this proposal.

**Scope change from earlier planning.** Defer a dedicated impact tool. Reverse edges and reverse traces address the two observed caller questions. A future impact analysis must separately define affected-set semantics. Also defer receiver inference, execution order, field extraction, comprehensive references, arbitrary text search, retrieval, batch source reads, remote hosting and investigation-gate changes. No changes to the frozen evaluation.

## Evidence and design constraints

Reviewed [Foundry dec99ea](https://github.com/sankar-ramamoorthy/rag-foundry-universal/tree/dec99ea) and the supplied structural assessment and HTTPX stored-graph characterization. The live observations below are reported by the supplied characterization. They were not rerun for this design. MCP-1 client validation and exploratory use are owner-reported. They do not establish comparative benefit.

| Observation in the implementation | Design consequence |
|---|---|
| [Symbol resolver](/rag_orchestrator/src/retrieval/trace_impact.py#L118) checks exact IDs, then scans symbol suffixes and collects matches. [Identity construction](/ingestion_service/src/core/codebase/identity.py#L12) uses path and symbol path. | Reuse matching semantics. Add a bounded candidate interface. Never silently choose the first name match. |
| [Python extraction](/ingestion_service/src/core/extractors/treesitter/python.py#L17) has qualification conventions for nested methods. [Spec 018](/specs/018-declaration-occurrence-foundation/spec.md) preserves overloads separately. | Graph identity, lexical name and declaration occurrence are different keys. A unique graph result need not be a unique source declaration. |
| [Graph export](/ingestion_service/src/core/db_utils.py#L626) selects title, document type and provenance but omits persisted spans. [Cache construction](/rag_orchestrator/src/retrieval/codebase_queries.py#L392) drops title and document type. Python document type alone cannot identify a method. | Verify the end-to-end field path. Neither symbol kind nor verified location can be assumed on a cached node. |
| [Graph edges](/rag_orchestrator/src/retrieval/codebase_queries.py#L44) have incoming and outgoing sets with metadata keyed by directed triple. [Assembler](/ingestion_service/src/core/codebase/graph_assembler.py#L700) groups calls by endpoints, appends sites and takes maximum confidence. | One edge can carry several sites. Confidence belongs to the aggregate edge. It is neither a per-site probability nor evidence of runtime frequency. |
| [Trace](/rag_orchestrator/src/retrieval/trace_impact.py#L220) records first discovery per visited node. Relation iteration follows map order. [Graph coverage](/rag_orchestrator/src/core/envelope.py#L136) describes caps. | Trace can omit a second parent, self-loop or second type. Specify deterministic tie-breaking and distinguish traversal limits from unresolved targets. |
| [Cache freshness](/rag_orchestrator/src/retrieval/codebase_utils.py#L236) selects the current graph. [Loader](/rag_orchestrator/src/retrieval/codebase_queries.py#L305) fetches a full response. | Caller pinning and whole-request checks belong to the product operation. Small pages alone cannot bound a cold load. |

## Architecture and non-negotiable behavior

Agent → MCP stdio → typed orchestrator Product API → existing graph and ingestion HTTP interfaces. The orchestrator owns resolution, ordering, projection, traversal and consistency. Ingestion owns any missing persisted evidence projection. The adapter validates, translates, applies approval and size rules and returns structured evidence. No graph walks, file crawling or joining evidence inside MCP.

- Use the [supported interface](/DOCS/adr/ADR-059-product-api-is-the-supported-interface-for-external-agents.md) and [MCP boundary](/DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md). Bump the product contract version for each published schema change, regenerate OpenAPI and dependent artifacts, and deliberately update the MCP contract hash and route allowlist. Retain tests for the original five. Legacy routes and their consumers remain unchanged.
- Every product request requires repo_id and generation_id. Check ready status and requested ID before expensive work, verify the loaded graph identity and every enrichment against that same pair, then recheck current generation before returning any result, including empty pages. A rebuild, deletion or failure cannot produce a mixed success. No automatic refresh, retry against latest or fallback to legacy endpoints.
- Preserve product error vocabulary. Unknown anchor → not_found. Bad parameter or cursor → invalid_request. Generation change → stale. Unavailable graph → unavailable. Work limit → resource_limit. Preserve MCP-1 denial, approval_superseded, invalid_upstream and budget_exceeded behavior. No unapproved identifiers in error messages, fields or logs.
- Enforce [MCP-1 approval](/specs/027-mcp-pilot-tools/spec.md) before any request. Treat names, paths, receiver labels and metadata as disclosure. Require approval covering structural metadata before enabling these tools on real data. No raw metadata dictionaries, arbitrary provenance, snippets, source reconstruction or hidden-file access through graph results. Return only explicitly permitted structural fields. When eligibility is unknown or restricted, withhold sensitive details, flag limited visibility and prevent traversal through disallowed nodes. Demonstrate this with a fixture before real use.
- No model or embedding calls. No change to storage, ingestion identity or extraction assumed. If a required fact cannot be obtained safely, surface the limitation and discuss the smallest additional projection before proposing a new index or migration.

## Proposed product and tool contracts

Names and defaults below are design starting points. Preserve the semantics if a different representation improves usability. All routes are GET beneath `/v1/product/repos/{repo_id}`. Every MCP call takes the explicit MCP-1 pin IDs. The product response contains the same IDs, nullable commit, evidence envelope and typed operation data. MCP retains its own protected pin. Use opaque canonical identifiers as data, encoded as query parameters, including the literal # character.

| Tool | Route | Inputs beyond the pin | Question answered |
|---|---|---|---|
| `find_symbols` | `/symbols` | query, optional exact path, limit, cursor | Which indexed graph entities match this exact name? |
| `get_relationships` | `/relationships` | canonical_id, direction, relation_types, limit, cursor | Which direct typed connections are recorded here? |
| `trace_symbol` | `/trace` | canonical_id, direction, relation_types, max_depth, max_nodes | What can be reached, and by which first-discovery paths? |

Use `outgoing` and `incoming` consistently on both new graph operations. Map to forward and reverse traversal internally. Default to outgoing CALL. Allowed types are CALL, DEFINES, IMPORTS, INHERITS and OVERRIDES. Reject empty or unsupported selections. No implicit expansion to every type. Page default 10, maximum 50. Test these against real serialized sizes before settling them.

### 1. Find symbols

- Exact, case-sensitive bare or graph-qualified name. Return all matching candidates across pages. An exact path narrows the set. Accept exact canonical identity for direct lookup. Exclude import records, Markdown sections, configuration fragments and external placeholders from ordinary symbol matches. A # alone does not identify code. Use the actual stored file path when distinguishing the suffix. A file returned by find_files must be usable as a graph anchor for module imports where a file node exists.
- Return canonical_id, path, graph-qualified name, kind when established, and location status. Stable order by canonical_id. Report none, unique or ambiguous across the entire filtered set, independently of page size. Detect a second candidate even for limit 1. No false uniqueness after an interrupted scan. Candidates are normal data, never an unstructured conflict message.
- Prefer a verified graph artifact span when the persisted evidence establishes a single declaration. Check [stored spans](/ingestion_service/src/core/codebase/codebase_persistence.py#L188), [Spec 014](/specs/014-persisted-source-spans/spec.md) and [occurrence navigation](/ingestion_service/src/core/declaration_navigation.py#L39) before choosing the projection. Where needed, use a bounded same-generation lookup of candidate files. Avoid a request per repository file. Never infer a full range from a name, call site, first occurrence or bare line number.
- Distinguish a verified range, multiple possible occurrences and unavailable location. Return one-based inclusive lines only with a verified basis. Preserve available ordinal, lexical owner, scope and declaration coverage when derived from occurrences. Partial inventory stays partial. In ambiguous cases return the graph family, identify the ambiguity and point to list_declarations for that path. Reject a claim of overload-specific edges. Defer kind filtering if historical nodes cannot reliably support it.

### 2. Direct relationships

Enumerate adjacency directly. For each indexed triple return original from_id, relation_type and to_id, permitted endpoint paths, resolution state and whitelisted type-specific evidence. Order by relation_type, from_id, to_id. Incoming changes selection only. Preserve self-loops and multiple types connecting the same nodes. Preserve recorded call-site multiplicity, including two calls on one line. Inspect duplicate triples at export before claiming a stronger guarantee than one record per cached triple.

CALL carries caller-relative line numbers, recorded static count and recorded confidence when present. The caller owns the site even when walking backwards. Missing metadata is unknown, never synthesized as zero. OVERRIDES points from implementation to base method. INHERITS points from child to base. IMPORTS and DEFINES retain stored direction and endpoints. Never treat DEFINES as proof of a lexical owner without verification.

**Example** — incoming CALL on `httpx/_client.py#Client._send_single_request` should return this edge, with other common fields omitted for brevity.

```json
{
  "from_id": "httpx/_client.py#Client._send_handling_redirects",
  "relation_type": "CALL",
  "to_id": "httpx/_client.py#Client._send_single_request",
  "caller_path": "httpx/_client.py",
  "call_sites": [979],
  "resolution": "indexed_target"
}
```

### 3. Bounded structural trace

Reuse traced_path where it meets the contract. Proposed defaults are depth 2 and 12 newly reached nodes. Initially cap at depth 6 and 30 newly reached nodes, subject to lower server ceilings. Root is depth 0 and excluded from the node allowance. Reject out-of-range requests. Return start, effective direction/types/limits, ordered hops with parent, depth, original directed edge, available site evidence, gap reasons and separate depth_limited and truncated indicators.

Specify a stable first-parent rule for equal-depth alternatives, including across relation types. A product-specific change must not silently reorder legacy results. No trace pagination or hidden second traversal. When limits bind, suggest a narrower filter or a new trace from an explicit frontier node. A node cap can be consumed by placeholder or sibling nodes. No guarantee that a particular destination survives a bounded walk. To enumerate every direct edge use get_relationships.

### What a complete result means

| Axis | Required distinction |
|---|---|
| Page delivery | Is there another page of matching indexed records? |
| Traversal | Did the requested walk stop at a depth or node budget? Keep both indicators. |
| Source and extraction | What scope was actually inventoried? Partial, unavailable and unknown differ from verified empty. |
| Relationship resolution | Indexed target, unresolved placeholder, or positively evidenced external dependency. Unknown stays unknown. |
| Runtime | No runtime observation. No claim about execution order, conditional dispatch, exhaustive callers or guaranteed change impact. |

Retain the existing envelope meaning. Qualify it with machine-readable gaps and limitations. A traversal can exhaust the indexed graph while leaving concrete receivers unknown. A placeholder prefix or confidence 0.0 alone cannot establish an external dependency. Separate the stored target from the interpretation. If import evidence establishes an external module, cite that basis separately. Never infer the exact callable from the module name. Preserve a stored symbolic label when permitted. Do not recreate the original expression from a placeholder. Use read_source at the caller for the actual statement.

## Bounded work and evidence delivery

- Use the existing graph cache first. Characterize cold and warm paths before locking implementation choices. Enforce an explicit admission or work bound before materializing an oversized graph. A timeout after loading all rows is insufficient. Prefer existing trustworthy size metadata or an ingestion-owned bounded check. Account for edge count, metadata bytes and simultaneous misses, not just file count. Do not promise large-repository support from the HTTPX sample.
- Bound candidate scanning, high-degree expansion, sorting, path enrichment and request deadline. Bound work even when nothing matches. Report a limit instead of a misleading negative. Keep blocking graph I/O off the async request loop. Reconcile the existing 60-second graph export and 70-second graph read settings with the adapter's shorter request budget.
- Cursors bind operation, pin, normalized query/anchor, direction, filters and stable ordering. A smaller page size may resume the same position. Test cross-scope reuse, no duplicates or omissions, and that every issued token can be consumed.
- Preserve 24 KiB evidence and 64 KiB total MCP response limits including real request ID, escaping and compatibility text. Define evidence as the structural result payload including gaps and metadata. A declared traversal cap is different from silently clipping a result. An oversized single edge or trace must return an actionable limit with no partial success. Avoid suggesting a smaller page when the page already holds one edge.

## Development fixtures and acceptance

**Reported HTTPX evidence.** Repository `encode/httpx`, source `e347fb5e93b91f7cf63a575f595f33db8d90fe20`, generation `f4b5b99f-5e9b-47ba-a35f-efddaba65e73`. The supplied report counted 2,915 nodes, 3,376 CALL, 1,578 DEFINES, 344 IMPORTS, 81 INHERITS, 55 OVERRIDES and 3 DOCUMENTS edges. It found 23 of 23 selected symbols with declaration ranges, all under partial declaration coverage, and cross-checked 20 call-site locations. These are development examples, not global accuracy estimates or authorization to reuse a generation. Re-ingestion requires renewed approval and recorded differences. DOCUMENTS is outside the proposed relation selection.

| Check | Expected observation on that snapshot |
|---|---|
| Timeout lookup | Find the class, follow its identity to exact source. Report fields from text only. Compare navigation effort with MCP-1. |
| Ambiguity | Bare get offers candidates. Client.get identifies `httpx/_client.py#Client.get` at 1036–1063. Verify the exact range via read_source. |
| Call evidence | Client.get → Client.request at 1053 with recorded confidence 1.0 and count 1. Client.request → BaseClient.build_request at 812, declaration 340–389. |
| Central chain | Client.get → Client.request → Client.send → Client._send_handling_auth → Client._send_handling_redirects → Client._send_single_request. Verify the five edges individually. Try depth 5 with adequate node budget. If competing branches exhaust the cap, show the flag and reproduce via explicit shorter traces. Never inject a missing hop. |
| Reverse relationship | Incoming CALL to Client._send_single_request preserves the caller and line 979. |
| Public API break | `httpx/_api.py#get` calls request at 195. Its request function calls Client at 102 and has unresolved client.request at 109. There is no demonstrated edge to Client.get. |
| Dynamic dispatch break | Client._send_single_request calls _transport_for_url at 1005. Its transport.handle_request at 1014 remains unresolved. Inspect read_source, then start an independent override lookup. |
| Candidate implementations | Incoming OVERRIDES on BaseTransport.handle_request includes HTTPTransport, MockTransport and WSGITransport methods. HTTPTransport inherits BaseTransport. Neither proves which receiver ran. |
| External boundary | HTTPTransport.handle_request in `httpx/_transports/default.py` spans 230–259. Inspect httpcore.Request at 237, pool handoff at 250 and Response at 254. Distinguish a module import from an inferred receiver. |

### Handoff to Claude Code

1. **Characterize before changing behavior.** Use #572 for the diamond, cycle, same-pair multiple types, self-loop, repeated site, incoming orientation, caps and missing metadata. Compare exported triples, cache triples and trace hops. Capture a cold/warm resource baseline and establish how declaration kinds and spans survive into this generation. Reuse the supplied live evidence where sufficient. Do not repeat a live investigation just to populate a planning document.
2. **Specify the smallest product increment.** Reference #570, obtain the implementation issue under Phase 6 A, and resolve the identity/location, disclosure and resource decisions with examples. Use a spec and typed fixtures first. Propose another ADR only if a durable boundary or existing decision needs changing. Preserve the [constitution](/.specify/memory/constitution.md) and [roadmap](/DOCS/audit/07-Roadmap.md).
3. **Deliver in dependency order.** Exact candidates first, then direct typed edges, then bounded trace. For each capability verify the Product API contract before wiring its thin MCP tool. Keep the old five callable and product clients compatible. Claude chooses internal layout, implementation techniques and PR grouping.
4. **Demonstrate behavior.** Automated fixtures first, then an isolated synthetic stack. Independently authorized HTTPX work may check the rows above. Record the code commit, corpus generation, client versions, actual calls, payload bytes, latency, missing evidence and failures. Compare navigation effort descriptively. No changes to 7A, T042 or the separate Investigate baseline. Follow [ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md).

### Independent Codex review contract

| Review question | Evidence I will seek |
|---|---|
| Can an ambiguous lookup be mistaken for one definition? | Duplicate names on separate pages, nested methods, same-family overloads, non-code fragments, absent and partial inventories. |
| Does adjacency preserve what trace omits? | Independently enumerated expected directed triples and sites, reordered input, self-loop, diamond and two types between the same nodes. Compare reverse traversal with original edge orientation. |
| Do answers remain honest when data runs out? | Unresolved local receiver alongside known import, legitimate zero confidence, unknown metadata, high branching, all limit combinations, no false external claim. |
| Is the pin meaningful across every layer? | Cold and warm cache, stale at entry, turnover during load and occurrence enrichment, deletion, cache replacement, cursor after re-ingestion, second repository with identical paths. No mixed-generation output. |
| Can results reveal restricted data or exceed the budget? | Planted values in metadata and upstream errors, hidden endpoints, invalid model fields, actual stdio bytes for long string IDs and Unicode. No unauthorized disclosure, writes, model or embedding traffic. |
| Does it help a developer? | Reproduce Timeout and the two separate GET entry points. Count steps, exact supporting ranges and unsupported conclusions. Distinguish reduced discovery effort from the AG1 value evaluation. |

Review the submitted commit and recorded tests rather than relying on an implementation summary. A finding requires a concrete violated contract, evidence and a reproducible check where feasible. Do not require a particular internal design when multiple implementations meet the same contract.
