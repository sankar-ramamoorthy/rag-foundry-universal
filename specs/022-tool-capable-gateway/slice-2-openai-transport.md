# Slice 2: completion route and owned transport, OpenAI-compatible route

**Status: delivered, merged with PR #524 (accepted by the owner at e3675f7, 2026-12-09).** Part of #516, spec 022. **Authorized by
the owner (2026-12-09), for this slice only.** Plan and tasks: [plan.md](plan.md),
[tasks.md](tasks.md). Baseline: main at 3dccaa6 (slice 1 merged, PR #517).

## Scope

The first path that sends a provider request: `POST /v1/chat/completions` under a
pin, for the **`openai` route with a custom address** (an alias or endpoint whose
provider is `openai` and whose registry entry names an address). Everything is
checked offline against a mock provider; no live inference, no provider spending.

No Anthropic, Groq, NVIDIA NIM, OpenRouter or native Ollama route, no prices, no
capture, no explicit product cancellation and no product integration. Those are
slices 3 to 6. A call to any other route is a 422 `unsupported_provider` with
nothing sent.

## Owner decisions (2026-12-09)

1. **Cancellation and capture-on behaviour belong to slice 6.** Slice 2 still
   enforces a total attempt deadline and releases the HTTP resources whenever an
   attempt ends, however it ends (including a cancelled task).
2. **Implicit proxy and certificate environment settings are ignored** by the
   owned transport (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY`,
   `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`, netrc).
   Standard TLS certificate verification stays on and is never disabled.
   Explicitly configured enterprise proxy and private CA support is a future
   capability, outside this slice and tracked separately.
3. **The scoped Pyright exception continues** for #516 commits until #516 closes
   or #520 sets the policy. No new diagnostics; every other commit safeguard
   stays.

## Design

New modules in `llm_service/src/gateway/`. Nothing in Ask's path changes, and the
model library is not used on this route.

| Module | Responsibility |
| --- | --- |
| `completions.py` | The route: authenticate, verify the pin, read the body, validate, call, reply |
| `body.py` | Bounded incremental reading of a JSON body; shared with the control-plane routes |
| `completion_request.py` | Validated completion request: messages, tools, tool choice, response format, per-call bounds |
| `transport.py` | The owned HTTP exchange: one attempt, total deadline, bounded and decoded body, attempt state |
| `openai_route.py` | The OpenAI-compatible adapter: outbound request, reply parsing, usage, finish reason, overflow signal |

Changes to slice 1 code are small and listed here: `GatewayError` carries
`provider_attempt`, `provider_status` and `usage`; `Connection` carries the
account-selector values it was fingerprinted with; the bounded JSON reader takes
the limit as a parameter.

- **One verification, one snapshot.** The route calls `pins.verify_connection`
  once. The outbound request is built from the returned `Connection` snapshot and
  the pin's claims. The registry is read once for the whole call.
- **The pinned model is the model sent** (`claims.route`, minus the provider
  prefix). The snapshot's own route and the model an alias points to now are never
  used.
- **Routing inputs equal the fingerprint.** The address, the header names and
  values and the account selectors that are sent are computed from the snapshot,
  and the fingerprint of exactly those inputs is compared with the pin's before
  anything is sent. A mismatch is `pin_connection_changed`, not sent.
- **No setting is dropped.** Each fixed setting in the pin is either applied to
  the provider request or the call is refused with `unsupported_setting`.
- **One attempt.** A new HTTP client per call, no retries, no redirects, no
  fallback, no proxy or certificate environment, TLS verification on, HTTP/1.1,
  one connection, closed when the attempt ends.
- **Total deadline.** One deadline covers connection, transmission and reading the
  reply; it is the lower of the pin's timeout and the call's `timeout_seconds`.
- **Bounded reply.** The reply is read in pieces against a size limit that
  depends on the call's output bound, and a gzip reply is decoded incrementally
  against the same limit, so a small compressed reply cannot expand without bound.
- **`provider_attempt` needs positive evidence for `not_sent`.** It is `not_sent`
  only when the request was refused by the gateway, or the connection failed
  before the first byte of the request was written. A status line makes it
  `response_received`. Everything else, including a timeout whose phase cannot be
  established, is `possibly_sent`.
- **No provider text in replies.** Error replies carry fixed messages, the
  provider's status and the usage it stated, never its error body, headers or
  address.

## Acceptance criteria

All against a mock provider on the loopback interface; the per-test guard refuses
every other connection and name lookup. Synthetic credentials only. The numbers
refer to this slice; spec acceptance numbers are in brackets.

**Pin and request**

1. Caller token required; the pin is verified before the body is read; every pin
   failure (missing, tampered, expired, revoked, reconfigured, withdrawn) sends
   nothing. [1, 2, 3, 4]
2. The body is read in pieces and never beyond the pin's request ceiling, with or
   without a truthful `Content-Length`; a larger one is a 413 with `error.limit`.
   [FR-051]
3. Text only: image, file, audio and URL parts are 422 `unsupported_content`;
   unknown or fixed-setting fields, streaming and JSON schema mode are refused;
   a `model` field must equal the pinned model; every refusal names its field and
   sends nothing. [8, 13]
4. A lower `max_tokens` and `timeout_seconds` take effect; a higher one is
   `over_ceiling` with nothing sent. [14]

**Review requirements**

5. **Pinned model.** The mock receives the pinned model after the alias is
   repointed to another model on the same address; the snapshot's probe model is
   never sent. [3]
6. **Routing inputs.** The mock receives exactly the fingerprinted address,
   header names and non-credential values and account selectors; credentials
   rotate. A transport that added, dropped or changed an input fails the test.
   [3]
7. **Unsupported settings.** Each pinned setting is applied (`temperature`,
   `top_p`, `seed`, `reasoning: default`) or the call is refused (`context_window`,
   `reasoning: off`, anything unknown); none is dropped. [FR-014]
8. **No second resolution.** The registry is read once per call, and the request
   goes to the snapshot's address even if the registry changes after
   verification.

**Transport**

9. For success, 429, 500, redirect, timeout, hang-up and refused connection, the
   mock receives at most one request and `provider_attempt` is correct.
   Cancellation and capture-on cases are slice 6. [5]
10. The deadline covers the whole attempt: a reply that trickles in pieces, a
    stalled header and a stalled connection are cut off at it, and the connection
    is closed. A cancelled attempt releases its connection.
11. A reply larger than the limit, and a gzip reply that expands beyond it, are
    controlled `provider_error`s with `response_received`; an encoding other than
    gzip or identity is too.
12. A malformed or unexpected reply (not JSON, not an object, no choices, wrong
    types, invalid UTF-8, non-finite or huge numbers, deep nesting) is a
    sanitized `provider_error` with `response_received`, never an unhandled
    error. [FR-046]
13. No second request after a 429 or 500, a redirect is not followed, no model,
    price or metadata lookup, no tokenizer, no download, no proxy; TLS
    verification is on and the proxy and certificate environment is ignored.
    [13]

**Reply**

14. Usage comes from the raw reply: totals from `prompt_tokens` and
    `completion_tokens`, cache and reasoning counts a breakdown only, a
    disagreeing `total_tokens` is `unknown`, a missing or invalid count is null
    and `unknown`, the reported count is kept. [7]
15. Finish reason from the raw reply by the fixed table; `length` wins over tool
    calls; the original is kept; an unmapped or missing one is null. [7]
16. A provider 400 with a recognised overflow signal is `context_exceeded`; any
    other 400 is `provider_error` with `provider_status` 400. [18]
17. A two-turn tool exchange with continuation data round-trips: the reply
    carries `foundry.continuation`, the next request returns it unchanged and the
    provider receives it. [6, OpenAI-compatible only]

**Privacy and protection**

18. Synthetic credentials (key, secret header, address user and password) and
    content markers (messages, tool arguments, tool results, reply text,
    continuation data) appear in no log and no error reply; no provider body is
    echoed. [11]
19. Ask and `/generate` send the same provider request before and after a
    gateway call in the same process, and no process-wide library setting
    changes. [12]
20. The control plane's 411 tests and the rest of the model service suite pass
    unchanged.

## Outcome

Implemented in `llm_service/src/gateway/` (`completions.py`, `completion_request.py`,
`transport.py`, `openai_route.py`, `body.py`) with 424 new tests; evidence in
[the verification record](/DOCS/test_results/2026-12-09-516-slice-2-verification.md).
Deviations from the proposal: none in scope. Decisions taken while building, all
recorded there: one verifying TLS context built at start-up instead of one per call
(a per-call context cost 260 to 590 ms of blocking work inside the deadline); no use of
the model library on this route; the registry-header and credential rules; the
reply size formula.

## Closure

The owner accepted the slice at e3675f7 after an independent source review whose
four findings (TLS context at start-up, a final pin check before dispatch,
malformed Unicode, gzip integrity) were corrected in `04e4277`. Limitations carried
forward, none a closure blocker: live-provider compatibility is unverified; DNS
and certificate failure classification was not exercised offline; with several
worker processes each builds its own TLS context at start-up (not tested);
cancellation and capture belong to slice 6. #525 tracks explicit proxy and private
CA support. #516 stays open for slices 3 to 6.

## Not decided here

- Where an enterprise proxy or private CA is configured, when it is needed
  (tracked in #525; not implemented).
- The `reasoning_content` continuation field is the one the feasibility results
  list for `openai`; other fields join with their routes.
- Live compatibility is not verified: real replies may differ from the mock.

## Dependencies

Slice 1 merged. Nothing new is installed (`httpx` is already a dependency). No
deployment, container recreation, live inference or credential change.
