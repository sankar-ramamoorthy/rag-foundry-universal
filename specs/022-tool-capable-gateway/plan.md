# Plan: tool-capable inference gateway

Implements [spec.md](spec.md) under #516, one slice at a time. Each slice is
test-first, mergeable on its own and needs the owner's authorization before it
starts. Slices 1 through 5 have merged. Slice 6 is specified and approved (2026-12-11) under #516; its implementation is authorized and unmerged until the owner accepts it.

## Slices

| Slice | Content | Status |
| --- | --- | --- |
| 1 | Control plane: credentials, approvals, ceilings, signed pins, limits, admin routes, errors ([slice-1-control-plane.md](slice-1-control-plane.md)) | Delivered, merged with PR #517 |
| 2 | Completion route, owned transport, OpenAI-compatible route, usage and finish reason ([slice-2-openai-transport.md](slice-2-openai-transport.md)) | Delivered, merged with PR #524 (accepted at e3675f7, 2026-12-09) |
| 3 | `nvidia_nim`, `groq`, `openrouter`, `anthropic` routes ([slice-3-provider-routes.md](slice-3-provider-routes.md)) | Delivered, merged with PR #526 (a730673, 2026-12-11) ([verification](/DOCS/test_results/2026-12-10-516-slice-3-verification.md)) |
| 4 | Native Ollama adapter ([slice-4-native-ollama.md](slice-4-native-ollama.md)) | Delivered, merged with PR #529 (c1f6b8a, 2026-12-11) ([verification](/DOCS/test_results/2026-12-11-516-slice-4-verification.md)) |
| 5 | Declared prices and money limits (money accounting must not assume one outbound gateway request is one billed inference: OpenRouter can route inside its own infrastructure) ([slice-5-declared-prices.md](slice-5-declared-prices.md)) | Delivered with PR #531 at d3d8600 |
| 6 | [Cancellation, capture and privacy](slice-6-cancellation-capture-privacy.md) | Specification merged with PR #532 (a7f1c6a, 2026-12-11); implemented on a draft PR, unmerged until the owner accepts it ([verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md), [operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md)) |

## Slice 1 design

New package `llm_service/src/gateway/`. Nothing in Ask's path changes.

| Module | Responsibility |
| --- | --- |
| `errors.py` | `GatewayError`, the error codes and statuses, the reply envelope |
| `limits.py` | Built-in ceilings and their highest settable values (FR-018) |
| `store.py` | Atomic file write and the advisory lock, shared by credentials and settings |
| `credentials.py` | Caller token, admin secret, signing key and fingerprint key: environment or generated, persisted, checked equal |
| `settings.py` | `settings.json`: approvals and ceilings, atomic write under a lock, whole-update validation |
| `connections.py` | Resolve a model with the existing registry; provider and address rules; approval check; routing fingerprint |
| `pins.py` | Pin payload, signature, size limit, issue and verify |
| `routes.py` | The four routes, manual JSON parsing, authentication |

Decisions that follow from the spec:

- **Existing resolver reused.** `get_registry().resolve()` resolves every
  model. The one change to existing code is an optional `credential_headers`
  field on `ResolvedModel`, filled from the registry entry (FR-005). It has no
  effect on Ask.
- **No FastAPI body models** on the gateway routes. Bodies are parsed by hand
  so that every refusal is a gateway error with `error.field`, and Ask's 422
  format is not touched.
- **Keys are read from their files on each use**, so every worker on the volume
  sees a revocation at once.
- **Approval identifiers** (FR-054) are random; the built-in local approval has
  the fixed identifier `builtin` until it is withdrawn and approved again.
- **Fingerprint and approval order at verification**: signature, expiry,
  fingerprint (409 `pin_connection_changed`), then approval (403
  `connection_not_approved`).
- **Start-up creates, requests read.** `gateway.start()` runs `credentials.ensure()`
  once. A request never creates a file or a directory; a missing or damaged
  credential makes the routes refuse with `gateway_unavailable`. On native
  Windows the gateway is unavailable unless `LLM_GATEWAY_STATE_DIR` and
  `LLM_GATEWAY_TOKEN_DIR` name a directory: nothing is created at the drive root,
  and nothing already in the default locations is read or trusted. The packaged
  Linux container still provisions the defaults automatically.
- **Stored settings must be complete.** A version-1 file lacking a ceiling field,
  or holding an unknown one, is refused (`gateway_unavailable`), never merged
  with the built-in values. Only a file that genuinely does not exist means
  defaults; a permission error or a directory in its place refuses.
- **One registry reading per operation.** Issuing and verifying a pin read the
  registry once; the route, the approval and the fingerprint come from that
  `Connection` snapshot. The registry is replaced when a policy changes, so
  separate readings could disagree. FR-028's API version is fingerprinted where
  it is configured (address or header); the registry has no separate field.
- **Tests offline.** A per-test guard refuses any socket connection or name
  lookup, and each test asserts it saw none. State lives in temporary
  directories; credentials are synthetic.

## Verification

- `uv run --locked pytest tests/ -q` in `llm_service`: existing tests unchanged
  plus the gateway tests.
- Pyright (the whole-project hook is skipped for #516 commits only, with the
  owner's conditions): the baseline is 637 errors; the gateway code and the
  modified files add none. Sanitized evidence is in
  `DOCS/test_results/`.
- No deployment, live inference or credential change.

## Carried into slice 2

### Acceptance criteria added by the reviews

- **The pinned model is the model sent.** The transport sends
  `verified.claims.route`. It never uses the connection snapshot's own route,
  which is a probe model for endpoint and provider connections, nor the model an
  alias points to now.
- **Routing inputs equal what was fingerprinted.** The address, the header names
  and values, and the account selectors (the OpenAI organization and project
  variables) that the transport sends must be exactly the ones in the verified
  fingerprint. A test fails if the transport adds, drops or changes one.
- **Unsupported settings are refused, not dropped.** The transport applies every
  fixed setting in the pin or refuses the call; none is silently omitted. The
  provider table starts with `seed` refused for Anthropic and `reasoning: off` and
  `context_window` refused outside Ollama.

### Earlier requirements

- **The transport uses the verified snapshot.** `pins.verify_connection` returns
  the claims and the `Connection` that was checked. The outbound request must be
  built from that object (address, headers, credentials) and must not resolve
  the connection again after verification. Slice 2 needs a test that fails if it
  does.
- **`run_seconds` is a whole number of seconds.** Confirmed with the runtime side
  (2026-12-09, owner): `run_seconds = ceil(effective wall_seconds) + 15`, taken from
  the wall time, not the worker orphan deadline. A pin may expire before worker
  cleanup finishes; that is accepted. Actual deadline behavior and
  admission-to-worker latency remain PA-05 integration checks.
- **The caller-token file is mode 0644.** That is acceptable only in its
  dedicated, read-only shared volume. Check the real mount and the runtime's
  access when packaging.
- **Persistence is atomic, not crash-durable** (no `fsync`), and the cross-process
  lock does nothing on native Windows. Neither is to be claimed otherwise.
