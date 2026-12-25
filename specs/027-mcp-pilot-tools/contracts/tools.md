# Tool contracts: MCP-1

Product API 0.11.0, GET only, under `/v1/product/repos/{repo_id}`. Inputs after `open`
all carry `repo_id` and `generation_id`. All tools are annotated read-only. Every result
includes the pin (repository and generation) it was read at. Defaults and caps are the spec's (FR-006 to FR-010).

| Tool | Inputs (besides the pin) | Upstream | Returns |
|---|---|---|---|
| `open_repository` | `alias?` | `/readiness` | `repo_id`, approved `generation_id`, `commit_sha \| null`, `still_current`. No envelope: readiness has none. |
| `orient_repository` | none | `/orient?generation_id` | counts, languages, services, manifests, gaps, `heuristic_fields`, envelope |
| `find_files` | `glob`, `limit` (20, max 50), `cursor?` | `/files` | files (`path`, `source_status`, `unavailable_reason`, `total_lines`, `doc_type`), `next_cursor`, envelope |
| `list_declarations` | `path`, `limit` (20, max 64), `cursor?` | `/declarations` | occurrences (`ordinal`, `qualified_name`, `kind`, `owner_ordinal`, `start_line`, `end_line`), `coverage`, `reason`, `reason_code`, `scope`, `next_cursor`, envelope |
| `read_source` | `path`, `start_line` (1), `end_line` (start+79, max 200 lines from start) | `/source?start_line&end_line` (both always sent) | `text`, bounds returned, `representation`, `source_kind`, `returned_text_sha256`, `text_sha256 \| null`, `total_lines \| null`, `complete_file`, `next_start_line`, envelope |

## Rules common to all

- Reject before any request: unapproved repo or generation (`denied`), a malformed
  UUID, path or glob, out-of-range limits, a continuation from another pin.
- After the response: check identity (repo, generation, path), the envelope, and for
  `read_source` the digest of the text. A mismatch is `invalid_upstream`.
- `stale` upstream becomes `code: approval_superseded` with `upstream_code: stale`.
  Failure fields come from the allow-list in `data-model.md`; every generation
  identifier in the upstream error (`current_generation_id`, `generation_id`,
  `expected_generation_id`) is dropped, and the upstream message is never forwarded.
- Failures are returned as explicit error results with structured content, not raised,
  so the SDK does not log or reword them.
- A result over 24 KiB of evidence or 64 KiB in total (the complete response message as
  written to the client, nested escaping included) is `budget_exceeded` with the
  measured size, the limit and how to ask for less. Never clipped.
- `find_files` text: `*` matches within one path component; `**` is recursive only
  as a whole component; the tool finds files, not symbols.
- No retries. A per-request time limit. Cancellation ends the request.
