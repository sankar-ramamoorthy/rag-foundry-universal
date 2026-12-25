# Feature Specification: MCP-2 Structural Navigation

**Spec**: 028 (027 is MCP-1; 026 is held by the unmerged secret-screening spec, PR #562)

**Status**: DRAFT, revised 2026-12-23 after the independent review of `16d774a` (architecture and decisions D2, D5, D6, D7 approved in principle; six findings addressed, see `research.md` section 5). Implementation is authorised only for slice S0 on synthetic fixtures; no product route is published before the S0 evidence is reviewed.

**Created**: 2026-12-23

**Implementation issue**: #578. **Tracking issue**: #570. **Characterization (tests and a note only, no behaviour change)**: #572.

**Roadmap Context**: Phase 6 A (coding-agent integration), item AG1, increment MCP-2.

**Input**: Add three read-only operations to the supported product API and expose each as one MCP tool, keeping the five MCP-1 tools and every protection they carry: find the graph identity behind a name, list the direct typed edges recorded around an identity, and follow a bounded static trace. When the graph stops, the agent must know which source lines to inspect and what remains unknown.

## Governing References

Constitution: `.specify/memory/constitution.md` (Principles I, II, VI, VII, VIII). ADRs: ADR-059 (product API is the supported interface), ADR-061 (MCP adapter and evidence boundary), ADR-031 (canonical identity), ADR-032 (symbol resolution and call graph), ADR-053 (provenance), ADR-054 (evaluation isolation), the source navigation contract (limits and error vocabulary). Specs: 011 (evidence envelope), 014 (persisted spans), 018 (declaration occurrences), 020 (file declaration navigation), 027 (MCP-1). Contract artifact: `frontend/openapi/product.openapi.json`. Design input: `DOCS/proposals/2026-12-23-mcp-2-structural-navigation.md` (a proposal, not a decision). Evidence and the decisions that depart from the proposal: `research.md`.

**Known conflicts and departures** (each is decided, with alternatives, in `research.md`):

1. **Proposal wording "reuse `traced_path`".** The legacy walk cannot meet this contract (relation order follows map insertion order, placeholders consume the node allowance and sort before code, parallel edges and self-loops are dropped by design). The product trace is a separate function with a differential test against the legacy one on the subset where they must agree. The legacy walk is untouched. (D4)
2. **Proposal wording "positively evidenced external dependency".** The graph cannot establish one. `EXTERNAL_SYMBOL` is a single shared node per spelled name and also stands for ambiguous in-repo names and unresolved receivers. The contract uses a resolution vocabulary that claims only what the index records. (D3)
3. **Roadmap AG1 and Principle VII.** As in spec 027, this increment delivers evidence navigation; the AG1 value gate is the later MCP-4 evaluation, which this spec neither runs nor changes.

## Problem

MCP-1 lets an agent list files, list a file's declarations and read exact source, but it cannot ask the questions a coding agent asks most: *where is this defined, what does it call, who calls it, what does a change here reach?* Foundry already holds a typed graph of those facts for a pinned generation. Today it is reachable only through legacy, untyped, optional-generation routes that fold edges into a breadth-first tree, carry no reliable symbol kind or location, and label every unresolved callee "external".

An agent that uses those answers naively will draw false conclusions: a placeholder read as a dependency, a missing edge read as a missing call, a tree read as complete adjacency, an ambiguous name read as one definition. This increment exposes the graph through typed, pinned, bounded operations whose results say exactly what they establish and what they do not.

## Scenarios & Testing

### User Story 1 - Find the graph identity behind a name (Priority: P1)

An agent knows a name (`Timeout`, `Client.get`, `get`) and needs the indexed entity, or all candidates, with a location it can read.

**Independent test**: a synthetic repository with duplicate bare names across files, nested methods, same-name overloads, a Markdown heading and an import with the same spelling, and a configuration key with the same spelling. Query each spelling.

**Acceptance scenarios**:

1. **Given** a name that matches several symbols, **When** the agent asks with limit 1, **Then** the answer reports `ambiguous` with the exact candidate count over the whole filtered set, returns the first candidate in stable order and a continuation, and never reports `unique`.
2. **Given** a qualified name or an exact canonical identity, **When** it matches one indexed symbol, **Then** the answer reports `unique` and carries the symbol's path, graph-qualified name, and location state.
3. **Given** a symbol whose graph family has several declaration occurrences, **When** it is found, **Then** its location is `multiple_occurrences`, no single range is given, and the answer points to the file's declaration listing.
4. **Given** an import record, a Markdown section, a configuration fragment or an external placeholder with the same spelling, **When** the agent asks, **Then** none is returned as a symbol.
5. **Given** a name with no match, **When** the agent asks, **Then** the answer is `none` over a completed scan, never a partial scan presented as empty.
6. **Given** an exact path filter, **When** the agent asks, **Then** only that file's symbols are considered.

### User Story 2 - Inspect the actual edges around an identity (Priority: P1)

An agent has a graph identity (from a symbol lookup or from a file listing) and needs every recorded direct edge of chosen types, in either direction, with the evidence the index holds.

**Independent test**: synthetic graphs for diamond, two relation types between the same pair, self-reference, cycle, several call sites between one pair (including two on one line), reverse orientation, an unresolved receiver beside a resolved callee, an import of an unindexed module, and an overriding method.

**Acceptance scenarios**:

1. **Given** a diamond A→B, A→C, B→D, C→D, **When** the agent asks for D's incoming CALL edges, **Then** both B→D and C→D are returned in the original orientation.
2. **Given** two relation types between the same two nodes, **When** both are selected, **Then** both records are returned.
3. **Given** a self-referencing call, **When** outgoing CALL is selected, **Then** the self-loop is returned.
4. **Given** a caller with several recorded call sites to one callee, **When** the edge is returned, **Then** the sites appear as recorded, including repeated lines, with the recorded count and confidence when present, and an absent value is absent, never zero.
5. **Given** an incoming query, **When** an edge is returned, **Then** `from_id` is still the original source and the call sites still belong to the caller.
6. **Given** a callee the index could not resolve, **When** the edge is returned, **Then** the target resolution is `unresolved_name`, the stored label is separate from any interpretation, and no external dependency is claimed.
7. **Given** a high-degree node, **When** the agent pages, **Then** pages are stable, contain no duplicates or omissions, may be resumed at a smaller page size, and the total count is exact for the whole filtered set.

### User Story 3 - Follow a bounded trace without being misled (Priority: P2)

An agent wants to see what is reachable from an identity within a small budget, with the path to each node and the points where the graph stops.

**Independent test**: the same fixtures plus a wide fan-out, a long chain, and a mix of code targets and placeholders.

**Acceptance scenarios**:

1. **Given** a chain longer than `max_depth`, **When** traced, **Then** the answer sets `depth_limited` and not `truncated`.
2. **Given** more reachable nodes than `max_nodes`, **When** traced, **Then** the answer sets `truncated`, the walk stopped at a declared point, and the answer suggests a narrower filter or a new trace from a named frontier node.
3. **Given** a node with unresolved callees beside indexed ones, **When** traced, **Then** the unresolved targets are reported as gaps, do not consume the node allowance, and do not hide indexed callees.
4. **Given** equal-depth alternatives (a diamond, or two relation types to one node), **When** traced twice or after a rebuild of the same data in a different row order, **Then** the same first parent is chosen by the documented rule.
5. **Given** a result where a requested destination was not reached, **When** limits bound the walk, **Then** the answer makes no claim about that destination's reachability, and direct edges remain available through `get_relationships`.

### User Story 4 - The existing protections hold for the new tools (Priority: P1)

The same repository and generation approval, stale stop, disclosure boundary and size rules that govern MCP-1 govern these tools.

**Acceptance scenarios**:

1. **Given** an approval that does not cover structural metadata, **When** a new tool is called, **Then** it is refused before any request to Foundry, and the five MCP-1 tools are unaffected.
2. **Given** a generation that changes during a call (at entry, during the graph load, during location enrichment, or before the answer), **When** the call completes, **Then** it ends `stale` with no result from either generation, even for an empty page.
3. **Given** a continuation issued for one tool, repository, generation, anchor, filter or ordering, **When** it is presented for another, **Then** it is refused, and every continuation issued can be consumed.
4. **Given** an upstream answer with planted extra fields, a different identity, a missing required field or a hidden endpoint, **When** it reaches the adapter, **Then** it is rejected or the extra content is dropped, never relayed.
5. **Given** an answer that would exceed the evidence or total budget (counting the real request id, escaping and the text form), **When** returned, **Then** it is refused with the measured size and a limit that would fit, never clipped.

## Edge Cases

- An anchor that is an external placeholder, an import record, a Markdown section, a configuration fragment, a withheld node or simply absent returns one identical `not_found`; the response never says which.
- A file node (canonical identity equal to its path) is a valid anchor, so a file from `find_files` can be asked for its imports and for who imports it.
- A symbol path containing `#`: the split between path and symbol uses the stored file path, never the first `#`.
- A repository whose graph is large: the request is admitted or refused with `resource_limit` before the graph is materialised, never after a timeout.
- A graph that is still loading: the answer is `unavailable` with a retry hint, not a hang; simultaneous callers share one load.
- A generation that was deleted or failed between pin check and answer: `stale` or `unavailable`, never a result.
- A second repository with identical paths: nothing from it appears and a continuation from it is refused.
- A node outside the visible class: its edges are removed whole, flagged only by `limited_visibility`, never traversed, and its evidence never returned through an incoming query.
- Duplicate stored triples: reported, not silently merged. They cannot arise through persistence (the table is unique on (from, to, type) and the first record wins), so this is defence in depth, pinned by a characterization test.
- An empty relation selection, an unsupported type (including `DOCUMENTS`), or a direction other than `outgoing`/`incoming`: `invalid_request`.

## Non-Goals

Impact analysis or any "affected set" claim (deferred; a future spec must define affected-set semantics). Receiver inference, execution order, runtime or conditional-dispatch claims, field and attribute extraction, comprehensive references, arbitrary text search, retrieval or embeddings, batch source reads, `DOCUMENTS` edges, symbol-kind filtering, overload-specific edges, remote or shared hosting, ingestion or extraction redesign, new tables or indexes, any change to legacy routes or their consumers, any change to the frozen evaluation protocol or the Investigate baseline, any model or embedding call, and any evaluation run. #572 stays characterization only.

## Requirements

### Functional Requirements

**Surface**

- **FR-001**: The product API MUST gain three GET operations beneath `/v1/product/repos/{repo_id}`: `symbols`, `relationships`, `trace`. The MCP adapter MUST expose exactly eight tools: the five MCP-1 tools unchanged, plus `find_symbols`, `get_relationships`, `trace_symbol`.
- **FR-002**: Every operation MUST require `repo_id` and `generation_id`. Responses MUST echo both and carry the nullable commit and the evidence envelope. The adapter keeps its own protected pin (MCP-1 FR-023).
- **FR-003**: Each published schema change MUST bump the product contract version (additive, minor), regenerate the OpenAPI artifact and dependent artifacts, and update the adapter's contract hash and route allowlist in the same change. Legacy routes MUST NOT change.
- **FR-004**: Anchors and names are opaque data. The new routes MUST accept an exact canonical identity only (no bare-name resolution in `relationships` or `trace`); name resolution happens in `symbols`.

**Find symbols**

- **FR-010**: `symbols` MUST match an exact, case-sensitive bare or graph-qualified name, optionally narrowed by an exact stored path, or accept an exact canonical identity for direct lookup.
- **FR-011**: Only indexed code symbols are matches. Import records, Markdown sections, configuration fragments, external placeholders and bare file nodes MUST be excluded from name matches. The predicate MUST be evaluated from stored node facts (document type and stored relative path). The symbol path is derived from the stored path and the canonical identity by the identity rule (ADR-031) and MUST be verified by rebuilding the identity from the derived parts; a node whose identity cannot be reconstructed that way is not a code symbol and is treated as outside the visible class. The persisted `symbol_path` column MUST NOT be relied on: the current assembler never populates it (research E8, characterized by test). The split MUST use the stored path, never the first `#`.
- **FR-012**: The answer MUST report `none`, `unique` or `ambiguous` over the entire filtered set, independent of page size, with the exact candidate count, and MUST detect a second candidate even for limit 1. Candidates are ordinary data, ordered by canonical identity.
- **FR-013**: Each candidate MUST carry canonical identity, stored path, graph-qualified name, `kind` (null unless established from the declaration inventory) with its basis, and a location state of `verified_range`, `range_unconfirmed`, `multiple_occurrences` or `unavailable`.
- **FR-014**: A line range MUST be returned only with a verified basis (the range stored for the node at ingestion, issue #412). A range MUST NOT be inferred from a name, a call site, a first occurrence or a bare line number. Same-named definitions collapse into one graph node whose stored range is one of them (the last in Python, the first in Java, characterized), so the stored range alone never establishes a unique definition. `verified_range` MUST be returned only when a **complete** scan of the file's recorded inventory finds exactly one occurrence of the node's qualified name; `multiple_occurrences` (count, no single range) as soon as two are found, complete scan or not, with `occurrence_count_kind` `exact` when the scan was complete and `at_least` when it stopped early (an observed count is never presented as a total, and the envelope says so); and `range_unconfirmed` (the stored range, explicitly not a uniqueness claim) whenever the scan was not performed, was cut off by its bound before the inventory ended, or the inventory is unavailable. An incomplete scan MUST NOT establish uniqueness. A kind established by a complete scan that found one occurrence is returned even when no range exists (a declaration's lines are nullable; the location is then `unavailable` with `declaration_check: one_occurrence`). An inventory page that contradicts itself (`verified_empty` that lists or continues) or an earlier page (coverage that changes) is not evidence: the file is treated as having no readable inventory. Inventory coverage (`partial`, `verified_empty`, `unavailable`) MUST be reported with every checked candidate; under `partial` coverage `verified_range` means unique among the recorded declarations only, and the field description says so.
- **FR-015**: Location enrichment MUST be bounded (files and inventory pages per request), same-generation, and MUST NOT issue a request per repository file. When the bound is reached the candidates keep their stored range as `range_unconfirmed` with `declaration_check: scan_incomplete` or `not_checked` and an envelope limitation; they are not dropped, and none is upgraded.

**Direct relationships**

- **FR-020**: `relationships` MUST return the recorded directed triples around the anchor for the selected types and direction, ordered by (relation type, from identity, to identity), with exact total count for the whole filtered set. `incoming` changes the selection only; `from_id` and `to_id` keep the stored orientation.
- **FR-021**: Self-loops and several relation types between one pair MUST be preserved. Recorded call sites, including repeats on one line, MUST be preserved in order up to the declared per-edge cap (FR-025) and the exact recorded count MUST always be returned. One record is returned per stored triple; a triple stored more than once MUST be reported as such, not silently merged.
- **FR-022**: Per-type evidence MUST come from a fixed allow-list: CALL (`call_sites`, `call_site_count`, `confidence`), IMPORTS (imported names with aliases, count), INHERITS (bases as written, `confidence`), OVERRIDES (`method_name`), DEFINES (none). Every list in the evidence (call sites, imported names, bases) is capped at 64 with its exact count and a truncation flag (FR-025). Missing evidence MUST be absent and never synthesised (no zero for unknown). No raw metadata dictionary, provenance or snippet is returned. Confidence belongs to the aggregate edge; it is neither a per-site probability nor a runtime frequency.
- **FR-023**: Each target MUST carry a resolution state (FR-050). The caller owns call sites even when the walk is incoming.
- **FR-024**: DEFINES MUST be returned as stored and MUST NOT be presented as proof of a lexical owner.
- **FR-025**: A declared per-edge site cap applies (default 64, a server ceiling) wherever call sites are returned: a relationship record, a trace hop's edge and a trace gap all carry the same three fields with the same meaning: `call_sites` (at most the cap, in recorded order), `call_site_count` (the exact recorded count) and `call_sites_truncated` (true when the count exceeds the list). The exact count is the length of the recorded site list; a stored `count` that disagrees is reported as a limitation and not trusted. This is the only place evidence is bounded by declaration instead of refusal; it is named, flagged and counted.

**Trace**

- **FR-030**: `trace` MUST take an anchor, direction, relation types, `max_depth` (default 2, server ceiling 6) and `max_nodes` (default 12, server ceiling 30; the root is depth 0 and excluded). Out-of-range values MUST be rejected, and the effective limits MUST be echoed.
- **FR-031**: The walk MUST be breadth-first with a documented first-parent rule that is independent of storage order: depth, then discovery order, with relation types visited in alphabetical order and neighbours in canonical-identity order. A node is attributed to the first edge that reaches it; this is a first-discovery tree, not the set of all edges.
- **FR-032**: The answer MUST give the start, effective direction, types and limits, the ordered hops (parent, depth, original directed edge, available site evidence), gaps with reasons, and separate `depth_limited`, `truncated` and `gaps_truncated` indicators. Reaching a limit MUST NOT be reported as `coverage: complete`-style assurance.
- **FR-033**: Unresolved targets (FR-050) MUST be reported as gaps carrying the FR-025 site fields, MUST NOT consume the node allowance, and are bounded by their own cap with `gaps_truncated`. Traversal MUST NOT continue through a placeholder or a withheld node, and MUST NOT start from one.
- **FR-034**: There is no trace pagination and no hidden second traversal. Nothing MUST be injected to complete a path; a missing hop stays missing.

**Resolution and completeness**

- **FR-050**: A target's resolution MUST be one of `indexed_target` (a code or file node in this generation), `unresolved_name` (a placeholder for a callee or base the index could not bind: this covers builtins, third-party names, ambiguous in-repo names and unresolved receivers, and the contract does not choose among them), `unresolved_import_root` (an import statement names this root package and it did not resolve to an indexed module). No state asserts an external dependency, and no state is derived from a confidence value or a placeholder prefix alone. The stored label is returned separately as `symbolic_label`; no original expression is reconstructed from it.
- **FR-051**: Completeness MUST be reported on separate axes: page delivery (`next_cursor`), traversal limits (`depth_limited`, `truncated`, `gaps_truncated`), source and extraction scope (declaration inventory coverage), relationship resolution (FR-050), and runtime (never observed; no claim about execution order, dispatch or impact). Envelope `coverage` keeps its existing meaning (traversal against the configured caps, spec 011); machine-readable limitations qualify it.

**Pin, freshness and resource bounds**

- **FR-060**: Generation and readiness MUST be checked before any expensive work. The loaded graph's identity and every enrichment MUST be verified against the same pair, and the current generation MUST be rechecked before any result, including an empty page, is returned. The generation whose size was admitted MUST be exactly the generation materialised and served: the graph MUST be requested for the caller's `generation_id` (as the expected generation), a cached graph MUST be used only when its generation equals it, and the cache loader MUST NOT resolve the current generation independently for these operations. Turnover, deletion or failure at any step MUST end in `stale` or `unavailable` with no result. There is no automatic refresh, no retry against the latest generation and no fallback to a legacy route.
- **FR-061**: An explicit admission bound MUST be enforced from trustworthy size metadata before the graph is materialised; exceeding it MUST return `resource_limit`. The bound MUST account for relationship metadata volume, not only counts (a graph with few edges and very large per-edge metadata is as heavy as one with many edges), and the cached graphs already resident. A timeout after loading is not an admission control.
- **FR-062**: Graph loading MUST NOT block the request loop, simultaneous misses for one repository and generation MUST share one load, cold loads across all repositories MUST be limited together (a global concurrency limit and a bound on the combined admitted size in flight, so many repositories cannot be materialised at once), a waiter queued behind that limit counts against its bounded wait, and a cold load MUST wait at most a bounded time after which the answer is `unavailable` with a retry hint while the load continues.
- **FR-063**: Candidate scanning, high-degree expansion, sorting, enrichment and the request deadline MUST each be bounded, including when nothing matches. A reached bound MUST be reported as a limit and never as an empty or negative result.
- **FR-064**: Blocking graph work MUST complete inside the adapter's request budget or be reported as `unavailable`; the server and adapter deadlines MUST be reconciled and recorded. The route's budget (18 s, against the adapter's 20 s) covers EVERY step: graph wait, search, enrichment, the commit lookup and the final generation recheck. Each later step is cut off by the deadline; a commit lookup that cannot finish leaves `commit_sha` null with the reason; the final recheck is never omitted, and if it cannot finish the answer is `unavailable` with a retry hint rather than an unconfirmed result.
- **FR-084**: The adapter MUST refuse an upstream answer whose parts cannot all be true: a location whose state, inventory coverage, count and count kind do not fit together, a kind without one established occurrence, a `verified_empty` or `unavailable` declaration inventory that lists or continues, and counts and continuations that disagree (on a first page no continuation means everything is present; a continuation means a full page and more to come).

**Continuations**

- **FR-070**: A product continuation MUST be opaque, bound to operation, repository, generation, normalised anchor or query, direction, type selection, path filter and ordering, resume from a stable sort key (not an offset), allow a smaller page size, and be refused for any other scope. The adapter's wrapper (MCP-1 FR-015) MUST bind the same scope and every token it issues MUST be consumable.

**Disclosure and approval**

- **FR-080**: Names, paths, receiver labels and symbolic labels are disclosure. The approval record MUST gain an explicit structural-metadata approval; without it the three tools refuse before any request, and existing records keep working for the five MCP-1 tools. Real data MUST NOT be used with these tools before the approval exists.
- **FR-081**: The product operations MUST return only the fields in the contract. A node outside the visible class (code and file nodes of the pinned generation, plus the defined placeholders as targets only) MUST be withheld and MUST NOT be traversed: an edge with a withheld endpoint is removed whole (identity, path, call sites, confidence and every other evidence field) before counting and paging, so a withheld node's evidence cannot appear through an incoming query. The response carries only a boolean `limited_visibility` flag (no count, no identity), and totals count visible records only (a limit's `measured` figure never counts a withheld edge). An anchor that is absent and an anchor that is outside the visible class MUST produce the identical `not_found` response, byte for byte apart from nothing; no error distinction, message, detail, timing-dependent field or `invalid_request` branch may reveal which. The visibility predicate is a single, replaceable function so a future restriction (for example screened files, #548) takes effect everywhere. A fixture MUST demonstrate all of this before real use.
- **FR-082**: Upstream errors keep the product vocabulary (`not_found`, `invalid_request`, `stale`, `unavailable`, `resource_limit`) and MCP-1's adapter-owned codes (`denied`, `approval_superseded`, `invalid_upstream`, `budget_exceeded`). No unapproved identifier appears in a message, field or log. Failures are built from allow-listed fields (MCP-1 FR-029).
- **FR-083**: No tool MAY call a model or embedding service, write anything, or reach the investigation gate, ingestion internals, legacy routes or local files.

**Size and wire**

- **FR-090**: The MCP-1 budgets apply unchanged: 24 KiB of evidence (the structural payload including gaps and per-record metadata) and 64 KiB for the complete response as written, with the real request id. Results are returned whole or refused with the measured size and, where it helps, a limit that would fit. A single record that alone exceeds a budget returns a limit with no partial success and no advice to shrink a page that already holds one record.

### Key Entities

See `data-model.md`: SymbolCandidate, LocationState, RelationshipRecord, EdgeEvidence, ResolutionState, TraceHop, TraceGap, ProductContinuation, StructuralApproval, VisibilityClass.

## Success Criteria and Acceptance

### Measurable Outcomes

- **SC-001**: For every fixture in the acceptance matrix the returned set equals an independently enumerated expected set (identities, directions, types, sites, resolution), including after the stored rows are reordered.
- **SC-002**: With the stored data fixed, repeating any request, at any page size, yields the same records in the same order with no duplicate or omission.
- **SC-003**: In no fixture does a response contain a field outside the contract, a generation other than the pinned one, or an identifier the approval does not cover. A planted value in metadata, in an upstream error or in a withheld node never reaches an MCP result.
- **SC-004**: Every limit combination (depth, node, gap, page, site cap, admission, deadline, budget) yields a response that names the limit reached; none yields a clipped or silently shortened result.
- **SC-005**: A generation change injected at each of the four points (entry, load, enrichment, final check) ends `stale`, in both the product route tests and the adapter tests.
- **SC-006**: Actual stdio bytes, with a string request id of 64 characters and with Unicode and escaped content, never exceed 64 KiB on an accepted result.
- **SC-007**: On an isolated synthetic stack, all eight tools are discovered and called through the stdio adapter, with calls, payload bytes and latency recorded. On the authorised HTTPX snapshot (separate authorisation) the reported checks in `quickstart.md` reproduce, or each difference is recorded.

### Acceptance Matrix

| ID | Behaviour | Fixture or check | Layer |
|---|---|---|---|
| A1 | Ambiguity across pages and limit 1 | duplicate bare names in 3 files, limit 1, page 2 | product + MCP |
| A2 | Nested methods, same-family overloads | class with nested defs, two same-name defs | product |
| A3 | Non-code spellings excluded | import, Markdown heading, config key, placeholder with the same name | product |
| A4 | Stored-path split | path containing `#` | product |
| A5 | Location states | one range, multiple occurrences, partial inventory, no inventory, bound reached | product |
| A6 | Incomplete scan never proves uniqueness | a same-named definition on an inventory page beyond the scan budget; a file whose scan ends exactly at the budget | product |
| A7 | Symbol identity is derived, not read from the column | nodes with `symbol_path` NULL (all current rows), a path containing `#`, a non-reconstructible identity | product |
| B1 | Diamond incoming keeps both edges | diamond | product |
| B2 | Two types, one pair | CALL + INHERITS same pair | product |
| B3 | Self-loop kept | recursive call | product |
| B4 | Repeated sites | two calls on one line, many sites, site cap | product |
| B5 | Orientation under `incoming` | reverse query | product |
| B6 | Resolution states | unresolved receiver beside resolved callee; unindexed import root | product |
| B7 | No synthesised zeros | edge with no metadata | product |
| B8 | Duplicate stored triple reported | injected duplicate rows | product |
| C1 | Depth versus node limit | chain, fan-out | product |
| C2 | Placeholders do not eat the node allowance | 40 placeholders + 3 code callees | product |
| C3 | First parent independent of storage order | diamond, two types, shuffled rows | product |
| C4 | Differential against legacy walk | single type, no placeholders, no ties | product |
| C5 | Cycle terminates | 3-cycle | product |
| D1 | Stale at entry, load, enrichment, final | injected turnover | product + MCP |
| D1a | Admitted generation equals materialised generation | deterministic turnover between the readiness check and the load: the loader's current-generation lookup moves from G1 to G2; the request for G1 never returns G2's graph or counts | product |
| D2 | Cold, warm, simultaneous misses, admission refusal | instrumented loader | product |
| D2a | Concurrent cold loads across repositories | N repositories at once against the global limit and in-flight size bound; metadata-heavy relationships | product |
| D3 | Cursor scope and size | cross-tool, cross-generation, 3,306-char upstream cursor, smaller page | product + MCP |
| D4 | Second repository, identical paths | two repos | product + MCP |
| E1 | Approval without structural field refused before any request | recording fake | MCP |
| E2 | Planted values and hidden endpoints never relayed | adversarial upstream | MCP |
| E3 | Withheld node's edges removed whole and not traversed; no existence signal | withheld fixture, incoming and outgoing | product + MCP |
| E3a | Absent, placeholder and withheld anchors are indistinguishable | identical responses | product + MCP |
| E4 | Stdio bytes with string ids and Unicode | real subprocess | MCP wire |
| E5 | No model, embedding, write or legacy call | recording fake, allowlist | MCP |
| F0 | Real ingestion, persistence and export characterization (S0 task 1) | real builder, real persistence, real export | integration |
| F1 | Product contract schema validity and hash | artifact validation of fake and real | contract |
| F2 | Synthetic isolated stack, eight tools | local stack | live (isolated) |
| F3 | HTTPX rows in `quickstart.md` | authorised snapshot | live (separately authorised) |

Codex's independent review questions (proposal, "Independent Codex review contract") map to: ambiguity → A1 to A5; adjacency versus trace → B1 to B5, C3, C4; honesty when data runs out → B6, B7, C2, SC-004; pin across layers → D1 to D4; disclosure and budget → E1 to E5; usefulness → F3 and `quickstart.md`.

## Evaluation Evidence

No retrieval, ranking, chunking, embedding, prompt or generation behaviour changes, so Principle III does not apply. These tools claim no benefit to an agent; navigation effort is compared only descriptively in F3, separately from the AG1 value evaluation (MCP-4) and under ADR-054. The frozen section 7A and T042 are untouched.

## Assumptions

- The graph for a pinned generation is immutable once ready, so a keyset continuation is stable.
- The assembler emits one record per (from, to, type) for CALL, IMPORTS and INHERITS today; #572 pins whether any path can store more.
- Persisted `start_line` and `end_line` on a node are verified ranges (issue #412) and NULL otherwise; generations written before #412 have NULL ranges and are reported `unavailable`, never inferred. The `symbol_path` column is NULL for every node written by the current assembler and is not used.
- The product API stays unauthenticated and single-user (ADR-059 access review); nothing here extends that.
- Slices are delivered and merged in the order in `plan.md`; the owner merges.

## Accepted amendment, not yet in force (spec 031, #604)

In force only when the complete Phase 0 release of spec 031 ships.

- **FR-080**: `structural_metadata_approved` becomes the `structure` capability of
  an approval. The rule stands: without it the three tools refuse, with `denied`,
  before any request, and the five MCP-1 tools, including file-scoped
  `list_declarations`, keep working. Legacy files keep the field and its meaning.
- **FR-081 to FR-093**: unchanged, including graph limitations, budgets and the
  failure vocabulary.
- **Tool count**: nine with `list_approved_repositories`. SC-007 and the recorded
  eight-tool run describe this spec's release and stand.
