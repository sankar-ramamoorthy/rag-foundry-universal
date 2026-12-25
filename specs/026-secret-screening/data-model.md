# Data model: secret screening (#548)

## Screening record

`ingestion_requests.screening_record`, nullable JSON. Null means **not
screened**, including every row that predates this feature (SC-006).

| Field | Type | Rule |
|---|---|---|
| `policy_version` | string | |
| `implementation_version` | string | |
| `status` | string | `incomplete`, `failed`, `completed_with_exclusions`, `completed_without_detections` (FR-014) |
| `eligible` | integer | inputs that needed a decision |
| `screened` | integer | inputs with a decision |
| `withheld` | object | count by reason |
| `not_eligible` | object | count by reason |
| `reused` | integer | files whose stored material was carried forward |

The record holds counts only: no path, value or content.

**States**: written as `incomplete` when a run starts; ends as `failed` or one of
the completed states before the run is marked completed. A generation is served
only with a completed status or, for data predating this feature, no record.
`screened = eligible` for a completed status.

## Withheld file

No new table. A path-only `DocumentNode` of type `file` (empty text, no symbols
or relationships) and a `file_not_stored` gap in `structural_summary` with the
reason `credential_detected` or `screening_failed`, both already known to source
navigation and the MCP adapter.

## Refused document

A failed ingestion with reason `credential_detected`, a record with status
`completed_with_exclusions`, and no other row (FR-009, SC-005).
