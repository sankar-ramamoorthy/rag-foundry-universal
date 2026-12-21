# Response additions: spec 024

All additions are optional for clients and change no existing field.

| Response | New field |
|---|---|
| ingestion and orchestrator source read | `source_kind` |
| product source read | `source_kind` |
| Ask citation (`/v1/rag`, product Ask) | `source_kind` |
| investigation evidence, recorded excerpt | `source_kind` |
| investigation finding | `evidence_basis` |
| investigation run envelope | a limitation note when findings rest on documentation only |

`source_status` becomes `available` for repository Markdown in discovery and
Locate. Product API version: 0.10.0.
