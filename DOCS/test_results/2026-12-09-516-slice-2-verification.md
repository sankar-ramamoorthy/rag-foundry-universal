---
title: "Gateway slice 2 (completion route and OpenAI-compatible transport): verification"
date: 2026-12-09
type: test-result
status: current
summary: "Offline, against a mock provider on loopback: 424 new tests pass (835 gateway tests, 1,067 in the llm_service suite); ruff clean; whole-project Pyright unchanged at 637 errors; deliberate breaks of the new code all caught. Four corrections from the independent source review are included (TLS at start-up, final pin authorization, malformed Unicode, gzip integrity). No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 2](/specs/022-tool-capable-gateway/slice-2-openai-transport.md)"
  - "[Slice 1 verification](/DOCS/test_results/2026-12-08-516-slice-1-verification.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 2: verification

**Outcome:** implemented and verified offline; accepted by the owner at e3675f7
(2026-12-09) and merged with PR #524. Slice 2 only: #516 stays open for slices 3 to 6.

Part of #516, Phase 6 workstream A, under the owner's authorization of
2026-12-09 for this slice only. Every request in these tests goes to a mock
provider on the loopback interface; the per-test guard refuses every other
connection and name lookup. Credentials are synthetic. No live inference, no
provider spending, no deployment, no container recreation.

## Results

| Check | Result |
|---|---|
| New tests (10 files, `llm_service/tests/gateway/`) | 424 passed (382 at the first report, 42 for the corrections) |
| All gateway tests | 835 passed, 1 skipped (POSIX file modes, skipped on Windows) |
| Full `llm_service` suite | 1,067 passed, 2 skipped (643 before slice 2) |
| Ruff, `llm_service/src` and `llm_service/tests` | clean |
| Pyright, whole project | 637 errors before and after; 561 files before, 574 after (the new files); no file's count changed |
| Deliberate breaks of the new code | 28 tried, 28 caught (one needed a new test first, below) |
| CI (Linux), all five required checks | passed on `34e7a3c`, `352786b` and `20190db` (first report and review); for the corrections (`04e4277`) and the head after them, the result is on pull request #524 |

The local `pyright` hook was skipped for the code commit only, under the owner's
scoped exception for #516. Pyright was run first: the new and modified code adds
no diagnostic. Run locally with `LITELLM_MODE=PRODUCTION`.

Tests by file: reply parsing 124, request validation 92, outbound request 52,
route end to end 48, transport 44, errors and snapshot 12, privacy and Ask 10.

## The three source-review requirements

| Requirement | Where it is tested |
|---|---|
| The transport sends `verified.claims.route`, not a probe model or a repointed alias | `test_openai_outbound.py`: an alias repointed to another model on the same address still sends the pinned model; an endpoint pin sends its model, never `probe`; a pin whose route belongs to another provider is refused. `test_completions_route.py`: the same over HTTP |
| Account selectors and routing inputs match the fingerprint | The headers sent are exactly the gateway's own plus the registry's, plus the organization and project selectors; selectors changed after verification do not reach the request; five drifted snapshots (address, selector, added header, dropped header, changed value) are each refused before anything is sent, because the fingerprint of what would be sent is compared with the pin's immediately before the request is returned |
| Unsupported settings are refused, not dropped | `temperature`, `top_p` and `seed` are applied, `reasoning: default` is applied by sending nothing; `context_window`, `reasoning: off` and `high`, and unknown settings in a forged claim are `unsupported_setting` with the field named; the caller cannot send any fixed setting |
| No re-resolution after verification | The registry is read once per call (`get_registry` counted); a registry replaced after parsing, pointing nowhere and at another model, changes nothing about the request that is sent |

## The owner's additional requirements

