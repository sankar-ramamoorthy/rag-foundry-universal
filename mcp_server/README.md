# foundry-mcp

A read-only [MCP](https://modelcontextprotocol.io) adapter over Foundry's supported
product API (ADR-059). It lets a local MCP client (Claude Code, Codex) explore
**repositories you have approved, each at the generation you approved**, with nine
tools. It is an external client of the product API, not a Foundry service: it reads
no database, calls no model, and adds no Foundry endpoint. Design:
[spec 027](../specs/027-mcp-pilot-tools/spec.md),
[spec 028](../specs/028-mcp-structural-navigation/spec.md),
[spec 031](../specs/031-mcp-approval-lifecycle/spec.md),
[ADR-061](../DOCS/adr/ADR-061-mcp-adapter-architecture-and-evidence-boundary.md),
[ADR-063](../DOCS/adr/ADR-063-mcp-approval-lifecycle.md).

## Set up

```
uv tool install --with-requirements https://raw.githubusercontent.com/sankar-ramamoorthy/rag-foundry-universal/foundry-mcp-v0.2.0/mcp_server/requirements.lock.txt \
  "foundry-mcp @ git+https://github.com/sankar-ramamoorthy/rag-foundry-universal@foundry-mcp-v0.2.0#subdirectory=mcp_server"
foundry-mcp install     # registers with every client found: Claude Code, Codex
foundry-mcp approve     # asks what it needs, shows what you are approving
```

The `foundry-mcp-v0.2.0` tag is created when Phase 0 is accepted; until then, use a
commit id in its place.

The first `approve` asks where Foundry is, which repository, and where its content will
go, then asks you to type the approval's name. No identifier is typed and no file is
edited. Start a new client session once, after `install`; approvals made later apply to
the running server on its next call.

## Everyday use

| To | Run |
|---|---|
| add a repository | `foundry-mcp approve <name>` |
| renew after a new ingestion | `foundry-mcp approve <name>` (shows old and new commit) |
| allow lookup, relationships and traces | `foundry-mcp approve <name> --structure` |
| stop | `foundry-mcp revoke <name>` |
| see what is approved, and what changed | `foundry-mcp list`, `foundry-mcp history` |
| find out why something is refused | `foundry-mcp doctor` |

A new approval is for the clients `install` registered, and its destination is the one
of your last approval; both are shown before you confirm, and `--client`, `--any-client`
and `--destination` change them. An existing approval keeps its own clients and
destination until you change them. Anything that lets more out needs the name typed at a
terminal; narrowing and revoking do not.

Upgrading, or going back: the same `uv tool install` command with another tag and
`--force`. Approvals are unchanged, and deploying Foundry does not change the adapter.

## Tools


| Tool | Reads | Notes |
|---|---|---|
| `list_approved_repositories` | the approval store | the approvals this client can use; no request to Foundry |
| `open_repository` | `/readiness` | an approved repo and generation, `still_current` |
| `orient_repository` | `/orient` | counts, languages, services, manifests, gaps |
| `find_files` | `/files` | glob over paths; **files, not symbols** |
| `list_declarations` | `/declarations` | one file's declarations; partial coverage is not "empty" |
| `read_source` | `/source` | exact text for a line range (at most 200 lines) |
| `find_symbols` | `/symbols` | exact-name lookup of indexed code symbols (spec 028); needs `structure` |
| `get_relationships` | `/relationships` | the recorded direct typed edges around one exact entity (spec 028); needs `structure` |
| `trace_symbol` | `/trace` | a bounded first-discovery tree of recorded edges from one exact entity (spec 028); needs `structure` |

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

Not provided: impact, retrieval, Ask, Investigate, anything that writes.

## Before you use it: what you are approving

Local stdio does **not** stop a hosted model from receiving what the tools return. When
a client sends tool results to a hosted model, repository text leaves your machine.
Approving a repository here means approving that disclosure, to the destination you
name. Review the exact checkout for credentials first (code screening is not yet
complete, see issue #548). The adapter returns only what Foundry already holds as
readable text, and withheld files stay withheld, but it cannot judge what is sensitive.

## Approvals

Approvals live in a per-user file: `~/.config/foundry-mcp/approvals.json` on Linux
(or under `XDG_CONFIG_HOME`), `%LOCALAPPDATA%\foundry-mcp\approvals.json` on
Windows. It is read on every call, and every change is logged beside it.

- **Not access control.** An approval limits what these tools return. It does not stop
  anything from reading Foundry: the product API has no caller authentication (#208).
- **The typed confirmation does not prove a person is there.** A process with your
  operating-system rights can drive a terminal or write the file. The log is not
  tamper-evident against the same user.
- **Client names are reported by the client.** Binding prevents accidental reuse only.
- **Approval is per generation.** Every new ingestion needs a new approval, even for the
  same commit, because ingestion and screening behaviour can change. The adapter never
  switches generation itself.
- On Linux a file others can write is refused. On Windows only that it is a regular
  file is checked.
- Revoking applies from the next call. Evidence already delivered cannot be recalled.

## Running it by hand

`foundry-mcp` serves the store over stdio; `--alias NAME` (repeatable) restricts it to
some approvals and `--store PATH` uses another file. Stdout carries only protocol
messages; logs go to stderr and never contain paths, source text, secrets or cursors.

To see the tools without calling a model: `claude mcp list` then `/mcp` in Claude Code;
for Codex, `codex app-server --stdio` with `mcpServerStatus/list`
([observed](../DOCS/test_results/2026-12-23-571-t040-discovery.md)). Calling a tool
through a client drives a model, which may be hosted: that is the disclosure you
approved.

## Moving from the pilot

The pilot ran from a source checkout with one hand-written record,
`--approval FILE` (or `FOUNDRY_MCP_APPROVAL`). That still works unchanged. To move:

```
foundry-mcp import /path/to/approval.json   # asks you to confirm; the file is not changed
foundry-mcp install --replace               # replaces the registration named `foundry`
```

`install` leaves a different registration named `foundry` alone unless you give
`--replace`. A client with the pilot registered in one project's local scope keeps using
it there until you remove it with that client's own command.

To go back: register the pilot command again, as in
[spec 027](../specs/027-mcp-pilot-tools/quickstart.md). The record was never modified.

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
  and a recovery hint. Codes: `denied`, `approval_superseded`, `approval_revoked`,
  `approvals_invalid`, `invalid_upstream`,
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
