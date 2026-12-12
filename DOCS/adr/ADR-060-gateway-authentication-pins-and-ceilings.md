---
title: "ADR-060: Gateway authentication, approved connections, signed pins and runtime settings"
date: 2026-12-08
type: adr
status: accepted
related:
  - "[Spec 022: tool-capable inference gateway](/specs/022-tool-capable-gateway/spec.md)"
  - "[Feasibility results](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md)"
---

# Gateway authentication, approved connections, signed pins and runtime settings

Accepted by the owner at revision 550a2da (2026-12-08); the interface is agreed
with the runtime side. Implementation proceeds slice by slice under #516, and
only slice 1 is authorized.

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
- A generated token is written, as the file `caller-token`, to a dedicated
  directory holding nothing else, on a volume the packaged runtime mounts
  read-only. The admin secret and keys stay in `/runtime/gateway/`, which the
  runtime never mounts.
- Both credentials are compared in constant time and registered, with the
  signing key, for log, error and capture redaction. If none can be read the
  routes are refused.

### Approved connections

- The gateway keeps an installation-wide list of approvals. Each names an
  existing registry alias, registry endpoint or provider prefix, with the
  provider and a keyed fingerprint of the address it had when approved. It
  holds no readable address, credential or model list, so it is a filter over
  the registry, not a second one.
- A name given a new provider or address is not approved until approved again.
- Each approval carries an identifier that a pin records, so withdrawing and
  approving again does not revive earlier pins.
- Access is denied by default. The one exception is written into the policy at
  first start: the standard local Ollama server, recognised by provider and
  resolved address (loopback or `host.docker.internal`, port 11434), without
  Ollama cloud models. It can be withdrawn. Hosted providers and other
  addresses need explicit approval.
- Approval is checked at pin issue and on every call, so withdrawing it stops
  running work on that connection without per-pin state.

### Signed, self-contained pins

- HMAC-SHA256 over a versioned JSON payload, using the standard library. Signed,
  not encrypted: the holder can read it. It holds no credential and no readable
  address. It is at most 4,096 bytes serialized, because the runtime passes it
  to its worker in a small request file.
- It records the connection name and kind (alias, endpoint or provider), the
  resolved model route, fixed settings, per-call bounds, price if requested and
  expiry.
- The **model route is fixed in the pin**. Repointing an alias to another model
  does not change an existing pin.
- A keyed fingerprint, under a second key that revocation does not replace,
  covers the provider, address without user or password, API version if any,
  header names, and every header value except explicitly classified
  credentials: the standard authorization and API key headers, and headers the
  registry entry lists as `credential_headers`. Only classified credentials may
  rotate.
- The request is sent to the address that was fingerprinted.
- Lifetime is `run_seconds` plus a fixed 60 seconds. `run_seconds` is the
  investigation's wall time plus 15 seconds. The run-duration ceiling is a
  setting: 315 seconds now, at most 3,615 later for the eventual 3,600-second
  investigation limit. No renewal.
- Revocation replaces the signing key (all pins) or withdraws an approval (one
  connection).

### One interface, provider translation behind it

- Every route is a Foundry-owned direct HTTP adapter on the gateway's own
  transport: the OpenAI-compatible dialect (`openai`, `nvidia_nim`, `groq`,
  `openrouter`), Anthropic Messages and native Ollama. The model library is not
  used on the gateway's completion path. (Reconciled 2026-12-11 with the
  architecture accepted in slice 2 and recorded in the specification; this
  corrects the earlier wording that routed five providers through the library
  and is not a new decision.)
- A route can change dialect without changing the interface or adding a
  registry.
- Ask's provider implementation is not modified.

### One owned transport per call, and no other traffic

- Each call gets its own HTTP client with a transport that sends one request and
  refuses a second. It keeps the raw reply and records whether the request was
  certainly not sent, possibly sent or answered. Redirects are not followed.
- Usage and finish reason come from that raw reply. Usage is `provider` only
  when both totals are known. Finish reasons are normalised to a closed set,
  with truncation taking precedence over tool calls and the original kept.
- The gateway builds every provider request itself, so no library makes
  requests beside the one attempt: no model-detail lookup, no price fetch, no
  ambient `OLLAMA_API_KEY`, no URL fetch for content parts.
  - Message content is text only.
- No process-wide library setting is changed, because that would change Ask
  (#523).
- A call's timeout is a deadline for the whole attempt. A call may lower it and
  the output bound below the pinned maximums, never raise them.
- Tests refuse every connection outside their mocks.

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
- A default installation can investigate with local Ollama without an admin
  step. Anything else needs one approval, including a remote Ollama.
- Automatic approval trusts the operator's local Ollama. The cloud-model
  exclusion goes by name, so a renamed cloud model, or other forwarding by
  Ollama, is not detected.
- An approved remote server reached by IP address needs approval again when the
  address changes. A stable host name avoids this.
- Ask may still make the library's Ollama side request (unverified, #522).
- The caller token allows any model on an approved endpoint or provider prefix.
  There is no per-model allow list.
- Pins can be replayed until they expire; per-call bounds are the only limit the
  gateway applies.
- The runtime may repeat a pin request once after a 401 and a token re-read.
  Inference is never retried after an authentication or pin error.
- This does not restrict anyone else's spending: `/generate` stays
  unauthenticated and ports stay published (#519).
- The gateway adds no TLS. V1 supports a runtime on the same Compose network or
  host.
- On a bind-mounted directory, file permissions follow the host.
- A custom header that carries a rotating credential must be listed in
  `credential_headers`, or rotating it ends running pins.
- An owned transport does not apply proxy environment variables. This is
  expected HTTP library behaviour and has not been tested.
- The HTTP client library's own behavior (redirects, retries, tracing hooks) is
  pinned by tests; CI runs them, so an upgrade that changes one shows there.
- Every provider request and reply mapping is Foundry code to maintain.
- The checks run inside the process. They cannot see networking by native code,
  and Foundry provides no network egress rules.
- Support starts with the six routes tested offline. That is not live
  compatibility or a judgement of any model.

## Rejected

- **Stored pins or sessions**: gives the gateway run state.
- **Reusing the admin secret for callers**: lets a runtime widen its own access.
- **Approving individual models**: a capability database by another name.
- **Calling any provider through the model library**: side requests the gateway
  cannot control (shown first for Ollama).
- **Ollama's OpenAI-compatible API**: cannot set the context window.
- **Treating unlisted header values as credentials**: a routing change would
  pass unnoticed.
- **Relying on library retry settings**: one route retried with both set to
  zero, and five tried again after a refused connection.
- **The model library's price table**: not an administrator's statement of what
  this installation is charged.
- **A new token library**: the standard library is enough for one signer that
  is also the only verifier.
