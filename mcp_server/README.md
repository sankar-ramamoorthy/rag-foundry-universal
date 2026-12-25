# foundry-mcp

A read-only [MCP](https://modelcontextprotocol.io) adapter over Foundry's supported
product API (product API 0.12.0, ADR-059). It lets a local MCP client (Claude Code,
Codex) explore **one approved repository at one approved generation** with six tools.
It is a pilot: [spec 027](../specs/027-mcp-pilot-tools/spec.md),
[ADR-061](../DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md),
issue #571. It is an external client of the product API, not a Foundry service: it
reads no database, calls no model, and adds no Foundry endpoint.

| Tool | Reads | Notes |
|---|---|---|
| `open_repository` | `/readiness` | approved repo and generation, `still_current` |
| `orient_repository` | `/orient` | counts, languages, services, manifests, gaps |
| `find_files` | `/files` | glob over paths; **files, not symbols** |
| `list_declarations` | `/declarations` | one file's declarations; partial coverage is not "empty" |
| `read_source` | `/source` | exact text for a line range (at most 200 lines) |
| `find_symbols` | `/symbols` | exact-name lookup of indexed code symbols (spec 028); needs `structural_metadata_approved` |
| `get_relationships` | `/relationships` | the recorded direct typed edges around one exact entity (spec 028); needs `structural_metadata_approved` |
| `trace_symbol` | `/trace` | a bounded first-discovery tree of recorded edges from one exact entity (spec 028); needs `structural_metadata_approved` |

`still_current` is generation currency within the approved repository ID. It does
not say whether that ID has been superseded by another repository record; see the
[repository identity change](../DOCS/deployment/repository-address-identity-change.md).

`find_symbols` is the first structural tool ([spec 028](../specs/028-mcp-structural-navigation/spec.md),
issue #578). `resolution` (none, unique, ambiguous) and `candidate_count` describe the
WHOLE match set whatever `limit` is; each candidate says what is known about its
location (`verified_range`, `range_unconfirmed`, `multiple_occurrences`, `unavailable`)
and `kind` is null unless it was established. A graph that is not yet loaded can make
the first call return `unavailable` with a bounded `retry_after_seconds`: call again
after that long (the adapter never retries).

`get_relationships` lists what the index RECORDED around one exact `canonical_id`
(from `find_symbols` or `find_files`): `direction` outgoing or incoming, `relation_types`
(default CALL only, never expanded), stored orientation, exact `total_edges`, a
`target_resolution` per edge (`unresolved_name` is a name the index could not bind, not
proof of an external dependency) and evidence only where recorded (call sites are the
caller's lines, at most 64 with the exact count). A missing edge is not proof there is no
call. An over-budget page is refused with the largest limit that fits.

`trace_symbol` walks recorded edges breadth first from one exact `canonical_id` and
returns a FIRST-DISCOVERY TREE, not every edge: each node is attributed to the first
edge that reached it (use `get_relationships` for all direct edges). `max_depth`
(default 2, maximum 6) and `max_nodes` (default 12, maximum 30) are reported
separately as `depth_limited` and `truncated`; a name the index could not bind is a
gap (with its call sites for a CALL), never a node, never followed, and not proof of
an external dependency. There is no continuation: to go further, start a new trace
from a node at the edge of the last one. An over-budget trace is refused with the
largest `max_nodes` that fits, or says plainly that none does.

Not in this increment: impact, retrieval, Ask, Investigate,
repository listing, anything that writes.

## Before you use it: what you are approving

Local stdio does **not** stop a hosted model from receiving what the tools return. When
a client sends tool results to a hosted model, repository text leaves your machine.
Approving a repository here means approving that disclosure, to the destination you
name. Review the exact checkout for credentials first (code screening is not yet
complete, see issue #548). The adapter returns only what Foundry already holds as
readable text, and withheld files stay withheld, but it cannot judge what is sensitive.

## The approval record

A JSON file you own, **outside the repository**. The adapter will not start without it
and every field except `commit_sha` and `structural_metadata_approved` is required.

```json
{
  "alias": "httpx-dev",
  "repo_id": "<repository UUID>",
  "generation_id": "<UUID of the generation you approve>",
  "commit_sha": "<full source commit, optional>",
  "disclosure_destination": "<the client and model destination you accept>",
  "approved_at": "2026-12-23T09:00:00Z",
  "foundry_origin": "http://<host>:<port>",
  "structural_metadata_approved": false
}
```

- `structural_metadata_approved` is optional and defaults to `false`. Symbol names, paths
  and relationships are disclosure of their own, so `find_symbols` refuses (before any
  request, with the same answer whatever was asked) unless you set it to `true`. It must
  be a JSON boolean. The five original tools do not need it.

- `foundry_origin` is the one origin contacted: scheme, host and optional port only. It
  has no default anywhere in this repository.
- Approval is **per generation**. Every new ingestion needs a new approval, even for the
  same commit, because ingestion and screening behaviour can change. When Foundry moves
  on, calls stop with `approval_superseded`; review the new generation, edit the record,
  restart the adapter, and open again. The adapter never switches generation itself.
- Find the generation id with the product API's `/v1/product/repos/{repo_id}/readiness`.

## Running it

```
cd mcp_server
uv sync --locked
uv run --locked foundry-mcp --approval /path/to/approval.json
```

The path may instead come from `FOUNDRY_MCP_APPROVAL`. The adapter speaks MCP over
stdio: stdout carries only protocol messages; logs go to stderr and never contain
paths, source text, secrets or cursors.

### Claude Code

```
claude mcp add foundry -- uv run --locked --project /path/to/rag-foundry-universal/mcp_server foundry-mcp --approval /path/to/approval.json
claude mcp list
```

### Codex

```
codex mcp add foundry -- uv run --locked --project /path/to/rag-foundry-universal/mcp_server foundry-mcp --approval /path/to/approval.json
codex mcp list
```

Neither `mcp list` command lists tools, and neither asks a model anything. Observed
(T040, [report](../DOCS/test_results/2026-12-23-571-t040-discovery.md)):

- `claude mcp list` starts the server and shows `✔ Connected` (registration and
  connectivity). To see the tools and their parameters without a model, open `/mcp` in an
  interactive Claude Code session and select the server. Claude Code 2.1.357 shows the
  optional parameters (`alias`, `limit`, `cursor`, `start_line`, `end_line`) with type
  *unknown*: it does not resolve their `anyOf` with `null`. The schemas are valid.
- `codex mcp list` shows configuration and enabled status only (Codex 0.179.0): it does not
  start the adapter. Discovery without a model: `codex app-server --stdio`, then
  `initialize`, `initialized`, and `mcpServerStatus/list` with `detail: toolsAndAuthOnly`.

Calling a tool through a client drives a model, which may be hosted: that is the disclosure
you approved above.

## Limits and failures

- `find_files` default 20, maximum 50. `list_declarations` default 20, maximum 64.
  `find_symbols` and `get_relationships` default 10, maximum 50.
  `trace_symbol` `max_depth` default 2 (maximum 6), `max_nodes` default 12 (maximum 30).
  `read_source` defaults to 80 lines from `start_line` (1) and allows at most 200.
- A result over 24 KiB of evidence or 64 KiB in total is refused with the measured size
  and how to ask for less. It is never clipped. The total is the complete JSON-RPC
  response as written to the client (structured content plus the text form, which is
  escaped again inside the message, and the request id, which may be a long string). Ordinary text: 200 lines fit up to about 120
  characters per line. Text full of quotes or backslashes costs about three times its
  size and is refused sooner, so ask for fewer lines.
- Continuation tokens (`next_cursor`) are bound to the tool, repository, generation and
  filters they were issued for, hold Foundry's own cursor (at most 4,096 characters), and
  are never issued unless the adapter can consume them.
- A failure carries the adapter's `code`, Foundry's `upstream_code` when there was one,
  and a recovery hint. Codes: `denied`, `approval_superseded`, `invalid_upstream`,
  `budget_exceeded`, `timeout`, `transport_error`, `invalid_request`, `upstream`.
- No retries; a per-request time limit; cancellation ends the request.

## Tests

```
cd mcp_server && uv run --locked pytest tests -q
```

Offline: a fake Foundry (over `httpx.MockTransport`, and over a real local socket for
the stdio wire tests) whose every response is validated against the JSON Schemas in
`frontend/openapi/product.openapi.json`, the SDK's in-memory client, and real stdio
subprocesses. The contract test pins the artifact's hash and checks the adapter's own
models (`foundry_mcp.models`) against it; if the product API changes, review the adapter
against it, then update `tests/contract/PRODUCT_API.sha256`.

Against a real, isolated Foundry holding a synthetic repository (T043, never a repository
you care about): set `FOUNDRY_MCP_LIVE_APPROVAL` (an approval record whose origin is the
orchestrator) and `FOUNDRY_MCP_LIVE_CHECKOUT` (the checkout, for exact comparison) and
run `tests/integration/test_live_foundry.py`; add `FOUNDRY_MCP_LIVE_STALE=1` with an
approval for an older generation for the stale case. Without them these tests skip.
The eight-tool closeout run of spec 028 (T050) is a driver script over real stdio, kept with
its results in `DOCS/test_results/2026-12-24-578-s4-evidence/`.

Real-client discovery and calls, and any evaluation, are separate and need the
operator's authorization (see the spec's tasks T040 and T041).
