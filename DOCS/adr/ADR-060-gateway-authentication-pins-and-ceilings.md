---
title: "ADR-060: Gateway authentication, approved connections, signed pins and runtime settings"
date: 2026-12-08
type: adr
status: proposed
related:
  - "[Spec 022: tool-capable inference gateway](/specs/022-tool-capable-gateway/spec.md)"
  - "[Feasibility results](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md)"
---

# Gateway authentication, approved connections, signed pins and runtime settings

Proposed. Nothing here is implemented (#516).

## Context

An external runtime needs to call a configured model with tools, over several
turns, with the same model and bounds throughout. `llm_service` has no caller
authentication on `/generate`. Its admin routes use one shared secret,
`LLM_ADMIN_SECRET`, and are disabled when it is unset. Connections and
credentials are defined by the model registry (`models.yaml` plus the runtime
alias policy). Runtime state is already kept as files in the `/runtime` volume.

The runtime owns cumulative budgets and investigation state. The gateway owns
per-call enforcement and must not keep either.

## Decision

### Two credentials

- **Caller token** for the pin, completion and limits routes, sent as a bearer
  token. Taken from `LLM_GATEWAY_TOKEN`, otherwise generated.
- **Admin secret** for settings and revocation, sent as `X-Admin-Secret`. Taken
  from `LLM_ADMIN_SECRET`, otherwise generated. A generated one opens gateway
  admin routes only; the existing policy routes are unchanged.
- The caller token never grants admin access, so a runtime cannot approve a
  connection or raise a ceiling.
- A generated token is written to a dedicated directory holding nothing else,
  on a volume the packaged runtime mounts read-only. The admin secret and keys
  stay in `/runtime/gateway/`, which the runtime never mounts.
- Both credentials are compared in constant time and registered, with the
  signing key, for log, error and capture redaction. If none can be read the
  routes are refused.

### Approved connections

- The gateway keeps an installation-wide list of approvals. Each names an
  existing registry alias, registry endpoint or provider prefix, with the
  provider it had when approved. It holds no address, credential or model list,
  so it is a filter over the registry, not a second one.
- A new installation approves nothing.
- Approval is checked at pin issue and on every call, so withdrawing it stops
  running work on that connection without per-pin state.

### Signed, self-contained pins

- HMAC-SHA256 over a versioned JSON payload, using the standard library. Signed,
  not encrypted: the holder can read it. It holds no credential and no readable
  address.
- It records the connection name and kind (alias, endpoint or provider), the
  resolved model route, fixed settings, per-call bounds, price if requested and
  expiry.
- The **model route is fixed in the pin**. Repointing an alias to another model
  does not change an existing pin.
- A keyed fingerprint, under a second key that revocation does not replace,
  covers the provider, address without user or password, API version if any,
  header names, and the values of headers the registry entry lists as
  `routing_headers`. Other header values and keys are credentials and may
  rotate.
- The address that was fingerprinted is passed to the library explicitly.
- Lifetime is the admitted run duration plus a bounded margin. No renewal.
- Revocation replaces the signing key (all pins) or withdraws an approval (one
  connection).

### One owned transport per call

- Each call gets its own HTTP client with a transport that sends one request and
  refuses a second. It keeps the raw reply and records whether the request was
  certainly not sent, possibly sent or answered.
- Usage and finish reason come from that raw reply.

### Runtime settings

- One file, `/runtime/gateway/settings.json`, written atomically under a file
  lock as the model policy is. It holds approvals, ceilings and declared prices.
- Built-in ceilings apply while the file is absent. A file that exists but
  cannot be read **refuses new pins and calls**: approvals cannot be known, and
  falling back could loosen a limit.
- Changes need no restart. Ceiling and price changes apply to new pins.
  Approval changes apply at once.

## Consequences

- No per-run storage or database. Any worker on the same volume can check a pin.
- Before the first investigation an administrator must approve a connection.
- The caller token allows any model on an approved endpoint or provider prefix.
  There is no per-model allow list.
- Pins can be replayed until they expire; per-call bounds are the only limit the
  gateway applies.
- This does not restrict anyone else's spending: `/generate` stays
  unauthenticated and ports stay published (#519).
- The gateway adds no TLS. V1 supports a runtime on the same Compose network or
  host.
- On a bind-mounted directory, file permissions follow the host.
- A header that reroutes requests but is not listed in `routing_headers` can
  change without invalidating a pin.
- An owned transport does not apply proxy environment variables. This is
  expected HTTP library behaviour and has not been tested.
- The design depends on library internals that the feasibility tests pin. An
  upgrade must rerun them.

## Rejected

- **Stored pins or sessions**: gives the gateway run state.
- **Reusing the admin secret for callers**: lets a runtime widen its own access.
- **Approving individual models**: a capability database by another name.
- **Relying on library retry settings**: one route retried with both set to
  zero, and five tried again after a refused connection.
- **The model library's price table**: not an administrator's statement of what
  this installation is charged.
- **A new token library**: the standard library is enough for one signer that
  is also the only verifier.
