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

## OpenedScope

`repo_id`, `generation_id`, `commit_sha | null`, `still_current: bool`. Produced by
`open_repository` and echoed in every later call's arguments.

## Continuation

Opaque to the agent. Wraps the upstream cursor with the tool, `repo_id`,
`generation_id` and the filters (glob, path) it was issued for. Any mismatch is refused
before a request.

## EvidenceResult

The upstream body, field for field, with: the envelope where present, nullable fields
unchanged, `source_kind` and digests, plus the tool's own `scope` (repo, generation).
No added claims. Its serialized size is measured against both budgets.

## ToolFailure

`code`, `message`, `recovery`, optional `details` limited to safe fields. Codes: the
product codes (`unavailable`, `stale`, `invalid_range`, `resource_limit`, `not_found`,
`invalid_request`) plus adapter codes `denied`, `approval_superseded`,
`invalid_upstream`, `budget_exceeded`, `timeout`, `cancelled`. Never carries source text.
