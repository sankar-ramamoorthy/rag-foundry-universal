# Data Model

No schema change.

## Artifact row

| Field | Stored configuration file |
|---|---|
| `doc_type` | `configuration` |
| `text` | exact decoded text, newlines as for code |
| `start_line`, `end_line` | 1 and the line count; null when empty |
| vectors | none |

Files not stored keep `file` or `manifest` with empty text. Linked files have no
row.

## Gap record

`{category: "file_not_stored", path, reason}` in `structural_summary.gaps`.

Reasons: `credential_detected`, `secret_file_name`, `too_large`, `not_text`,
`unreadable`, `symbolic_link`, `screening_failed`.

## Derived values

- `source_kind`: adds `configuration`.
- `evidence_basis`: adds `configuration_only`,
  `documentation_and_configuration`, `code_and_configuration`,
  `code_documentation_and_configuration`.
