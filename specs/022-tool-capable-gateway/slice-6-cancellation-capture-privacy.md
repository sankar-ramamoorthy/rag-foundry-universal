# Slice 6 review draft · Cancellation, provider capture and privacy

Part of #516, specification 022. Proposed for owner review. Implementation requires separate approval.

## Caller and gateway contract

PeriAgent cancels an outstanding `POST /v1/chat/completions` by closing its HTTP request. Request-body consumption has one owner. After reading the body, the gateway must observe an ASGI disconnect while the provider call is running, cancel the exchange, await cleanup and release its transport. A disconnect observed before transmission prevents the send. If completion races disconnect, exactly one path finalizes the attempt. This proposal adds no cancellation endpoint, persistent job or provider-side stop guarantee.

| Evidence available to PA-05b | Runtime consequence |
| --- | --- |
| Gateway reports `not_sent` | Release the inference reservation. |
| No gateway reply, including local task cancellation or deadline | Record `possibly_sent` and retain the conservative reservation. Closing a socket cannot prove the provider stopped or waived billing. |
| Gateway reports a provider status | Record `response_received` even for a provider error. Reconcile only from the accepted usage contract and the price already fixed in the pin. Keep the conservative reservation when authoritative usage is unknown. |

PA-05b must propagate run cancellation to the HTTP client and stop scheduling further turns or executing tool calls from a late reply. A caller-side timeout, missing capture, missing usage or a provider 4xx cannot establish zero cost. Keep per-run accounting, deadline selection and duplicate-call prevention in the runtime. The gateway's one-attempt guarantee applies separately to each submitted HTTP request.

## Capture and privacy

Proposed for review: honor both existing capture modes. A configured `LLM_PROVIDER_CAPTURE_DIR` enables operator-wide capture. Otherwise an authenticated caller must explicitly request capture with `X-LLM-Capture` and the operator must permit it through `LLM_PROVIDER_CAPTURE_PER_REQUEST`. Reuse the existing runtime capture directory, redaction, per-record limit, total limit and retention. PA-05b should omit the header during ordinary runs. An explicit diagnostic request applies to one call and must never be forwarded to a provider. Proposed scope is the existing gateway-owned HTTP exchange. Record the route's tool definitions, tool calls, raw finish reason and usage source when observable. Preserve unknown values. Capture failures, quota exhaustion and truncation must preserve caller-visible behavior, deadline, request bytes and the one-attempt guarantee. No provider metadata probes or replay. A cancelled attempt may leave incomplete evidence. Capture records are never a billing ledger.

Capture can contain proprietary messages, tool schemas, arguments, tool results, replies and continuation data. The runtime must treat sending these to an operator with capture enabled as disclosure into that operator's capture store. PA-05b cannot promise payload-free retention from the gateway's default alone. Establish the operator's capture configuration before sending sensitive workloads. Keep capture data in the operator's existing storage and access boundary. Do not copy it into runtime logs, tool transcripts for diagnostics, or automatic issue reports.

Ordinary logs may contain model, pin ID, status, attempt classification and sizes. Tokens, signed pins, authorization headers, configured credential values, messages, tool data and continuation must stay out of logs and error replies, including echoed provider errors and cancellation exceptions. Exclude authentication material from capture even when content capture is enabled. Existing credential scrubbing has documented limits (#511). Arbitrary secrets embedded in user content remain sensitive capture content.

## Plan, tasks and acceptance

| Task | Offline acceptance evidence required for review |
| --- | --- |
| S6-1. Exercise disconnects at the HTTP boundary before wiring cancellation to the existing transport. | Use synchronization barriers before send, after request receipt, after response headers and at completion. The mock observes zero or one request as appropriate and closure of the active connection. No leaked watcher, exchange or second finalization. Test a connected caller to rule out premature cancellation. Verify the whole-call deadline independently. |
| S6-2. Attach bounded capture to that same exchange. | On all six supported routes compare capture off and on for success, 429, 500, redirect, timeout, hang-up, refused connection and cancellation. Assert the exact mock count, attempt classification, provider status and unchanged request and response semantics. Reject every non-mock connection. Exercise unwritable storage, quota, truncation and retention using synthetic data. |
| S6-3. Verify disclosure boundaries and Ask isolation. | Seed distinct synthetic markers for content, credentials, authorization, pin, continuation and tool fields. Scan logs and error bodies on success, refusals, provider echoes and cancellation. Inspect persisted records for only the permitted capture fields and verify no record with capture disabled. Exercise global capture and per-request capture allowed, denied and omitted on concurrent calls; confirm no cross-call content or header propagation. Compare a same-process /generate request before and after a gateway call. |
| S6-4. Document PA-05b handoff. | Supply a mock-only caller decision table and traces for pre-send refusal, ambiguous disconnect and response with unknown usage. Show that cancellation prevents the next tool/turn, missing replies retain reservations and capture availability never decides accounting. Keep the outstanding Slice 4 native Ollama validation items explicit. |

Review decisions requested under #516 cover disconnect as the cancellation signal, operator-controlled opt-in scope and the capture representation of partial attempts. PA-05b observations above are integration requirements derived from the gateway contract. This draft does not attest to behavior in the separate PeriAgent repository.

References: [parent specification](spec.md), [Slice 4 PA-05 requirements](slice-4-native-ollama.md), [Slice 5 pricing boundary](slice-5-declared-prices.md), [#516](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/516).
