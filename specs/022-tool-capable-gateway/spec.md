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
route to the models Foundry is already configured with.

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
- No per-model registration or qualification. A model the resolver accepts can
  be pinned.

## Interface

| Route | Purpose |
| --- | --- |
| `POST /v1/gateway/pins` | Resolve a model and settings once, return a signed pin |
| `POST /v1/chat/completions` | One model turn under a pin |
| `GET /v1/gateway/limits` | Current gateway defaults and ceilings |
| `PUT /v1/gateway/admin/settings` | Change ceilings and declared prices (admin) |
| `POST /v1/gateway/admin/revoke` | Revoke every outstanding pin (admin) |

Request and reply follow the OpenAI chat-completions shape, with the pin in a
header and a `foundry` object in the reply. Exact field names are fixed with
the interface agreement.

## Requirements

### Access

- **FR-001**: The pin, completion and limits routes require a bearer token; the
  admin routes require a separate admin secret, and the token does not open
  them. Both are compared in constant time. Without one configured its routes
  are disabled, never open.
- **FR-002**: An operator never has to write the token by hand: if none is
  supplied, the service creates one in its runtime volume, owner-readable.

### Model pin

- **FR-003**: A pin is signed and self-contained. It holds the connection name,
  a keyed fingerprint of its provider, address and header names, the model
  route and kind, the fixed settings (temperature, top_p, seed, reasoning,
  context window), the upper bounds for output tokens and timeout, the ceilings
  in force, the price if one is known, and an expiry. It holds no credential
  and no readable address.
- **FR-004**: Before any provider call the gateway checks the signature, the
  expiry and the fingerprint. If the connection was repointed or removed, the
  call is refused and nothing is sent.
- **FR-005**: The credential is looked up by connection name at call time, so
  rotating it does not break a run.
- **FR-006**: A request cannot change the model or a fixed setting, or exceed a
  pinned bound.
- **FR-007**: The signing key is created and kept in the runtime volume.
  Replacing it revokes every outstanding pin.

### One call, one attempt

- **FR-008**: Each accepted request makes exactly one provider attempt: no
  retry in Foundry or in a provider library, and no fallback model. This holds
  with capture on. The existing backoff helper and fallback chain are not used.
- **FR-009**: Every reply and error says whether the provider was called, so
  the caller can account for possible billing.
- **FR-010**: If the caller disconnects, the provider request is cancelled
  where the transport allows. The provider may still bill.

### Tools, JSON and model controls

- **FR-011**: Tool definitions, tool choice, tool calls and tool results pass
  through natively. Arguments are returned as received, not repaired. Foundry
  never executes a tool.
- **FR-012**: Tool calls are never emulated in the prompt. Ollama uses its chat
  route; the generate route is never given tools, because the library then
  changes process-wide state that would affect Ask.
- **FR-013**: JSON response mode is supported where the connection kind has it
  and rejected with a 422 where it does not.
- **FR-014**: Context window applies to Ollama only. Reasoning values follow
  the connection kind, as in spec 021. An unsupported field or value is a 422
  naming it, before any provider call. Nothing is silently dropped.

### Truthful results

- **FR-015**: Usage is read from the provider's own reply and labelled
  `provider`, `estimated` or `unknown`. A missing count is `unknown`, never
  zero and never a library estimate presented as the provider's.
- **FR-016**: The finish reason is the provider's. A truncated reply is reported
  as truncated even when it contains tool calls; a missing reason is `unknown`.
- **FR-017**: The reply names the model and connection that served it
  (constitution IV).

### Ceilings

- **FR-018**: The gateway has its own ceilings for output tokens, timeout,
  context window and request size, separate from Ask's.
- **FR-019**: They are changed at run time through an authenticated admin route
  and persist in the runtime volume, with no `.env` edit or restart.
- **FR-020**: A change applies to pins issued afterwards. A run keeps the
  bounds in its pin; revocation (FR-007) is the exception.

### Price

- **FR-025**: A price is reliable only when the administrator has declared it
  for that connection and model: input and output rates that are upper bounds
  for everything the provider bills, a currency and a date. A model library's
  price table is not used. No price is required to use a model.
- **FR-026**: A pin request says whether money will be enforced. If it will and
  there is no declared price, the pin is refused and nothing is sent.
- **FR-027**: The pin reply states the rates and the output-token bound before
  any call. They are fixed in the pin. The caller estimates its own input size.

### Privacy and capture

- **FR-021**: Logs carry the model, a pin identifier, status and sizes. No
  messages, tool arguments, tool results, replies, token, admin secret or pin.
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
2. Repointing a connection refuses its pins with no provider request; rotating
   its credential does not.
3. For success, 429, 500, timeout and disconnect, with capture off and on, the
   mock receives exactly one request.
4. A two-turn tool exchange round-trips on an OpenAI-compatible and an Ollama
   mock, arguments byte for byte.
5. Replies without usage or finish reason are reported `unknown`; a truncated
   tool call is reported truncated.
6. Each unsupported control is a 422 with no provider request.
7. Lowering a ceiling affects new pins and not existing ones.
8. Synthetic credentials and content markers appear in no log or error reply.
9. FR-024.
10. A pin that will enforce money is refused without a declared price, with no
    provider request. With one, the pin reply states the rates, and a later
    price change does not alter that pin.

## Open points for the interface agreement

| # | Question | Proposal |
| --- | --- | --- |
| 1 | Pin lifetime and renewal | Longer than the longest allowed run; no renewal in V1 |
| 2 | Streaming | Not in V1 |
| 3 | JSON object only, or JSON schema | Object only |
| 4 | Some providers need reasoning blocks returned with tool results | Pass them through opaquely; unverified |
| 5 | How the runtime receives the token | Packaging decision, without hand-editing `.env` |

## Before implementation

- The interface agreement is final and the owner authorizes #516.
- [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)
  (authentication, signed pins, runtime ceilings) is accepted.
- The feasibility test below passes (FR-015, FR-016). A route that fails is
  reported before another path is chosen.

### Feasibility test: reading the provider's own reply

One offline test file with `llm_service`'s locked dependencies, a stub provider
on the loopback address and synthetic credentials. No gateway route, token or
pin is built. Today the raw reply is recorded for Ollama routes only.

Routes: `ollama_chat/`, `openai/` (with a custom address), `anthropic/`,
`groq/`, `openrouter/`, `nvidia_nim/`. Each gets three stub replies:

| Stub reply | Must show |
| --- | --- |
| Truncated tool call, with usage and finish reason | Both are read from that call's raw body, as sent |
| No usage, no finish reason | Both stay absent. What the library reports instead is recorded |
| HTTP 500 | The stub receives exactly one request |

It also runs two overlapping calls and shows neither reads the other's body, and
that no process-wide client or setting is left changed.

## Out of scope

The investigation adapter and run lifecycle, React controls, packaging,
runtime connection or credential management (#493), cumulative token or money
enforcement, streaming. Authentication for the existing unauthenticated
routes.
