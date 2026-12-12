# Tool-capable inference gateway

**Feature Branch**: `022-tool-capable-gateway`

**Created**: 2026-12-08

**Status**: Accepted at revision 550a2da (owner, 2026-12-08); interface
agreed with the runtime side. **Slice 1 (the control plane) is delivered**
and merged with PR #517. **Slice 2 (completion route and OpenAI-compatible
transport) is delivered** and merged with PR #524 (accepted by the owner at
e3675f7, 2026-12-09). **Slice 3 (the NVIDIA NIM, Groq, OpenRouter and Anthropic
routes) is implemented and verified offline (2026-12-10, draft PR #526, awaiting
owner review).** Later slices are not authorized ([plan](plan.md), [tasks](tasks.md)).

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
- Provider translation sits behind the one gateway interface: Foundry-owned
  direct HTTP provider adapters on the gateway's own transport, one per
  dialect (OpenAI-compatible routes, Anthropic Messages, and native Ollama in
  a later slice). The model library is not used on the gateway's completion
  path. All adapters use the existing resolver, credential handling and
  settings validation. (Corrected 2026-12-10 to the architecture accepted in
  slice 2; the earlier wording named the model library as the transport for
  the non-Ollama routes.)
- No second provider registry and no capability database: connections, aliases
  and credentials come from the existing resolver and `models.yaml`.
- No per-model registration or qualification.
- No identity management: one caller credential and one admin credential.

## Interface

| Route | Purpose |
| --- | --- |
| `POST /v1/gateway/pins` | Resolve a model and settings once, return a signed pin |
| `POST /v1/chat/completions` | One model turn under a pin |
| `GET /v1/gateway/limits` | Ceilings, defaults, and each approved connection with its kind |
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
  are disabled, never open. A wrong admin secret is a 403
  `admin_unauthorized`, so that 401 means the caller token only.
- **FR-053**: The token and the admin secret must differ. If they are equal,
  every gateway route is refused with 503 `gateway_unavailable`.
- **FR-002**: Nobody edits `.env` to connect the runtime. If no token is
  supplied, the service creates one in a directory that holds nothing else. The
  packaged runtime mounts that directory read-only, reads the token from it and
  reads it again after a 401. The signing key and admin secret are not there.
- **FR-047**: A generated token is the file `caller-token` in that directory,
  `/gateway-token` in the model service unless `LLM_GATEWAY_TOKEN_DIR` says
  otherwise. It holds only the token, 43 URL-safe characters (32 random
  bytes, base64url, no padding), with at most one trailing newline. It is
  replaced atomically, so a reader never sees part of a token. No file is
  written when an operator supplies the token. The runtime may read it on
  every run.
