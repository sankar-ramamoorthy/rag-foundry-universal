# Response changes

All additive.

| Response | Change |
|---|---|
| source read of a `configuration` file | works as for code; `source_kind: configuration` |
| source read of an unstored file | same error code; `details.reason` and a message saying why |
| source files and locate | `unavailable_reason`, present only when a reason is recorded |
| ORIENT `gaps` | entries with category `file_not_stored` |
| investigation evidence and findings | the new kind and basis values |
| product API version | 0.10.0 to 0.11.0 |

The separate investigation service reads the source routes and ORIENT. Whether it
accepts the new values and field cannot be checked from this repository.
