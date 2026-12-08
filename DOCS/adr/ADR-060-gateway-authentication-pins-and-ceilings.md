---
title: "ADR-060: Gateway authentication, signed model pins and runtime ceilings"
date: 2026-12-08
type: adr
status: proposed
related:
  - "[Spec 022: tool-capable inference gateway](/specs/022-tool-capable-gateway/spec.md)"
---

# Gateway authentication, signed model pins and runtime ceilings

Proposed. Nothing here is implemented (#516).

## Context

An external runtime needs to call a configured model with tools, over several
turns, with the same model and bounds throughout. `llm_service` has no caller
authentication on `/generate`. Its admin routes use one shared secret,
`LLM_ADMIN_SECRET`, and are disabled when it is unset. Runtime state is already
kept as files in the `/runtime` volume (`model_policy.py`).

The runtime owns cumulative budgets and investigation state. The gateway owns
per-call enforcement and must not keep either.

## Decision

### Two credentials

- **Caller token** for the pin, completion and limits routes, sent as a bearer
  token. Taken from `LLM_GATEWAY_TOKEN`, otherwise generated into
  `/runtime/gateway/`.
- **Admin secret** for settings and revocation, sent as `X-Admin-Secret`. Taken
  from `LLM_ADMIN_SECRET`, otherwise generated into `/runtime/gateway/`. The
  generated one opens gateway admin routes only; the existing policy routes are
  unchanged.
- The caller token never grants admin access, so a runtime cannot raise its own
  ceilings.
- Both are compared in constant time. If neither a supplied nor a generated
  value can be read, the routes are refused.
- Both, and the signing key, are registered for log, error and capture
  redaction.

### Signed, self-contained pins

- HMAC-SHA256 over a versioned JSON payload, using the standard library. The key
  is generated into `/runtime/gateway/`.
- Signed, not encrypted: the holder can read it. It holds no credential and no
  readable address.
- It records the connection name and whether that is an alias or an endpoint,
  the resolved model route, fixed settings, per-call bounds, the price if
  declared, and an expiry.
- The **model route is fixed in the pin**. Repointing an alias to another model
  does not change a running pin.
- A keyed fingerprint covers the provider, the address without any user or
  password, and the header names. If it no longer matches, the call is refused
  before anything is sent. A rotated credential keeps matching.
- Revocation replaces the key and so revokes **all** pins. Revoking one pin
  would need stored state.

### Runtime ceilings and prices

- One file, `/runtime/gateway/settings.json`, written atomically under a file
  lock as the model policy is.
- It holds ceilings for output tokens, timeout, context window and request size,
  and any declared prices. Built-in ceilings apply while the file is absent.
- A file that exists but cannot be read **refuses new pins**. Falling back to
  built-in values could loosen a limit the administrator had tightened.
- Changes need no restart and apply to new pins. To force a lower ceiling onto
  running work, revoke.

## Consequences

- No per-run storage or database. Any worker on the same volume can check a pin.
- The caller token allows use of **any** model the resolver accepts, and so of
  every configured provider credential. There is no per-model allow list.
- This does not restrict spending by others: `/generate` stays unauthenticated.
- The gateway adds no TLS, and Compose publishes port 8003 on all host
  interfaces. V1 supports a runtime on the same Compose network or host.
- On a bind-mounted `/runtime`, file permissions follow the host. Anyone who can
  read the directory can read the token, secret and key.
- A changed header **value** that reroutes a request is not detected.
- Without a declared price a model cannot be used under a money limit.

## Rejected

- **Stored pins or sessions**: gives the gateway run state.
- **Reusing the admin secret for callers**: lets a runtime change its ceilings.
- **The model library's price table**: its accuracy for self-hosted and
  OpenAI-compatible connections is not established.
- **A new token library**: the standard library is enough for one signer that
  is also the only verifier.
