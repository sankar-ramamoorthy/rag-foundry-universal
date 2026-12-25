# Validation guide (spec 028)

How the feature is proved, in order. Nothing here runs until the spec is accepted and a slice exists. No hosted model, no real-client check and no non-synthetic repository is used without separate authorisation.

## 1. Deterministic fixtures (every slice)

Per service: `uv run pytest` from the service directory. Orchestrator graph logic is tested on `CodebaseGraph` fixtures built in the test (diamond, two types, self-loop, cycle, repeated sites, reverse, unresolved receiver beside a resolved callee, unindexed import root, overriding method, withheld node, duplicate stored triple, rows shuffled). Adapter: `cd mcp_server && uv run --locked pytest tests -q`, against the schema-validated fake, plus real stdio runs with string request ids of 64 and 5,000 characters and Unicode content. Acceptance IDs: see the matrix in `spec.md`.

## 2. Isolated synthetic stack (S4, F2)

A scratch database in a non-production Postgres container, services as host processes on private ports, local embedder, a synthetic repository (nested transport-style directories, duplicate names, overloads, a recursive function, a function with 70 call sites to one callee, an unresolved receiver, an unindexed import). Record: code commit, product contract version, client versions, each call, payload bytes, latency, missing evidence, failures. Tear down. Never touch the main development database.

## 3. HTTPX development rows (F3, separately authorised, renewed generation approval)

Reported on repository `encode/httpx`, source `e347fb5e93b91f7cf63a575f595f33db8d90fe20`, generation `f4b5b99f-5e9b-47ba-a35f-efddaba65e73` (development example, not a global accuracy estimate; any re-ingestion needs renewed approval and recorded differences).

| Row | Expected observation |
|---|---|
| Timeout lookup | `find_symbols` finds the class; its range reads exactly through `read_source`. |
| Ambiguity | `get` returns candidates (ambiguous); `Client.get` is `httpx/_client.py#Client.get`, 1036 to 1063. |
| Call evidence | `Client.get` to `Client.request` at 1053, confidence 1.0, count 1; `Client.request` to `BaseClient.build_request` at 812. |
| Central chain | Five edges from `Client.get` to `Client._send_single_request`, each verified one by one; depth 5 shows `truncated` or the full chain; a missing hop is never added. |
| Reverse | Incoming CALL to `Client._send_single_request` keeps the caller and line 979. |
| Public API break | `httpx/_api.py#get` calls `request` at 195; `request` calls `Client` at 102; the `client.request` call at 109 is an unresolved name; no edge to `Client.get` exists. |
| Dynamic dispatch | `Client._send_single_request` calls `_transport_for_url` at 1005; `transport.handle_request` at 1014 is an unresolved name; incoming OVERRIDES on `BaseTransport.handle_request` lists candidate implementations without choosing one. |
| External boundary | `HTTPTransport.handle_request` (230 to 259): `httpcore` use at 235 (the import inside the function), 237, 239 and 249 is read from source (corrected 2026-12-24: the first draft said 237, 250, 254, which the pinned source does not have); the module import is an `unresolved_import_root` or an indexed module as recorded, not an asserted dependency. |

Each row records steps taken, supporting ranges, and conclusions the tools did not support. Navigation effort is compared descriptively only; this is not the AG1 value evaluation.

## 4. Independent review

Codex reviews the submitted commit and the recorded tests against the review questions mapped in `spec.md`, not an implementation summary.
