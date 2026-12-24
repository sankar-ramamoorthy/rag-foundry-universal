I've read the source and I'm writing up the answer now.

`Timeout` is defined in **`httpx/_config.py:72-156`**, at commit `e347fb5e93b91f7cf63a575f595f33db8d90fe20`.

## Fields
It has four instance attributes, assigned in `__init__` (`httpx/_config.py:86-130`). It isn't a dataclass.

| Field | Meaning | Declared type in the first branch |
|---|---|---|
| `connect` | timeout for connecting | `Optional[float]` (`httpx/_config.py:101`) |
| `read` | timeout for reading | `Optional[float]` (`httpx/_config.py:102`) |
| `write` | timeout for writing | `Optional[float]` (`httpx/_config.py:103`) |
| `pool` | timeout for getting a connection from the pool | `Optional[float]` (`httpx/_config.py:104`) |

The meanings are my reading of the names. The docstring at `httpx/_config.py:73-84` only spells out connect and pool behaviour. `None` means no timeout (`httpx/_config.py:78`).

## How the fields are set
The constructor signature is `timeout` plus keyword-only `connect`, `read`, `write` and `pool`, all defaulting to the `UNSET` sentinel (`httpx/_config.py:86-94`).

- **Another `Timeout`:** its four values are copied, and passing any keyword fails an `assert` (`httpx/_config.py:95-104`).
- **A tuple:** it is read as `(connect, read, write, pool)`, with `write` and `pool` defaulting to `None` if omitted. Keywords are ignored (`httpx/_config.py:105-110`).
- **All four keywords given:** they are used directly and `timeout` is ignored (`httpx/_config.py:111-120`).
- **Otherwise:** `timeout` fills any unset field. If `timeout` is also unset, it raises `ValueError` (`httpx/_config.py:121-130`).

The accepted input type `TimeoutTypes` lists only a 4-element tuple (`httpx/_types.py:54-58`), although the code also handles 2 or 3 elements (`httpx/_config.py:107-110`).

## Related
- **Methods:** `as_dict` (`httpx/_config.py:132-138`), `__eq__` (`:140-147`) and `__repr__` (`:149-156`).
- **Default:** `DEFAULT_TIMEOUT_CONFIG = Timeout(timeout=5.0)` (`httpx/_config.py:246`).

## Tool behaviour
No call failed, and the repository was still current. These points are worth knowing:

- **Partial declaration coverage:** `list_declarations` marked `_config.py` as `partial`, because completeness "has not been independently established". It did list `Timeout` and its four methods, and the line ranges I checked matched the source. It doesn't list attributes, so the fields had to come from reading the source.
- **Missing line count:** `read_source` returned `total_lines: null` for lines 1–158 of `_config.py`, but `find_files` had already reported 248, and a later read of lines 244–248 did too. The description says "when known", and here it was known.
- **Digests:** `text_sha256` was `null` on both partial reads of `_config.py` and filled in on the full read of `_types.py`. `returned_text_sha256` was always present. I didn't recompute either one.
- **Coverage label:** the read of lines 244–248 was labelled `coverage: complete` although `complete_file` was `false`. The label seems to mean nothing follows the range, not that the whole file was returned.