| Requirement | Where it is tested |
|---|---|
| Request limits by bounded incremental consumption | `test_completion_request.py`, `test_completions_route.py`: the reader stops within a few pieces of 100,000 offered, an understated or missing `Content-Length` does not help, a body one byte over is refused, a chunked body is bounded, and the pin is verified before any body is read |
| Bounded provider-response buffering, including decompressed size | `test_transport.py`: a body over the limit; a declared length over the limit refused unread; no declared length counted as it arrives; a reply that never stops cut off; a 5 MB gzip bomb of under 10 KB refused, and a recorder shows decoding produced no more than the limit plus one byte |
| One deadline across connection, transmission and reply | A stalled connection phase, a stalled status line, a hang, a slow body, a reply that trickles one byte every 0.2 s (each piece inside any per-read timeout) and a slow status line followed by a slow body are all cut off by the one deadline |
| Conservative `possibly_sent` | `not_sent` only for a refusal by the gateway, a refused connection and a connection phase that timed out before the first request byte; hang-up, garbage, a timeout of unknown phase and an unexpected failure are `possibly_sent`; a status line makes `response_received`, including when the body then times out |
| Malformed or unexpected replies are controlled, sanitized errors | 23 malformed shapes (not JSON, invalid UTF-8, `NaN`, `1e999`, 100,000 levels of nesting, wrong types at each level, a second choice) each give a `provider_error` with `response_received`, the status and no provider text; usage the reply stated is kept |
| No raw provider error body or credential exposed | `test_completions_privacy.py`: every way a call can end, run with a synthetic key, header secret, caller token, admin secret, address user and password, and seven content markers; none of them is in any log record (all levels) or error reply, and a provider's body and headers are never echoed |
| Missing usage stays unknown | Absent, empty, non-object, partial and invalid counts: null, never zero, source `unknown`, the count the provider did give kept |
| Truncation precedence | A cut-off tool call with finish reason `length` is `length`, the original is kept and the tool call is still returned |
| Ask and `/generate` unchanged | The same provider request before and after gateway calls (including provider failures) in one process; no process-wide library, environment, logging or socket setting changes |
| No discovery, auxiliary requests, redirects, retries, fallbacks or downloads | The mock sees exactly one POST per call, also after a 429, a 500 and a redirect; the guard saw no other address; the model library is replaced by a trap and no tokenizer module is loaded; a URL in message text is never fetched |
| Proxy and certificate environment ignored, verification on | `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE` set to a second mock and to missing files: the call goes straight to the provider and the proxy sees nothing. The transport is built with a verifying context (`CERT_REQUIRED`, host name checked), never `verify=False` |

## Did the tests notice breakage

Twenty-eight deliberate breaks, one at a time (redirects followed, environment
trusted, retries on, verification off, no total deadline, gzip not bounded, the
wire byte count removed, every failure `not_sent`, a connection-phase timeout
`possibly_sent`, the client never closed, the model taken from the snapshot, the
fingerprint check removed, an unknown setting dropped, selectors read from the
environment, cached tokens added again, `total_tokens` unchecked, a missing finish
reason made `stop`, tool calls beating truncation, any status an overflow, provider
text echoed, the body limit ignored, a second registry read, `temperature`
accepted, the fingerprint reading the environment, the `model` field unchecked,
`max_tokens` clamped, a non-text part accepted, the reply limit unbounded). The
first run of one was not caught: with a declared `Content-Length` the early exit
masked the missing byte count. Three tests with no declared length were added
(including a reply that never stops); all 28 are now caught and the code is
restored.

## Corrections after the independent source review

The owner's review of the seven source files (accepted at `20190db`) required four
corrections. They are in `04e4277`; each has tests, and each was shown to matter by
breaking it (13 more deliberate breaks, all caught; the first mutation of the
start-up isolation was invalid and redone).

1. **TLS initialization at start-up.** `gateway.start()` now calls
   `transport.prepare()`, which builds the one verifying context (certifi
   authorities, verification on, no environment, no network, no process-wide
   change). `transport.tls_context()` never builds: if start-up could not,
   a completion fails with `gateway_unavailable` and `not_sent` before anything is
   sent, and the log says only that the TLS settings could not be prepared. The
   credentials step and the TLS step are independent: either failing leaves the
   other done and Ask starting. Tests (`test_tls_startup.py`, 11): verifying context
   after start-up; no network reached; environment, `ssl` defaults and `httpx`
   constructors unchanged; the application lifespan prepares it; a failed build
   (message not logged) leaves credentials, the service and Ask's route; a failed
   credentials step leaves the context; an unprepared call and an unprepared
   transport both refuse without building and without reaching the provider; the
   first and second call after start-up build nothing; a deliberately slow build
   (0.8 s) is paid in `prepare()` and the first attempt under a 0.5 s deadline
   finishes inside it.
2. **Final pin authorization.** The final boundary is
   `pins.authorize_dispatch(token, verified)`, called synchronously after the
   provider request is built and directly before `transport.exchange`, with no
   `await` between (a test inspects this). Early verification stays first: the
   pin's request ceiling bounds the body, and only a caller with a valid pin makes
   the gateway read. The final check re-decodes the same token against the signing
   key as it is now (administrator revocation replaces the key), requires the claims
   to equal the verified ones, checks expiry, and checks approval in the settings as
   they are now against the **same connection snapshot**. It does not read the
   registry or resolve the model again: the request is built from, and was
   fingerprint-checked against, that one snapshot, and a second reading could only
   make the authorization and the request describe different connections. A registry
   change during the body therefore changes nothing; a withdrawn or replaced
   approval does (a re-granted approval has a new identifier). Tests
   (`test_completions_authorization.py`, 9): expiry, revocation and withdrawal while
   the body is arriving (the body is sent in two pieces with the change between),
   re-granting, a registry repointed mid-body, one registry read, and a different
   valid pin; in every refusal the mock provider received nothing and the reply
   is `not_sent`.
