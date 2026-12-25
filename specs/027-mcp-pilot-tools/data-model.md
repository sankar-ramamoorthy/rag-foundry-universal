# Data Model: Read-only MCP Pilot

Entities are in-memory and per-process. Nothing is persisted by the adapter.

## ApprovalRecord (operator file, outside the repository)

| Field | Notes |
|---|---|
| `alias` | short operator name for the repository |
| `repo_id` | UUID, canonical lowercase form |
| `generation_id` | UUID of the approved generation |
| `commit_sha` | optional; recorded when known |
| `disclosure_destination` | free text the operator accepts (for example a named client and model) |
| `approved_at` | timestamp |
| `foundry_origin` | the one origin contacted; scheme and host and port only |

Validation: every field except `commit_sha` is required; UUIDs parse; the origin has
no path, query, credentials or fragment. A missing or invalid field stops start-up.

## OpenedPin

`repo_id`, `generation_id`, `commit_sha | null`, `still_current: bool`. Produced by
`open_repository` and echoed in every later call's arguments. The word *pin* is used
deliberately: Foundry's declaration results already have a `scope` field (declaration
coverage), and the two must not be confused.

## Continuation

Opaque to the agent. Wraps the upstream cursor with the tool, `repo_id`,
`generation_id` and the filters (glob, path) it was issued for. Any mismatch is refused
before a request.

## EvidenceResult

The upstream body, field for field, with: the envelope where present, nullable fields
unchanged, `source_kind` and digests, plus the tool's own `pin` (repo, generation).
No added claims. Its serialized size is measured against both budgets.

## ToolFailure

| Field | Meaning |
|---|---|
| `code` | the adapter's code: `denied`, `approval_superseded`, `invalid_upstream`, `budget_exceeded`, `timeout`, `cancelled`, `invalid_request`, `transport_error`, or `upstream` when Foundry's own classification stands |
| `upstream_code` | the product error code Foundry returned (`unavailable`, `stale`, `invalid_range`, `resource_limit`, `not_found`, `invalid_request`), or null when the failure did not come from Foundry |
| `message` | written by the adapter, one fixed sentence per code; never an upstream message |
| `recovery` | what the agent or operator can do next, written by the adapter |
| `details` | built from an allow-list only (below) |

Both codes are kept on purpose: `stale` becomes `approval_superseded` for recovery,
and `upstream_code` still says `stale`.

**Allow-list for `details`** (everything else is dropped, including unknown keys):

| Upstream code | Permitted detail fields |
|---|---|
| `resource_limit` | `limit_type`, `max_lines`, `max_text_bytes`, `max_response_bytes`, `max_queries`, `max_scan_bytes`, `max_seconds`, `requested_lines`, `requested_bytes` (numbers and the limit-type name only) |
| `not_found`, `unavailable` | `reason`, only when it is one of Foundry's closed reasons (`credential_detected`, `secret_file_name`, `type_not_readable`, `too_large`, `not_text`, `unreadable`, `symbolic_link`, `screening_failed`) |
| `stale` | none. The approved generation is already known to the caller |
| `invalid_range`, `invalid_request` | none |

**Identifiers are never forwarded.** Foundry's stale answers carry the unapproved
current generation in two shapes: the product's own routes use `current_generation_id`;
errors passed up from source reads carry `generation_id` (the generation found) and
`expected_generation_id`. All three are dropped. A failure never carries source text.
