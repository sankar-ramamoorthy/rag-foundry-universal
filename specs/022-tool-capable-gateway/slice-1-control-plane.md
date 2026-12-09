# Slice 1: gateway control plane, no provider calls

**Status: delivered.** Accepted by the owner at commit 05341a3 after two source
reviews, and merged with PR #517. Evidence:
[the verification record](/DOCS/test_results/2026-12-08-516-slice-1-verification.md).

Part of #516, spec 022. **Authorized by the owner (2026-12-08), for this slice
only.** Slice 2 and later need their own authorization. Plan and tasks:
[plan.md](plan.md), [tasks.md](tasks.md).

## Why this slice first

It contains every security decision (credentials, approvals, signed pins,
ceilings) and no provider traffic. It can be verified entirely with files and
synthetic values, with no network, and it touches nothing Ask uses. The runtime
side can read its pin and limits replies before its adapter exists.

## Scope

New code only, in a new `llm_service/src/gateway/` package and its routes.

- The caller token and admin secret (FR-001), and the generated token file
  (FR-002, FR-047).
- The settings file under `/runtime/gateway/`, written atomically under a lock;
  an unreadable file refuses new pins (ADR-060). It holds approvals and ceilings.
- Approved connections (FR-025 to FR-027, FR-045): deny by default, the built-in
  approval for the standard local Ollama, address binding, withdrawal that
  survives a restart.
- `POST /v1/gateway/pins` (FR-003 to FR-007, FR-028, FR-029, FR-049): resolve a
  model through the existing resolver, check approval and ceilings, fingerprint
  the connection, issue a signed pin that expires `run_seconds` plus 60 seconds
  later.
- `GET /v1/gateway/limits` (FR-052).
- `PUT /v1/gateway/admin/settings` for approvals and ceilings, and
  `POST /v1/gateway/admin/revoke` (FR-007, FR-019, FR-020).
- The error envelope and every code that these routes can return (FR-050 and
  FR-051 for the fields they use).
- Pin verification as an internal function (signature, expiry, approval,
  fingerprint: FR-004), so the next slice only has to call it.
- Redaction of the token, admin secret, signing key and pin in logs and errors
  (FR-021, FR-022).

## Not in this slice

The completion route and its transport, any provider adapter, the Ollama native
adapter, prices, capture, tool and continuation handling. Reasoning and context
window are validated at pin issue; nothing is sent anywhere.

## Acceptance criteria

All with temporary directories and synthetic values. Tests run under the
offline guard from the feasibility tests, so any connection is a failure.

1. Spec acceptance 1: no token, a wrong token and an unconfigured token are
   refused; the caller token is refused on the admin routes.
2. Acceptance 2: the standard local Ollama can be pinned on a new installation;
   a hosted connection, a remote Ollama and an Ollama cloud model cannot;
   withdrawal survives a restart; an approved name given a new address is
   refused.
3. Acceptance 3 for the pin itself: a changed address or non-credential header
   changes the fingerprint; a rotated credential does not; a repointed alias
   leaves an issued pin on its model; the pin holds no credential and no readable
   address (checked with synthetic markers).
4. Acceptance 4, 9, 15, 16: expiry, revocation, ceilings applying to new pins
   only, the 4,096-byte worst case (price fields join it in slice 5),
   `over_ceiling` fields and limits, and the 315 and 3,615 second run ceilings.
5. Acceptance 17: the token file's name, content, atomic replacement and absence
   when the operator supplies a token; `reasoning` accepts `default` and `off`,
   and `off` is refused outside Ollama.
6. Acceptance 19: the limits reply lists each approved connection's kind and the
   ceilings and margin.
7. Acceptance 11 for this slice: synthetic token, admin secret, signing key and
   pin appear in no log and no error reply.
8. Acceptance 12: the existing model service tests pass unchanged, and
   `/generate` sends the same provider request as before.
9. A settings file that exists but cannot be read refuses new pins and does not
   open anything.

## Dependencies

- Owner acceptance of spec 022 and ADR-060, and authorization of #516.
- The existing resolver, `models.yaml` and the `/runtime` volume. Nothing new
  is installed.
- The local `pyright` hook (#520) checks the whole project, which already has
  errors. The owner allowed skipping it for #516 commits only, on condition
  that Pyright is run first and the new and modified code adds no diagnostics.
  The exception ends when #516 closes or #520 sets the policy.
- No dependency on the runtime side: its adapter is a later, separate piece of
  work. Nothing here is deployed or run against a live provider.

## Later slices, in order

2. The completion route, owned transport and the OpenAI-compatible route, with
   usage, finish reason, the one-attempt guarantee and attempt states.
3. The remaining library routes: `nvidia_nim`, `groq`, `openrouter`, `anthropic`.
4. The native Ollama adapter, the first code to talk to Ollama directly.
5. Declared prices and money limits.
6. Capture, privacy checks and cancellation.