3. **Malformed Unicode.** The success reply is now rendered inside the protected
   block (`completions._render`). Text that cannot be encoded gives
   `provider_error` (502), `response_received`, the provider's status and any usage
   it stated, with a fixed message; nothing is repaired, replaced or repeated, and
   the call is not logged as a gateway fault. Object-form tool arguments are no
   longer ASCII-escaped on the way through, so a surrogate in them is seen as well.
   Tests (`test_completions_unicode.py`, 13): a lone high and low surrogate and a cut
   pair in the reply content, string and object tool arguments, an object key, a
   tool identifier and name, and continuation data; missing usage stays absent;
   valid non-ASCII text and an escaped valid pair pass unchanged.
4. **Gzip integrity.** Data after the first member (a second member, an empty one,
   zero padding, text, the start of another member) is refused with a fixed message,
   `response_received` and the status. A single member is still accepted. The wire
   and decoded limits still hold: a concatenated second member of 20 MB is never
   inflated (decoded output stays within the limit plus one byte), and trailing
   padding cannot pass the wire limit. Five cases plus four more in
   `test_transport.py`.

Also: #525 now tracks explicitly configured enterprise proxy and private CA
support (no implementation). The `run_seconds` rounding is closed.

Pyright: 637 errors before and after, 574 to 577 files analyzed (the three new test
files), no file's count changed. The code commit skipped only the local `pyright`
hook, under the owner's scoped exception.

## Found while building, and decided

- **The TLS context cost 260 to 590 ms per call, blocking the event loop and eating
  the call's deadline.** It showed as a flaky timeout test. One verifying context
  (the bundled certificate authorities, no environment) is built and reused. First
  it was built on first use, which left the first call paying for it; the review
  found that, and it is now built at start-up (correction 1 below).
- **No model library on this route.** The request is built and sent directly, and
  the reply is read from the raw JSON, so the usage and finish-reason rules are the
  spec's and nothing in the library's normalisation can differ. The library still
  serves Ask.
- **Registry headers must be sendable faithfully.** A header the transport owns
  (`Host`, `Content-Length`, `Content-Type`, `Accept`, `Accept-Encoding`,
  `Connection`, `Transfer-Encoding` and similar), a duplicate that differs only in
  case, an invalid name or value, or an organization or project header that
  collides with a selector from the environment makes the connection unusable
  (422 `unsupported_provider`, nothing sent, the value never echoed). A registry
  `User-Agent` replaces the default.
- **Credential precedence:** a registry `Authorization` header, then the entry's
  key, then `OPENAI_API_KEY`, then a user and password in the address (sent as
  Basic, the address itself carries none).
- **The organization header** is sent from `OPENAI_ORGANIZATION`, else
  `OPENAI_ORG_ID`; the project from `OPENAI_PROJECT_ID`. Both are fingerprinted.
- **Continuation data** on this route is the provider's `reasoning_content`, as the
  feasibility results list for `openai`. A non-text value is not treated as
  continuation. Other routes add their own fields in later slices.
- **Reply size limit** is 256 KiB plus 32 bytes per output token (about 32 MB at
  the highest settable bound), compared for both the wire form and the decoded
  form. Only `gzip` is requested; any other `Content-Encoding` is a controlled
  error.
- **A 413 now states its limit** on the control-plane routes too (FR-051 asks for
  it). A completion's per-call `max_tokens` or `timeout_seconds` above the pin is
  `over_ceiling` with the pin's value as the limit.
- **Slice 1 code touched:** `GatewayError` carries attempt, status and usage;
  `Connection` carries its account selectors and the fingerprint is built from
  `RoutingInputs`, taken from one snapshot; the bounded body reader moved to
  `body.py` and takes its limit as a parameter. The slice 1 tests pass unchanged.

## Not verified, and not claimed

- **Live compatibility.** Real providers may reply differently from the mock:
  usage fields, finish reasons, overflow wording, whether `reasoning_content` is
  accepted back. Nothing here was run against one.
- **DNS and TLS failure classification.** Only a refused connection and a stalled
  connection phase were exercised; a name that does not resolve and a certificate
  that does not verify raise the same connection errors and are classified the
  same way, but were not tried offline.
- **Cancellation and capture** are slice 6. Resources are released when a task is
  cancelled (tested), but a disconnecting caller does not yet cancel the attempt.
- **Enterprise proxy and private certificate authority support** is a future,
  explicit capability, outside this slice. Tracked in #525; nothing implemented.
- **Platform.** The tests were run locally on Windows with the root virtual
  environment; CI ran them on Linux, the packaged runtime's platform, and passed.

## Carried forward

Accepted as documented limitations, not closure blockers: live-provider
compatibility; DNS and certificate failure classification offline; multi-worker
start-up (each worker process builds its own context; not tested); cancellation and
capture (slice 6). Enterprise proxy and private CA support: #525.

## Not done, by design

Anthropic, Groq, NVIDIA NIM, OpenRouter and native Ollama routes, prices, capture,
explicit product cancellation, product integration, deployment and live inference.