- **FR-048**: After a 401 the runtime reads the file again and may repeat a
  **pin request** once; that is a control-plane operation. An inference call
  is never retried after an authentication or pin error, by the runtime or
  the gateway.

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
- **FR-054**: Each approval gets a new identifier when it is made, and a pin
  records it. Withdrawing an approval and approving again does not revive the
  pins issued before the withdrawal.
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
  organization, are not covered, except as follows. The OpenAI organization
  and project environment variables (`OPENAI_ORGANIZATION`, `OPENAI_ORG_ID`,
  `OPENAI_PROJECT_ID`) are included for the `openai` route. No other route has
  an account selector the gateway knows of. Not covered, and so unsupported:
  attribution headers a library adds from the environment (such as
  OpenRouter's site and application names) and any selector a later library
  version reads. A transport must send exactly the selectors that were
  fingerprinted.
- **FR-029**: The pin request states `run_seconds`: the longest the run's
  worker can live, which the runtime sets to the investigation's effective
  wall time plus 15 seconds. The pin expires `run_seconds` plus a fixed 60
  seconds after it is issued. The margin is a constant, not a share of
  `run_seconds`, and `expires_at` in the reply states the result. The
  run-duration ceiling is a setting. It starts at 315 seconds, for the
  current 300-second investigation limit, and accepts at most 3,615 seconds,
  for the eventual 3,600-second limit, which depends on lifecycle safeguards
  in the runtime and is not activated here. The longest pin life is therefore
  3,675 seconds. A longer request is a 422 `over_ceiling`, never shortened.
  There is no renewal. Expiry is checked when a call starts. The interval
  between a pin request and the worker's start is unmeasured and is checked
  during integration.
- **FR-049**: A serialized pin, with its encoding and signature, is at most
  4,096 bytes. The gateway fixes a maximum length for each variable field so
  that the worst case fits, and refuses a pin that would not fit (422
  `invalid_request`, field `model`) rather than truncating it.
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
  pinned maximum. A higher value is a 422 `over_ceiling` with nothing sent,
  never silently reduced. The timeout is a deadline for the whole provider
  attempt, not for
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
- **FR-010**: Caller disconnection is the cancellation signal. If the caller
  closes its request while the provider call runs, the gateway cancels the
  exchange, awaits cleanup and releases its transport. A disconnect observed
  before transmission prevents the send (`not_sent`); one after possible
  transmission does not establish zero cost. Exactly one path finalizes the
  attempt. There is no cancellation endpoint and no provider-side kill
  guarantee; the provider may still finish and bill. A killed call gets no
  usage record; the runtime's reservation for it stands. The final dispatch
  authorization and the verified connection snapshot are unchanged, and the
  disconnect watcher adds no suspension before the send.
- **FR-050**: `foundry.provider_status` is the provider's HTTP status as an
  integer, or null when no response was received. A provider 400 is not
  taken to mean a context overflow. Where a route's documented error code or
  message reliably identifies one, the error is 502 `context_exceeded`;
  otherwise it stays `provider_error`. Each route's signals are listed in the
  implementation and tested.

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
- **FR-014**: Context window applies to Ollama only. In the initial scope the
  reasoning values are `default` and `off`, as in spec 021 with no mapping
  layer, and `off` is supported for Ollama only. The other spec 021 values
  (`on`, `low`, `medium`, `high`) are a 422 `unsupported_setting` until a
  route is tested for them. An unsupported field or value is a 422 naming it
  in `error.field`, before any provider call. Nothing is silently dropped.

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
  `provider` only when both `input_tokens` and `output_tokens` are known;
  otherwise it is `unknown`. Counts the provider did report are kept either
  way, and a partial count never implies that complete consumption is known.
  A missing count is null, never zero. The label `estimated` is reserved: the
  V1 gateway does not estimate.
- **FR-016**: `finish_reason` is `stop`, `length`, `tool_calls`,
  `content_filter` or null, mapped from the provider's own reason by a fixed
  table for each route. The original stays in `foundry.provider_finish_reason`.
  A truncated reply is `length` even when it contains tool calls: truncation
  takes precedence. A missing or unmapped reason is null.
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

  | Ceiling | Starts at | Highest settable |
  | --- | --- | --- |
  | `max_output_tokens` | 8,192 | 1,000,000 |
  | `timeout_seconds` | 300 | 3,615 |
  | `context_window` | 32,768 | 4,194,304 |
  | `max_request_bytes` | 1,048,576 | 33,554,432 |
  | `run_seconds` | 315 | 3,615 |

  A value that is not a whole number, is not positive or is above its highest
  setting is refused.
- **FR-055**: A settings update is checked as a whole and applied atomically.
  An invalid one changes nothing and leaves the previous settings in force.
- **FR-051**: A pin request or call value above a ceiling is a 422
  `over_ceiling`. Every 422 names the offending request field in `error.field`,
  and states `error.limit` where the limit is a number. A request larger than
  the size ceiling is a 413 `request_too_large`.
- **FR-052**: The limits reply gives, for each approved connection, whether it
  is `ollama` or `hosted`, and the ceilings: output tokens, timeout, context
  window, request bytes, run seconds and the pin margin. The runtime uses it
  to say which settings a model supports before a call.
- **FR-019**: They are changed at run time through the admin route and persist,
  with no `.env` edit or restart.
- **FR-020**: A change applies to pins issued afterwards. An existing pin keeps
  its model and ceilings; revocation (FR-007) is the exception.

### Price

Slice 5 ([slice-5-declared-prices.md](slice-5-declared-prices.md)) carries the detail
and the owner's decisions of 2026-12-11; where this section and that document differ,
that document is the more specific.

- **FR-034**: Only an administrator-declared price counts, and a declaration is the
  administrator's pricing assumption: not a provider quote, an independently verified
  rate or a guarantee. The model library's price table is never consulted. A
  declaration is for one connection identity (an alias, an endpoint or a provider
  prefix), one model route and that connection's routing fingerprint (FR-028), and
  gives: an input rate and an output rate, each an exact decimal string per
  1,000,000 tokens within fixed bounds; one currency, a recognized uppercase ISO 4217
  code from a fixed list that excludes fund, metal, test and unit-of-account codes;
  the time declared, which is the gateway's; and a valid-until time in UTC at most 400
  days after the declaration. Rotating a credential does not change the fingerprint;
  a credential replacement that changes the billing account or commercial terms may
  not be detectable, and the administrator re-declares when either changes. A rate of
  zero is accepted only for an approved native Ollama connection (not an Ollama cloud
  model); a price cannot be declared for an OpenRouter route.
- **FR-035**: A model without a declaration is fully usable when no money ceiling is
  requested. A missing declaration never means a zero price.
- **FR-036**: A pin request that will enforce money names its currency. The pin is
  refused, with nothing sent, in this order: the currency is not a recognized code
  (422 `invalid_request`); there is no declaration for this connection, route and
  current fingerprint (`price_not_declared`); the currency differs, with no conversion
  (`price_currency_mismatch`); the declaration ends before the pin would
  (`price_expires_too_soon`; ending exactly when the pin does is accepted). Every
  refusal names `price_currency`.
- **FR-037**: The pin reply states rates, currency, validity and the output bound
  before any call. They are fixed in the pin, and a later price change, withdrawal or
  expiry does not alter it.
- **FR-038**: The two rates are meant to be upper bounds. The input rate is the
  highest input rate, including cache writes; no cache discount is applied. The output
  rate covers reasoning tokens. The gateway cannot verify this and does not claim it.
- **FR-039**: Other charges are not modelled: per-request fees, provider-side
  tools or search, images or audio, long-context or priority tiers, minimums
  and taxes. If the rates cannot bound what a connection bills, or reasoning is
  billed beyond the output bound, no price should be declared.
- **FR-056**: Prices are declared and withdrawn in the administrator's settings update
  (FR-019), validated against the settings the update would produce, so an approval
  and its price can be made together. An invalid price changes nothing else in the
  update. One registry reading serves the update. A declaration can be withdrawn by
  its stored identity when its connection no longer resolves or is not approved. A
  declaration for a connection that the same update un-approves is refused.
- **FR-057**: The stored prices are checked by the same rules as an administrator's
  input, on every read; a malformed or semantically invalid file refuses service and
  never falls back to "no prices". An expired declaration is valid and stays visible.
  A pin's price claim is verified by the same invariants, including that its validity
  covers the pin's own expiry.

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
- **FR-023**: Capture is off unless operator-wide capture is configured or an
  authenticated caller requests it with a canonical `X-LLM-Capture: true` that
  the operator permits. It uses the existing storage, bounds and redaction, and
  additionally records tool definitions, tool calls, the raw finish reason and
  the usage source when observable. It never stores the token or pin.
- **FR-058**: Capture precedence is the existing one. A configured
  `LLM_PROVIDER_CAPTURE_DIR` captures every call, and an omitted or false
  header cannot override it. Otherwise only one canonical `true` header, with
  per-request capture permitted, captures that call. A malformed, ambiguous or
  repeated value does not enable capture and is not an error. The header is read
  after authentication, on gateway completions only, and never forwarded. There
  is no caller veto or discovery API, and no new request or response member.
- **FR-059**: Capture is diagnostic and never a dependency. Serialization,
  filesystem access, quota checks, pruning and writes cannot block the
  inference path, cancellation or a deadline; outstanding diagnostic work is
  bounded and dropped when the bound is reached, using existing mechanisms with
  no persistent queue, service or unbounded task set. A failed, dropped or
  partial record changes no caller-visible result, and a record is never a
  billing ledger.
- **FR-060**: Authentication material (caller token, admin secret, signed pin,
  signing and fingerprint keys, provider authentication headers, unneeded
  credential-bearing addresses) is excluded structurally before serialization,
  with the credential scrubber as a second layer. If a record cannot be built
  safely it is dropped. Arbitrary content (continuation data, tool arguments
  and results) is not claimed secret-free (#511).
- **FR-061**: Operator-wide capture must not be enabled in the default packaged
  deployment. A workload that needs capture off requires operator assurance for
  its deployment; ordinary runtime requests omit the header.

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
7. Replies without usage or finish reason are reported `unknown` and null, or
   as FR-046 where the library cannot parse them. For every route, a reply
   with cache and reasoning counts gives the expected totals with nothing
   counted twice; a disagreeing `total_tokens` gives `unknown`; a reply with
   one total missing is `unknown` and keeps the other count. A truncated
   tool call is `length` and the original reason is kept; an unmapped reason
   is null.
8. Each unsupported control is a 422 with no provider request.
9. Lowering a ceiling affects new pins and not existing ones.
10. Each refusal in FR-036 sends nothing. A later price change does not alter
    an issued pin. A pin's price claim and the stored declarations are verified by
    the invariants of FR-057 (the slice 5 criteria list each).
11. Synthetic credentials and content markers appear in no log or error reply.
12. FR-024.
13. A call reaches the mock once and nothing else, and loads no tokenizer, on
    every supported route; a non-text content part is refused. Tests refuse
    every connection outside their mocks.
14. A lower `max_tokens` and `timeout_seconds` take effect; higher ones are
    refused with nothing sent. A provider that replies slowly in pieces is cut
    off at the deadline.
15. The worst-case pin (longest allowed names, every setting, the largest
    numbers, a price) serializes to at most 4,096 bytes; one that cannot fit
    is refused.
16. A value above each ceiling (output tokens, timeout, context window, run
    seconds) is `over_ceiling` with `error.field` and `error.limit`. The run
    ceiling starts at 315 seconds; 3,615 can be set and 3,616 is refused. A
    pin expires 60 seconds after `run_seconds`.
17. A generated token is the single file FR-047 describes, replaced without a
    partial read, and absent when the operator supplies one. `reasoning`
    accepts `default` and `off`, and `off` is refused outside Ollama.
18. On each route, a provider 400 with a recognised overflow signal is
    `context_exceeded`, any other 400 is `provider_error` with
    `provider_status` 400.
19. The limits reply lists each approved connection's kind and the ceilings.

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

Agreed with the runtime side on 2026-12-08.

- Caller token: `Authorization: Bearer`. Pin: request header `X-Foundry-Pin`.
- Pin request: `model`, `run_seconds`, `settings` (`temperature`, `top_p`,
  `seed`, `reasoning`, `context_window`), `price_currency` when money will be
  enforced, and optionally `max_output_tokens` and `timeout_seconds` to set the
  pin's maximums below the gateway's ceilings.
- Pin reply: `pin`, `pin_id`, `expires_at`, `connection`, `model`,
  `context_window`, `max_output_tokens`, `max_request_bytes`,
  `timeout_seconds` and `price` (`currency`, `input_per_million`,
  `output_per_million`, `valid_until`; amounts as decimal strings, exactly as
  declared, and `valid_until` as an RFC 3339 UTC time).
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
  `reasoning_tokens`; each count may be null), `provider_status`,
  `connection`, `model` and `continuation`.
- Error: `error.code`, `error.message`, `error.field` and `error.limit` where
  they apply, `foundry.provider_attempt`, `foundry.provider_status`, and
  `foundry.usage` when a provider reply stated it.
- Limits reply: per approved connection, `kind` (`ollama` or `hosted`); and
  the ceilings and the pin margin.

| Status | Codes |
| --- | --- |
| 401 | `unauthorized` (caller token only, so a re-read is the right response) |
| 403 | `connection_not_approved`, `admin_unauthorized` (admin routes only) |
| 409 | `pin_invalid`, `pin_expired`, `pin_connection_changed` |
| 413 | `request_too_large` |
| 422 | `invalid_request`, `unsupported_setting`, `unsupported_content`, `unsupported_provider`, `over_ceiling`, `price_not_declared`, `price_currency_mismatch`, `price_expires_too_soon` |
| 502 | `provider_error`, `context_exceeded`, `provider_unreachable` |
| 503 | `gateway_unavailable` |
| 504 | `provider_timeout` |

## Before implementation

- Done: the interface is agreed with the runtime side (2026-12-08).
- Done: this specification and
  [ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md) are
  accepted (revision 550a2da).
- Done for slices 1, 2, 3 and 4 (slice 3 merged with PR #526 and slice 4 with PR #529, 2026-12-11); slice 5
  is specified and approved ([slice-5-declared-prices.md](slice-5-declared-prices.md), 2026-12-11), its
  implementation authorized and unmerged until accepted: the
  owner authorizes #516 slice by slice. Each later slice needs its own authorization.

## Out of scope

The investigation adapter and run lifecycle, React controls, packaging beyond
FR-002, non-text content, network egress rules, runtime connection or
credential management (#493), cumulative token or money enforcement,
streaming, JSON schema mode, pin renewal. Authentication and port exposure of
the existing routes (#519).
