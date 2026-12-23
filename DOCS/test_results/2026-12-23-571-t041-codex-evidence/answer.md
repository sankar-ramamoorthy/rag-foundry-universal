## Definition

`httpx.Timeout` is defined in **`httpx/_config.py:72–156`**, with its constructor at `httpx/_config.py:86–130`.

## Fields

It has four instance fields, each typed as `float | None`.

| Field | Type | Source |
|---|---|---|
| `connect` | `float \| None` | `httpx/_config.py:101` |
| `read` | `float \| None` | `httpx/_config.py:102` |
| `write` | `float \| None` | `httpx/_config.py:103` |
| `pool` | `float \| None` | `httpx/_config.py:104` |

The `as_dict()` method confirms all four fields (`httpx/_config.py:132–138`).

The `timeout` constructor argument supplies a default for unspecified fields. It is not a separate instance field (`httpx/_config.py:86–94, 121–130`).

## Foundry verification

All five tools ran successfully in the requested order against the current approved generation, at commit `e347fb5e93b91f7cf63a575f595f33db8d90fe20`.

Two limitations surfaced:

- `list_declarations` reported partial coverage because extraction completeness had not been independently established. This was consistent with its description.
- `read_source` returned `null` for `total_lines` and `text_sha256`, even though `find_files` reported 248 lines for the file. It did return the requested source lines 72–156 and their SHA-256 digest.

Neither limitation prevented verification of the class or its fields.
