# Plan: tool-capable inference gateway

Implements [spec.md](spec.md) under #516, one slice at a time. Each slice is
test-first, mergeable on its own and needs the owner's authorization before it
starts. All six slices have merged (the last on 2026-12-12).

## Slices

| Slice | Content | Status |
| --- | --- | --- |
| 1 | Control plane: credentials, approvals, ceilings, signed pins, limits, admin routes, errors ([slice-1-control-plane.md](slice-1-control-plane.md)) | Delivered, merged with PR #517 |
| 2 | Completion route, owned transport, OpenAI-compatible route, usage and finish reason ([slice-2-openai-transport.md](slice-2-openai-transport.md)) | Delivered, merged with PR #524 (accepted at e3675f7, 2026-12-09) |
| 3 | `nvidia_nim`, `groq`, `openrouter`, `anthropic` routes ([slice-3-provider-routes.md](slice-3-provider-routes.md)) | Delivered, merged with PR #526 (a730673, 2026-12-11) ([verification](/DOCS/test_results/2026-12-10-516-slice-3-verification.md)) |
| 4 | Native Ollama adapter ([slice-4-native-ollama.md](slice-4-native-ollama.md)) | Delivered, merged with PR #529 (c1f6b8a, 2026-12-11) ([verification](/DOCS/test_results/2026-12-11-516-slice-4-verification.md)) |
| 5 | Declared prices and money limits (money accounting must not assume one outbound gateway request is one billed inference: OpenRouter can route inside its own infrastructure) ([slice-5-declared-prices.md](slice-5-declared-prices.md)) | Delivered with PR #531 at d3d8600 |
| 6 | [Cancellation, capture and privacy](slice-6-cancellation-capture-privacy.md) | Delivered, merged with PR #533 (accepted by the owner at 43c7c6a, merge commit 98bf6eb, 2026-12-12); specification merged with PR #532 ([verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md), [operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md)) |

## After the six slices: not verified

The six slices are the gateway implementation, verified **offline** against a mock
provider. That is a completed offline implementation, **not production readiness**. None
of the following is done or claimed; each needs its own authorization. The repository's
open items are tracked in #535.

| Item | What is outstanding |
| --- | --- |
| Live compatibility | No route has run against a live provider: request acceptance, reply and error shapes, usage, finish reasons, billing behavior |
| Native Ollama usage validation | The five [PA-05 live-validation requirements](slice-4-native-ollama.md#pa-05-integration-requirements-owner-2026-12-11); usage stays `source: "unknown"` until then |
| Live integration | The external runtime has not been run against this gateway |
| Packaging (PA-06, PA-07) | Compose declares no volume for the generated caller-token directory, so a runtime cannot yet mount it read-only (FR-002, mode 0644); caller-token provisioning; operator-wide capture left off (requirement C4, FR-061); multi-worker start-up on a shared volume |
| Deployment | Nothing was deployed under these slices |
| Carried limitations | Proxy and private CA support (#525); DNS and certificate failure classification; admission-to-worker latency against pin lifetime |

### External runtime work packages (PA-05)

Status of the Linux workstream as **reported by the owner on 2026-12-12**. The work is
in the external runtime's repository and is not verified from this one.

| Work package | Status |
| --- | --- |
| PA-05a, durable accounting | Implemented, verified and closed |
| PA-05b, gateway client | Implemented, verified and closed on Linux local `main` at `2a2d7957d36bbf755e07945c3d40a9f4080a1b39`, against contract 0.10.0-draft: core 2,091 passed, 52 skipped; service image 2,574 passed, 3 skipped; characterization 23 passed; deterministic cancellation stress 120 of 120. **No live Foundry integration** |
| PA-05c, monetary accounting | Specification under owner review (LAB-033 / M11); implementation **not authorized** |

PA-05c's scope: runtime-owned cumulative USD budgets; immutable pricing obtained through
Foundry priced pins; exact decimal arithmetic, rounded up once per call to one
micro-dollar; durable monetary reservation, reconciliation and recovery on the PA-05a
journal and acknowledgement; budgets that work without a token ceiling; conservative
accounting for missing, unknown or interrupted usage; provider-reported tokens, estimated
reservations, charged amounts and unknown invoices kept distinct. It gives no hard invoice
guarantee and does not claim that estimated reservations prevent all overshoot. It asks
for no further Foundry pricing or accounting implementation.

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
