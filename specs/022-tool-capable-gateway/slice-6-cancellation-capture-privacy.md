# Slice 6 · Cancellation, provider capture and privacy

Part of #516, specification 022, Phase 6 workstream A. **Specification approved by the
owner on 2026-12-11** (decisions D1 to D10 and requirements C1 to C4 below). Implementation
is authorized for S6-1 to S6-4, test first, once this specification is merged (PR #532).
The implementation PR is a separate draft and is **not merged without owner acceptance**.
No deployment, container recreation, live inference or provider spending.

## Approved decisions

| # | Decision |
| --- | --- |
| D1 | Caller disconnection is the cancellation signal. |
| D2 | Existing `provider_attempt` evidence semantics; nothing is added to the envelope. |
| D3 | No cancellation endpoint and no provider-side kill guarantee. |
| D4 | Existing operator-wide capture precedence (`LLM_PROVIDER_CAPTURE_DIR`, then the per-request path). |
| D5 | An optional `X-LLM-Capture` header, on authenticated gateway completions only. |
| D6 | Canonical `true`/`false` handling. A malformed, ambiguous or repeated value does not enable per-request capture, and is not an error. |
| D7 | Best-effort, bounded partial records. |
| D8 | The existing operator-controlled capture storage, redaction, retention and access mechanisms. |
| D9 | Capture is never a dependency of ordinary inference or accounting. |
| D10 | No new mandatory request or response member, header, route or error code. |

## Caller and gateway contract

PeriAgent cancels an outstanding `POST /v1/chat/completions` by closing its HTTP request.
Request-body consumption has one owner. After reading the body, the gateway must observe an
ASGI disconnect while the provider call is running, cancel the exchange, await cleanup and
release its transport. A disconnect observed before transmission prevents the send. If
completion races disconnect, exactly one path finalizes the attempt. There is no
cancellation endpoint, persistent job or provider-side stop guarantee.

| Evidence available to PA-05b | Runtime consequence |
| --- | --- |
| Gateway reports `not_sent` | Release the inference reservation. |
| No gateway reply, including local task cancellation or deadline | Record `possibly_sent` and retain the conservative reservation. Closing a socket cannot prove the provider stopped or waived billing. |
| Gateway reports a provider status | Record `response_received` even for a provider error. Reconcile only from the accepted usage contract and the price already fixed in the pin. Keep the conservative reservation when authoritative usage is unknown. |

PA-05b must propagate run cancellation to the HTTP client and stop scheduling further turns
or executing tool calls from a late reply. A caller-side timeout, missing capture, missing
usage or a provider 4xx cannot establish zero cost. Per-run accounting, deadline selection
and duplicate-call prevention stay in the runtime. The gateway's one-attempt guarantee
applies separately to each submitted HTTP request.

### C1 · Dispatch authorization

- The final dispatch authorization (`pins.authorize_dispatch`, synchronous, immediately
  before the send) and the verified connection snapshot are preserved unchanged. The
  disconnect watcher must not introduce a suspension between that authorization and the
  start of the send, or any other race that would weaken the authorization guarantees.
- A disconnect observed before transmission prevents the send (`not_sent`, zero requests).
- A cancellation after possible transmission does not establish zero cost
  (`possibly_sent`, or `response_received` once a status has been seen).
- Exactly one finalization, at most one provider attempt and complete transport cleanup
  (response closed, client closed, no surviving task) on every ordering of completion,
  deadline and disconnect.

## Capture and privacy

Both existing capture modes apply to gateway completions. A configured
`LLM_PROVIDER_CAPTURE_DIR` is operator-wide capture. Otherwise an authenticated caller must
send `X-LLM-Capture: true` and the operator must permit it
(`LLM_PROVIDER_CAPTURE_PER_REQUEST`, default enabled), which writes under
`LLM_PROVIDER_CAPTURE_RUNTIME_DIR` (default `/runtime/provider-capture`).

| Global directory | Per-request switch | `X-LLM-Capture` | Effective gateway behavior |
| --- | --- | --- | --- |
| Configured | Either | Omitted, false, true, malformed or repeated | Attempt capture in the global directory. |
| Unset | Enabled | Exactly one canonical `true` | Attempt capture for this call in the runtime directory. |
| Unset | Enabled | Omitted, `false`, malformed, ambiguous or repeated | No record. |
| Unset | Disabled | Any value | No record. Inference proceeds. |

- The header is read only after caller authentication, only on gateway completions, and is
  never forwarded to a provider or copied to the next turn. The `/generate` parser keeps its
  own behavior.
- Records cover the gateway-owned HTTP exchange: tool definitions, tool calls, the raw finish
  reason and the usage source when observable, the observed status and phase. Unobserved
  fields are absent or unknown, never inferred. No provider metadata probes and no replay.
  A cancelled attempt may leave an incomplete record or none. A capture record is never a
  billing ledger.
- Capture failure, quota exhaustion and truncation never change caller-visible behavior,
  deadline, request bytes or the one-attempt guarantee. No capture identifier, readback or
  receipt is returned.

### C2 · Diagnostic isolation

- Capture serialization, filesystem access, quota checks, pruning and writes must not
  indefinitely block the asynchronous inference path, cancellation or any existing
  deadline. A stalled capture writer is a required test.
- Outstanding diagnostic work is bounded in count and in size. Repeated calls must not
  accumulate abandoned tasks or unbounded work. When the bound is reached, diagnostic work
  is dropped, never queued.
- Existing mechanisms are reused. There is no persistent queue, separate service or
  unbounded background-task mechanism.
- The precise behavior and limits (the bound, what is dropped, that a dropped or failed
  record is indistinguishable from capture being off) are documented for operators.

### C3 · Authentication material exclusion

- The caller token, admin secret, signed pin, signing and fingerprint keys, provider
  authentication headers and credential-bearing addresses that are not needed are excluded
  **structurally**, by never being placed in the record, before serialization.
- The existing credential scrubbing is applied as defense in depth to retained content and
  provider echoes.
- If safe construction of a record fails, the record is dropped.
- The documented #511 limitations stand. The gateway does not claim that arbitrary content
  is secret-free: continuation data, tool arguments and tool results can be sensitive even
  after configured credentials are removed.

### C4 · Operational capture policy

- Operator-wide capture takes precedence. Omitting or sending a false `X-LLM-Capture` cannot
  override an active global policy.
- There is no caller veto and no discovery API in this slice. `GET /v1/gateway/limits` and
  the pin do not report capture.
- The default packaged deployment must not enable operator-wide capture. A workload that
  requires capture to remain disabled needs operator assurance for the actual deployment and
  its configuration-change boundary, or the content must be withheld.
- Integration requirement for PA-06 and PA-07. Ordinary PA-05b requests omit the header.

Capture can contain proprietary messages, tool schemas, arguments, tool results, replies and
continuation data. Sending these to an operator with capture enabled is disclosure into that
operator's capture store, which the runtime must treat as such. Capture data stays in the
operator's storage and access boundary and is not copied into runtime logs, diagnostic tool
transcripts or automatic issue reports.

Ordinary logs may contain model, pin ID, status, attempt classification and sizes. Tokens,
signed pins, authorization headers, configured credential values, messages, tool data and
continuation stay out of logs and error replies, including echoed provider errors and
cancellation exceptions.

## Preserved and retained

- All previously agreed W1 to W7 interface semantics, and every authorization, routing,
  pricing, usage, finish-reason and provider-attempt guarantee of slices 1 to 5. Ask,
  `/generate` and summarization are unchanged.
- **Slice 4 native Ollama rule retained.** Usage is always `source: "unknown"` with the
  stated counts kept, and the live-validation requirements in
  [slice-4-native-ollama.md](slice-4-native-ollama.md) remain outstanding.
- **Caller-token provisioning (PA-05b/PA-06).** A *generated* token is the single file
  `caller-token` in the token directory (43 characters of unpadded base64url, mode 0644, in
  a dedicated read-only volume). An *explicitly supplied operator token* is
  `LLM_GATEWAY_TOKEN`, any non-blank value, takes precedence, and creates no file. A runtime
  that reads the file must not assume the file exists or has the generated format when an
  operator supplied the token.
- The PA-05b prerequisites (its separate contract and accounting) do not wait for every
  capture-storage mechanic.

## Plan, tasks and acceptance

All offline against mocks, with the existing network guard. All six adapters (`openai`,
`nvidia_nim`, `groq`, `openrouter`, `anthropic`, `ollama`) are exercised.

| Task | Offline acceptance evidence required |
| --- | --- |
| S6-1. Disconnects at the HTTP boundary, wired to the existing transport. | Barriers before send, after request receipt, after response headers and at completion. The mock observes zero or one request as appropriate and closure of the active connection. No leaked watcher or exchange and no second finalization. A connected caller is not cancelled prematurely. The whole-call deadline holds independently, including with a trickling response. C1: the dispatch authorization is still the last step before the send, with no suspension added. |
| S6-2. Bounded capture on the same exchange. | On all six routes compare capture off and on for success, 429, 500, redirect, timeout, hang-up, refused connection and cancellation: exact mock count, attempt classification, provider status and unchanged request and response. Reject every non-mock connection. Unwritable storage, quota, truncation, retention and **a stalled writer** (C2), with a bound on outstanding diagnostic work and no accumulated tasks. All header and global combinations in the table, malformed and repeated headers, concurrent calls. |
| S6-3. Disclosure boundaries and Ask isolation. | Distinct synthetic markers for content, credentials, authorization, pin, continuation and tool fields, including custom credential headers and provider echoes. Scan logs, error bodies, paths and records on success, refusals, echoes and cancellation. Records hold only permitted fields, none with capture off, and authentication material is absent even with capture on (C3). A failed safe construction drops the record. No cross-call content or header propagation on concurrent calls. A same-process `/generate` request is identical before and after a gateway call. |
| S6-4. PA-05b handoff. | A mock-only caller decision table and traces for pre-send refusal, ambiguous disconnect and a response with unknown usage. Cancellation prevents the next tool or turn, a missing reply retains the reservation, capture availability never decides accounting. The Slice 4 validation items stay explicit. Operator documentation for C2 and C4. |

Verification at the end: complete gateway and service suites, Ruff, Pyright comparison
against the baseline (scoped and whole project by hand, then the scoped `SKIP=pyright`
exception for #516 only, never `--no-verify`) and targeted deliberate-break checks. The
previously documented native Windows loopback privacy-fixture timeout is not investigated.

PA-05b observations above are integration requirements derived from the gateway contract.
This document does not attest to behavior in the separate PeriAgent repository.

References: [parent specification](spec.md), [Slice 4 PA-05 requirements](slice-4-native-ollama.md),
[Slice 5 pricing boundary](slice-5-declared-prices.md),
[#516](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/516).

## Outcome

Delivered, merged with PR #533 (accepted by the owner at 43c7c6a, merge commit 98bf6eb, 2026-12-12). The statements above that the implementation is unmerged describe the
state when the specification was approved. Accepted with it: one capture writer in place
of two, a best-effort installation-wide storage quota, capture pausing while storage is
stalled, pending or incomplete records lost at shutdown, no finalization after `SIGKILL`
or process failure, and unchanged shutdown behavior for Ask's own capture
([verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md)). Offline only;
[what remains](plan.md#after-the-six-slices-not-verified).
