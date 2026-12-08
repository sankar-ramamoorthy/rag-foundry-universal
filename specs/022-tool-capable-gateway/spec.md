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
header and a `foundry` object in replies and errors. No streaming. The
[proposed names](#proposed-names-and-errors-not-yet-agreed) below are not final
until the interface agreement.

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
- **FR-026**: Access is denied by default. The installation policy carries one
  approval from first start, for the standard local Ollama server: a registry
  entry whose provider is Ollama and whose resolved address is
  `host.docker.internal`, `localhost`, `127.0.0.1` or `::1`, on port 11434. It
  needs no admin step, shows in the settings and can be withdrawn, and a
  withdrawal survives restarts. It does not cover Ollama cloud models (a tag of
  `cloud` or ending `-cloud`). Hosted providers and every other address,
  including a remote Ollama, need explicit approval. An approval records the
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
  rotating one does not break a run. Only these are credentials: the
  connection's API key, a user or password in its address, the `Authorization`,
  `Proxy-Authorization`, `x-api-key` and `api-key` headers, and headers the
  registry entry lists under `credential_headers`.
- **FR-006**: A request cannot change the model or a fixed setting, or exceed a
  pinned bound. Repointing an alias to another model does not change an
  existing pin.
- **FR-028**: The fingerprint covers the provider, the address without any user
  or password, an API version if configured, every header name, and the value of
  every header that is not a credential under FR-005. An unclassified header is
  therefore never treated as rotatable. The gateway sends to the fingerprinted
  address. Account selectors taken from environment variables, such as an
  organization, are not covered.
- **FR-029**: The pin request states the run's admitted duration. The pin lives
  that long plus a bounded operational margin. The gateway's run-duration
  ceiling follows the product-level limit on investigation wall time; that limit
  and the margin are not yet set. A longer request is refused, not shortened.
  There is no renewal. Expiry is checked when a call starts.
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

### No other network activity

- **FR-040**: Serving a request causes no network traffic except that one
  inference request: no model-detail, price or metadata lookup, no followed
  redirect and no tokenizer or file download.
- **FR-041**: Message content is text only. Image, file and audio parts, and
  URLs supplied as content parts, are a 422 before the model library sees them.
- **FR-042**: For Ollama the gateway builds and sends the native chat request
  itself through its own transport, without the model library.
- **FR-043**: The model service starts with the library's price-table fetch and
  tokenizer downloads turned off. This applies to the whole process, Ask
  included.

### Tools, JSON and model controls

- **FR-011**: Tool definitions, tool choice, tool calls and tool results pass
  through natively. Arguments are not repaired. Where Ollama sends arguments as
  an object they are returned as JSON text, and where a provider gives a call no
  identifier the gateway assigns one. Foundry never executes a tool.
- **FR-012**: Tool calls are never emulated in the prompt. Ollama uses its chat
  API, never its generate API.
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
  `provider` or `unknown`. A missing count is `unknown`, never zero. The label
  `estimated` is reserved: the V1 gateway does not estimate.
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
2. The standard local Ollama can be pinned on a new installation; a hosted
   connection, a remote Ollama and an Ollama cloud model cannot. Withdrawing
   approval stops an existing pin with no provider request.
3. Changing a connection's address or any non-credential header refuses its
   pins with no provider request. Rotating its credential does not. Repointing
   an alias to another model leaves a pin on the old model.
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
13. A call reaches the mock once and nothing else, on every supported route; a
    non-text content part is refused. Tests refuse every connection outside
    their mocks.

## Provider support

The initial scope is the six routes tested offline: `openai` (custom address),
`nvidia_nim`, `groq`, `openrouter`, `anthropic` and Ollama chat. Any other
provider is refused until it has the same tests.

| Level | Meaning | Status |
| --- | --- | --- |
| Offline protocol | The route behaves as required against a mock | Shown for the pinned library ([results](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md)); the direct Ollama request (FR-042) is tested with implementation |
| Live compatibility | A real provider accepts the requests and replies as expected | Not verified |
| Investigation quality | A given model uses the tools well | Not assessed and not claimed |

## Proposed names and errors, not yet agreed

- Caller token: `Authorization: Bearer`. Pin: request header `X-Foundry-Pin`.
- Pin request: `model`, `run_seconds`, `max_output_tokens`, `settings`
  (`temperature`, `top_p`, `seed`, `reasoning`, `context_window`) and
  `price_currency` when money will be enforced.
- Pin reply: `pin`, `pin_id`, `expires_at`, `connection`, `model`,
  `context_window`, `max_output_tokens`, `max_request_bytes`,
  `timeout_seconds` and `price` (`currency`, `input_per_million`,
  `output_per_million`, `valid_until`; amounts as decimal strings).
- `context_window` is what the gateway will apply, for Ollama only. Otherwise it
  is null: the gateway does not know a hosted model's context size, so planning
  against it is the runtime's job.
- Completion request: `messages`, `tools`, `tool_choice`, `response_format`,
  `max_tokens`. A `model` field, if sent, must equal the pinned model.
- Reply: `choices` as usual, with a null `finish_reason` when unknown, and no
  top-level `usage`. `foundry` holds `provider_attempt`,
  `provider_finish_reason`, `usage` (`source`, `input_tokens`,
  `output_tokens`, `cache_read_tokens`, `cache_write_tokens`,
  `reasoning_tokens`; each count may be null), `connection`, `model` and
  `continuation`.
- Error: `error.code`, `error.message` and `foundry.provider_attempt`.

| Status | Codes |
| --- | --- |
| 401 | `unauthorized` (caller token only, so a re-read is the right response) |
| 403 | `connection_not_approved` |
| 409 | `pin_invalid`, `pin_expired`, `pin_connection_changed` |
| 413 | `request_too_large` |
| 422 | `invalid_request`, `unsupported_setting`, `unsupported_content`, `unsupported_provider`, `run_too_long`, `price_not_declared`, `price_currency_mismatch`, `price_expires_too_soon` |
| 502 | `provider_error` (with the provider's status), `provider_unreachable` |
| 503 | `gateway_unavailable` |
| 504 | `provider_timeout` |

## Before implementation

- The interface agreement is final.
- This specification and
  [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md) are
  accepted.
- The owner authorizes #516.

## Out of scope

The investigation adapter and run lifecycle, React controls, packaging beyond
FR-002, non-text content, network egress rules, runtime connection or
credential management (#493), cumulative token or money enforcement,
streaming, JSON schema mode, pin renewal. Authentication and port exposure of
the existing routes (#519).
