# Proposed MCP tool contracts (spec 028)

**Status**: PROPOSED. Extends `specs/027-mcp-pilot-tools/contracts/tools.md`; everything stated there (pin on every call, approval gate, error construction, budgets measured on the wire, never clipped, no automatic retry, stdout reserved, no logging of paths, text or cursors) applies unchanged to these tools. The five MCP-1 tools are unchanged.

All three tools are read-only (`read_only_hint`, not destructive, idempotent, closed world), require `repo_id` and `generation_id` (the approved pair, MCP-1 FR-004), and are listed always. Without the structural-metadata approval they refuse at call time with `denied` and a message naming the missing approval, before any request to Foundry.

## `find_symbols`

Inputs: `repo_id`, `generation_id`, `query`, optional `path`, optional `limit` (1 to 50, default 10), optional `cursor`.
Answers: which indexed graph entities match this exact name, whether the match is none, unique or ambiguous over the whole set, and where each is (verified range, an unconfirmed stored range, several occurrences, or unavailable). Description states: exact and case-sensitive; ambiguity is data; `verified_range` means a complete scan of the file's recorded declarations found one occurrence (unique among recorded declarations when coverage is partial); `range_unconfirmed` is a range recorded for the node that may be one of several same-named definitions; use `list_declarations` for the file when in doubt; kind is null unless established.

## `get_relationships`

Inputs: `repo_id`, `generation_id`, `canonical_id` (exact; from `find_symbols` or the `canonical_id` of a file from `find_files`), optional `direction` (`outgoing` or `incoming`, default outgoing), optional `relation_types` (default `["CALL"]`), optional `limit` (default 10, max 50), optional `cursor`.
Over-budget results are refused with the measured size and, when the page holds more than one edge, the largest limit that fits BOTH the evidence budget and the complete-response budget (`Use limit N or smaller`; measured with the request's id and a worst-case continuation, so the advice is never optimistic); a single edge over a budget is reported with no advice to shrink the page.
Answers: which direct typed connections are recorded here, in their stored orientation, with the evidence the index holds. Description states: this lists recorded edges, not every call that exists; an unresolved target is a name the index could not bind, not proof of an external dependency; read the caller's source at the listed lines for the actual statement; no runtime claim.

## `trace_symbol`

Inputs: `repo_id`, `generation_id`, `canonical_id`, optional `direction`, optional `relation_types` (default `["CALL"]`), optional `max_depth` (default 2, max 6), optional `max_nodes` (default 12, max 30).
Answers: what can be reached and by which first-discovery paths, where the graph stops and why. Description states: a first-discovery tree, not every edge; depth and node limits are reported separately; a destination not shown is not thereby unreachable; use `get_relationships` for every direct edge; no continuation; to go further start a new trace from a named frontier node.

## Adapter behaviour specific to these tools

- Strict per-route upstream models (unknown fields dropped, missing or mistyped fields `invalid_upstream`); adapter-owned fields (`pin`, `ok`, continuation) written last and never taken from upstream.
- Identity, echo and envelope checks as in MCP-1; for `get_relationships` and `trace_symbol` the anchor echoed upstream must equal the requested one; every returned identifier must be a string within the contract's size limits.
- Continuations wrap the upstream cursor with the MCP-1 digest scheme (tool, repository, generation, filter digest); an upstream cursor over 4,096 characters or not URL-safe is never issued.
- A result over a budget returns `budget_exceeded` with the measured size and, for paged tools, a limit that would fit when the page holds more than one record.
- The new detail key `retry_after_seconds` (from `unavailable`) is allow-listed and passed as an integer within 1 to 300; no other upstream detail is relayed.
- The route allowlist and pinned artifact hash are updated in the same change as each route; no route outside the list is reachable.
