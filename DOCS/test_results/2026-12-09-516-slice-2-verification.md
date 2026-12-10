---
title: "Gateway slice 2 (completion route and OpenAI-compatible transport): verification"
date: 2026-12-09
type: test-result
status: current
summary: "Offline, against a mock provider on loopback: 382 new tests pass (793 gateway tests, 1,025 in the llm_service suite); ruff clean; whole-project Pyright unchanged at 637 errors; 28 deliberate breaks of the new code all caught. No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 2](/specs/022-tool-capable-gateway/slice-2-openai-transport.md)"
  - "[Slice 1 verification](/DOCS/test_results/2026-12-08-516-slice-1-verification.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 2: verification

**Outcome:** implemented and verified offline; awaiting owner review. Not merged.

Part of #516, Phase 6 workstream A, under the owner's authorization of
2026-12-09 for this slice only. Every request in these tests goes to a mock
provider on the loopback interface; the per-test guard refuses every other
connection and name lookup. Credentials are synthetic. No live inference, no
provider spending, no deployment, no container recreation.

## Results

| Check | Result |
|---|---|
| New tests (7 files, `llm_service/tests/gateway/`) | 382 passed |
| All gateway tests | 793 passed, 1 skipped (POSIX file modes, skipped on Windows) |
| Full `llm_service` suite | 1,025 passed, 2 skipped (643 before slice 2) |
| Ruff, `llm_service/src` and `llm_service/tests` | clean |
| Pyright, whole project | 637 errors before and after; 561 files before, 574 after (the new files); no file's count changed |
| Deliberate breaks of the new code | 28 tried, 28 caught (one needed a new test first, below) |
| CI (Linux), all five required checks on `34e7a3c` | lint, unit-tests, integration-tests, bounded-memory and frontend-contract passed |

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

## Found while building, and decided

- **The TLS context cost 260 to 590 ms per call, blocking the event loop and eating
  the call's deadline.** It showed as a flaky timeout test. One verifying context
  (the bundled certificate authorities, no environment) is now built on first use
  and reused. It is the gateway's own object; no library setting changes. **Limit:**
  the context is not built at start-up, so the first completion after a process
  starts still builds it inside that call: on the event loop (blocking it for that
  time) and within the call's deadline. Later calls do not.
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
  explicit capability, outside this slice.
- **Platform.** The tests were run locally on Windows with the root virtual
  environment; CI ran them on Linux, the packaged runtime's platform, and passed.

## Not done, by design

Anthropic, Groq, NVIDIA NIM, OpenRouter and native Ollama routes, prices, capture,
explicit product cancellation, product integration, deployment and live inference.
