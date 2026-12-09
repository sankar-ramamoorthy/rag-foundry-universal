# Plan: tool-capable inference gateway

Implements [spec.md](spec.md) under #516, one slice at a time. Each slice is
test-first, mergeable on its own and needs the owner's authorization before it
starts. **Slice 1 is authorized; the others are not.**

## Slices

| Slice | Content | Status |
| --- | --- | --- |
| 1 | Control plane: credentials, approvals, ceilings, signed pins, limits, admin routes, errors ([slice-1-control-plane.md](slice-1-control-plane.md)) | Authorized |
| 2 | Completion route, owned transport, OpenAI-compatible route, usage and finish reason | Not authorized |
| 3 | `nvidia_nim`, `groq`, `openrouter`, `anthropic` routes | Not authorized |
| 4 | Native Ollama adapter | Not authorized |
| 5 | Declared prices and money limits | Not authorized |
| 6 | Capture, privacy checks, cancellation | Not authorized |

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
