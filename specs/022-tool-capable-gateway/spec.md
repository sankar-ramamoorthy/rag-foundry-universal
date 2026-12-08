# Tool-capable inference gateway

**Feature Branch**: `022-tool-capable-gateway`

**Created**: 2026-12-08

**Status**: Draft. Architecture accepted in principle (2026-12-08). The
interface awaits confirmation by the runtime side. Not authorized for
implementation.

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
- The gateway never estimates usage. Estimating, and the conservative budget
  charge for a call whose usage is unknown, are the runtime's.
- The gateway keeps no investigation state, no running totals and no agent loop.
- `/generate`, summarization and Ask keep their behaviour. Ask's provider
  implementation is not modified.
- Provider translation sits behind the one gateway interface: a Foundry-owned
  native adapter for Ollama, and the model library through the gateway's
  transport for the other routes. Both use the existing resolver, credential
  handling and settings validation.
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

This is an OpenAI-shaped Foundry contract, not an OpenAI-compatible service: it
adds a mandatory pin and a `foundry` object in replies and errors, so an
unmodified OpenAI client will not work. No streaming. The runtime requests a
pin when it admits an investigation and sends it with every inference call.
See [names and errors](#names-and-errors).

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
  Re-reading does not resend the refused call: no authentication or pin error
  causes an automatic inference retry.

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
  including a remote Ollama, need explicit approval. This approval trusts the
  operator's own Ollama installation: the exclusion goes by name and does not
  guarantee that Ollama never forwards a request elsewhere.
- **FR-045**: An approval is bound to the provider and the address the
  connection had when approved. If the registry or environment changes either,
  the connection is not approved until approved again, even under the same
  name.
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
- **FR-044**: A pin holds the maximum output tokens and call timeout. Each call
  may lower either, with `max_tokens` and `timeout_seconds`; omitted means the
  pinned maximum. A higher value is a 422 with nothing sent, never silently
  reduced. The timeout is a deadline for the whole provider attempt, not for
  each read, so the runtime can pass the time it has left.
- **FR-009**: Every reply and error states `provider_attempt`:

  | Value | Meaning |
  | --- | --- |
  | `not_sent` | Certainly not sent: refused by the gateway, cancelled before transmission, or no connection established |
  | `response_received` | A provider status came back. This says nothing about billing |
  | `possibly_sent` | Anything else, including a timeout or a dropped connection |

  A caller that gets no gateway reply treats the call as `possibly_sent`. The
  runtime charges no inference tokens or money for `not_sent`, and keeps its
  conservative reservation whenever a call may have been sent and usage is
  unknown.
- **FR-046**: A reply the model library cannot parse is still
  `response_received`, never unreachable or not sent. It is a `provider_error`,
  carrying whatever usage the raw reply states.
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
- **FR-043**: The feature changes no process-wide library setting, so Ask is
  unaffected. FR-040 has to hold without one. The library's price-table fetch
  at process start is not part of serving a request; stopping that and other
  unexpected downloads is #523.

### Tools, JSON and model controls

- **FR-011**: Tool definitions, tool choice, tool calls and tool results pass
  through natively. Arguments are not repaired. Where Ollama sends arguments as
  an object they are returned as JSON text, and where a provider gives a call no
  identifier the gateway assigns one. The caller treats identifiers as opaque.
  Foundry never executes a tool.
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
- **FR-033**: `input_tokens` is all billed input and `output_tokens` all billed
  output. Each route has a fixed rule for which reported fields are totals and
  which are parts of a total, and a part is never added to a total that already
  includes it. The cache and reasoning counts are a breakdown, which the caller
  does not add to the totals. If a total cannot be established, usage is
  `unknown`.

  | Route | Input | Output |
  | --- | --- | --- |
  | `openai`, `nvidia_nim`, `groq`, `openrouter` | `prompt_tokens`, which includes cached tokens | `completion_tokens`, which includes reasoning tokens |
  | `anthropic` | `input_tokens` plus cache creation and cache read, reported apart | `output_tokens`, which includes thinking |
  | Ollama | `prompt_eval_count` | `eval_count` |

  On the first four routes a `total_tokens` that differs from input plus output
  makes usage `unknown`. These rules follow provider documentation and are not
  verified live. Whether Ollama counts a reused prompt prefix is not
  established.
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
   approval stops an existing pin with no provider request. An approved name
   given a new address cannot be pinned until approved again.
3. Changing a connection's address or any non-credential header refuses its
   pins with no provider request. Rotating its credential does not. Repointing
   an alias to another model leaves a pin on the old model.
4. An expired pin, a revoked pin and a too-long run duration are refused.
5. For success, 429, 500, redirect, timeout, hang-up, refused connection and
   cancellation, with capture off and on, the mock receives at most one request
   and `provider_attempt` is correct.
6. A two-turn tool exchange with continuation data round-trips on an
   OpenAI-compatible, an Anthropic and an Ollama mock.
7. Replies without usage or finish reason are reported `unknown`, or as
   FR-046 where the library cannot parse them; a truncated tool call is
   reported truncated. For every route, a reply with cache and reasoning counts
   gives the expected totals with nothing counted twice; a disagreeing
   `total_tokens` gives `unknown`.
8. Each unsupported control is a 422 with no provider request.
9. Lowering a ceiling affects new pins and not existing ones.
10. Each refusal in FR-036 sends nothing. A later price change does not alter
    an issued pin.
11. Synthetic credentials and content markers appear in no log or error reply.
12. FR-024.
13. A call reaches the mock once and nothing else, and loads no tokenizer, on
    every supported route; a non-text content part is refused. Tests refuse
    every connection outside their mocks.
14. A lower `max_tokens` and `timeout_seconds` take effect; higher ones are
    refused with nothing sent. A provider that replies slowly in pieces is cut
    off at the deadline.

## Provider support

The initial scope is the six routes tested offline: `openai` (custom address),
`nvidia_nim`, `groq`, `openrouter`, `anthropic` and Ollama chat. Any other
provider is refused until it has the same tests.

| Level | Meaning | Status |
| --- | --- | --- |
| Offline protocol | The route behaves as required against a mock | Shown for the pinned library ([results](/DOCS/test_results/2026-12-08-516-gateway-raw-reply-feasibility.md)); the direct Ollama request (FR-042) is tested with implementation |
| Live compatibility | A real provider accepts the requests and replies as expected | Not verified |
| Investigation quality | A given model uses the tools well | Not assessed and not claimed |

## Names and errors

Accepted by the owner: the bearer token, the `X-Foundry-Pin` header, pin errors
as machine-readable 409s, and usage labelled `provider` or `unknown`. The other
field names await confirmation by the runtime side.

- Caller token: `Authorization: Bearer`. Pin: request header `X-Foundry-Pin`.
- Pin request: `model`, `run_seconds`, `settings` (`temperature`, `top_p`,
  `seed`, `reasoning`, `context_window`), `price_currency` when money will be
  enforced, and optionally `max_output_tokens` and `timeout_seconds` to set the
  pin's maximums below the gateway's ceilings.
- Pin reply: `pin`, `pin_id`, `expires_at`, `connection`, `model`,
  `context_window`, `max_output_tokens`, `max_request_bytes`,
  `timeout_seconds` and `price` (`currency`, `input_per_million`,
  `output_per_million`, `valid_until`; amounts as decimal strings).
- `context_window` is what the gateway will apply, for Ollama only. Otherwise it
  is null: the gateway does not know a hosted model's context size. The
  runtime's planning budget is its own setting, independent of this one.
- Completion request: `messages`, `tools`, `tool_choice`, `response_format`,
  and optionally `max_tokens` and `timeout_seconds` (FR-044). A `model` field,
  if sent, must equal the pinned model.
- Returning continuation data: the caller puts the reply's `foundry.continuation`
  unchanged on that assistant message, as `foundry.continuation`.
- Reply: `choices` as usual, with a null `finish_reason` when unknown, and no
  top-level `usage`. `foundry` holds `provider_attempt`,
  `provider_finish_reason`, `usage` (`source`, `input_tokens`,
  `output_tokens`, `cache_read_tokens`, `cache_write_tokens`,
  `reasoning_tokens`; each count may be null), `connection`, `model` and
  `continuation`.
- Error: `error.code`, `error.message`, `foundry.provider_attempt`, and
  `foundry.usage` when a provider reply stated it.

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

- The interface agreement is final, with the runtime side's confirmation.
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
