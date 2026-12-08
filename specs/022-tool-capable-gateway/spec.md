# Tool-capable inference gateway

**Feature Branch**: `022-tool-capable-gateway`

**Created**: 2026-12-08

**Status**: Draft. Not authorized for implementation.

**Tracking Issue**: #516

**Roadmap Context**: Phase 6, workstream A. Builds on spec 021 (model
selection and settings), #344 (provider capture) and #505 (log privacy).

An external investigation runtime needs to call a model with tools. Today
`llm_service` offers only `/generate`, which takes a question and context,
retries and falls back, and cannot carry tool calls. This adds one narrow
route to approved models that Foundry is already configured with.

Foundry supplies model connectivity. It does not run the investigation, execute
tools or keep run state (#207 is unchanged).

## Boundaries

- **The calling runtime owns every cumulative budget**: tokens, money and
  per-investigation accounting.
- **The gateway owns per-call enforcement** and gives the caller what it needs
  to enforce its budgets: bounds and price before a call, usage after it.
- The gateway keeps no investigation state, no running totals and no agent loop.
- `/generate`, summarization and Ask keep their behaviour.
- No second provider registry and no capability database: connections, aliases
  and credentials come from the existing resolver and `models.yaml`.
- No per-model registration or qualification.
- No identity management: one caller credential and one admin credential.

## Interface

| Route | Purpose |
| --- | --- |
| `POST /v1/gateway/pins` | Resolve a model and settings once, return a signed pin |
| `POST /v1/chat/completions` | One model turn under a pin |
| `GET /v1/gateway/limits` | Ceilings, defaults and approved connection names |
| `PUT /v1/gateway/admin/settings` | Change approvals, ceilings and prices (admin) |
| `POST /v1/gateway/admin/revoke` | Revoke every outstanding pin (admin) |

Request and reply follow the OpenAI chat-completions shape, with the pin in a
header and a `foundry` object in replies and errors. No streaming. Exact field
names are fixed with the interface agreement.

## Requirements

### Access

- **FR-001**: The pin, completion and limits routes require a bearer token; the
  admin routes require a separate admin secret, and the token does not open
  them. Both are compared in constant time. Without one configured its routes
  are disabled, never open.
- **FR-002**: Nobody edits `.env` to connect the runtime. If no token is
  supplied, the service creates one in a directory that holds nothing else. The
  packaged runtime mounts that directory read-only, reads the token from it and
  reads it again after a 401. The signing key and admin secret are not there.

### Approved connections

- **FR-025**: The gateway uses only connections an administrator has approved
  for it. Approval applies to the whole installation and names something the
  existing resolver already knows: an alias, an endpoint (any model on it) or a
  provider prefix (`provider/model` strings, which use that provider's
  environment credential).
- **FR-026**: Nothing is approved on a new installation. An approval records the
  provider, so an alias repointed to another provider needs approval again for
  new pins.
- **FR-027**: Approval is checked when a pin is issued and on every call.
  Withdrawing it is a security revocation and stops existing pins.

### Model pin

- **FR-003**: A pin is signed and self-contained. It holds the connection name,
  a keyed fingerprint (FR-028), the resolved model route and kind, the fixed
  settings (temperature, top_p, seed, reasoning, context window), the per-call
  bounds and ceilings in force, the price if money will be enforced, and an
  expiry. It holds no credential and no readable address.
- **FR-004**: Before any provider call the gateway checks signature, expiry,
  approval and fingerprint. A failure sends nothing.
- **FR-005**: Credentials are looked up by connection name at call time, so
  rotating a key or credential header does not break a run.
- **FR-006**: A request cannot change the model or a fixed setting, or exceed a
  pinned bound. Repointing an alias to another model does not change an
  existing pin.
- **FR-028**: The fingerprint covers the provider, the address without any user
  or password, an API version if configured, and header names. Header values
  count as credentials unless the registry entry lists the header under
  `routing_headers`; listed values are fingerprinted. The gateway passes the
  fingerprinted address to the library explicitly. Account selectors taken from
  environment variables, such as an organization, are not covered.
- **FR-029**: The pin request states the run's admitted duration. The pin lives
  that long plus a margin (default 5 minutes, at most 15). A duration over the
  gateway's ceiling is refused, not shortened. There is no renewal. Expiry is
  checked when a call starts.
- **FR-007**: Revocation is either of every pin, by replacing the signing key,
  or of a connection, by withdrawing approval. One pin cannot be revoked alone.
  Calls already in flight are not interrupted.
- **FR-030**: Pins are not single-use. Whoever holds a pin and the caller token
  can repeat calls until expiry, and the gateway neither detects nor counts it.
  A pin without the token is useless.

### One call, at most one attempt

- **FR-008**: Each accepted request makes **at most one** provider attempt: no
  retry, redirect or fallback model, with capture off or on. The gateway
  enforces this in an HTTP transport it owns; library retry settings alone do
  not (see the feasibility results).
- **FR-009**: Every reply and error states `provider_attempt`:

  | Value | Meaning |
  | --- | --- |
  | `not_sent` | Certainly not sent: refused by the gateway, cancelled before transmission, or no connection established |
  | `response_received` | A provider status came back. This says nothing about billing |
  | `possibly_sent` | Anything else, including a timeout or a dropped connection |

  A caller that gets no gateway reply treats the call as `possibly_sent`.
- **FR-010**: If the caller disconnects, the gateway closes the provider
  connection. The provider may still finish and bill.

### Tools, JSON and model controls

- **FR-011**: Tool definitions, tool choice, tool calls and tool results pass
  through natively. Arguments are returned as the provider sent them, not
  repaired. Foundry never executes a tool.
- **FR-012**: Tool calls are never emulated in the prompt. Ollama uses its chat
  route; the generate route is never given tools, because the library then
  changes process-wide state that would affect Ask.
- **FR-013**: JSON object response mode is supported where the connection kind
  has it and rejected with a 422 where it does not. JSON schema mode is not in
  V1.
- **FR-014**: Context window applies to Ollama only. Reasoning values follow the
  connection kind, as in spec 021. An unsupported field or value is a 422
  naming it, before any provider call. Nothing is silently dropped.

### Provider continuation data

- **FR-031**: Some providers return data that must accompany the next turn. The
  reply carries it in `foundry.continuation`, outside the answer content. The
  caller returns it unchanged with that assistant message, under the same pin.
- **FR-032**: It is opaque. It is not logged or put in error replies, the
  gateway stores none of it, and it is captured only by opt-in capture. It
  counts toward request size. The caller keeps it out of answers and findings.

### Truthful results

- **FR-015**: Usage and finish reason are read from the provider's raw reply,
  never from the model library's normalised reply. Usage is labelled
  `provider`, `estimated` or `unknown`. A missing count is `unknown`, never
  zero.
- **FR-016**: A truncated reply is reported as truncated even when it contains
  tool calls. A missing finish reason is `unknown`.
- **FR-033**: `input_tokens` counts all billed input, including cache reads and
  writes, and `output_tokens` all billed output, including reasoning. Where a
  provider reports these separately the gateway adds them and also reports the
  parts. If the total cannot be established, usage is `unknown`.
- **FR-017**: The reply names the model and connection that served it
  (constitution IV).

### Ceilings

- **FR-018**: The gateway has its own ceilings for output tokens, timeout,
  context window, request size and run duration, separate from Ask's.
- **FR-019**: They are changed at run time through the admin route and persist,
  with no `.env` edit or restart.
- **FR-020**: A change applies to pins issued afterwards. An existing pin keeps
  its model and ceilings; revocation (FR-007) is the exception.

### Price

- **FR-034**: Only an administrator-declared price counts. The model library's
  price table is never consulted. A declaration is for one connection and model
  route and gives: an input rate and an output rate, as decimals per 1,000,000
  tokens; one ISO 4217 currency; the date declared; and a valid-until date.
- **FR-035**: A model without a declaration is fully usable when no money
  ceiling is requested.
- **FR-036**: A pin request that will enforce money names its currency. The pin
  is refused, with nothing sent, if there is no declaration, the currency
  differs (there is no conversion) or the declaration ends before the pin
  would.
- **FR-037**: The pin reply states rates, currency, validity and the output
  bound before any call. They are fixed in the pin.
- **FR-038**: The two rates must be upper bounds. The input rate is the highest
  input rate, including cache writes; no cache discount is applied. The output
  rate covers reasoning tokens.
- **FR-039**: Other charges are not modelled: per-request fees, provider-side
  tools or search, images or audio, long-context or priority tiers, minimums
  and taxes. If the rates cannot bound what a connection bills, or reasoning is
  billed beyond the output bound, no price should be declared.

**Limits of money enforcement.** A declared price does not guarantee against
overshoot. Input size is the caller's estimate before a call; usage can be
unknown; a failed or cancelled call may still be billed; a declaration can be
wrong or out of date; and a caller enforcing between calls can pass its ceiling
by the cost of one call.

### Privacy and capture

- **FR-021**: Logs carry the model, a pin identifier, status and sizes. No
  messages, tool arguments, tool results, replies, continuation data, token,
  admin secret or pin.
- **FR-022**: Error replies have configured credentials removed, within the
  limits recorded in #511.
- **FR-023**: Capture is off unless requested, uses the existing storage,
  bounds and redaction, and additionally records tool definitions, tool calls,
  the raw finish reason and the usage source. It never stores the token or pin.

### Ask protection

- **FR-024**: The existing model service tests pass unchanged. A test shows
  `/generate` sends the same provider request before and after a gateway tool
  call in the same process.

## Acceptance

All against a mock provider; no live inference.

1. No token, wrong token and unconfigured token are all refused. The caller
   token is refused on the admin routes.
2. An unapproved connection cannot be pinned. Withdrawing approval stops an
   existing pin with no provider request.
3. Repointing a connection's address or routing header refuses its pins with no
   provider request. Rotating its credential does not. Repointing an alias to
   another model leaves a pin on the old model.
4. An expired pin, a revoked pin and a too-long run duration are refused.
5. For success, 429, 500, redirect, timeout, hang-up, refused connection and
   cancellation, with capture off and on, the mock receives at most one request
   and `provider_attempt` is correct.
6. A two-turn tool exchange with continuation data round-trips on an
   OpenAI-compatible, an Anthropic and an Ollama mock.
7. Replies without usage or finish reason are reported `unknown`; a truncated
   tool call is reported truncated; cached and reasoning tokens are counted.
8. Each unsupported control is a 422 with no provider request.
9. Lowering a ceiling affects new pins and not existing ones.
10. Each refusal in FR-036 sends nothing. A later price change does not alter
    an issued pin.
11. Synthetic credentials and content markers appear in no log or error reply.
12. FR-024.

## Feasibility

[Offline results, 2026-12-08](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md):
FR-008, FR-009, FR-015 and FR-016 are achievable on `openai`, `nvidia_nim`,
`groq`, `openrouter`, `anthropic` and `ollama_chat` routes with a gateway-owned
transport. A provider outside that list is refused until it has the same tests.
The results list what still needs live verification.

## Before implementation

- The interface agreement is final.
- This specification and
  [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md) are
  accepted.
- The owner authorizes #516.

## Out of scope

The investigation adapter and run lifecycle, React controls, packaging beyond
FR-002, runtime connection or credential management (#493), cumulative token or
money enforcement, streaming, JSON schema mode, pin renewal. Authentication and
port exposure of the existing routes (#519).
