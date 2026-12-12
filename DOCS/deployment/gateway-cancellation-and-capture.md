---
title: "Gateway cancellation and capture: what happens and what to configure"
date: 2026-12-11
type: deployment-guide
status: current
summary: "Operator guidance for the tool-capable gateway's caller-disconnect cancellation and diagnostic capture (spec 022 slice 6): what a disconnect does and does not prove, who can turn capture on, what a record holds, how diagnostic work is bounded and dropped, and why the default deployment must not enable operator-wide capture."
tags: [llm-service, gateway, capture, privacy, operations, phase-6]
related:
  - "[Slice 6 specification](/specs/022-tool-capable-gateway/slice-6-cancellation-capture-privacy.md)"
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
  - "[Slice 6 verification](/DOCS/test_results/2026-12-11-516-slice-6-verification.md)"
---

# Gateway cancellation and capture

Requirements: FR-010, FR-023 and FR-058 to FR-061 of
[spec 022](/specs/022-tool-capable-gateway/spec.md); decisions D1 to D10 and
requirements C1 to C4 in the
[slice 6 specification](/specs/022-tool-capable-gateway/slice-6-cancellation-capture-privacy.md).

## Cancellation

A caller cancels a `POST /v1/chat/completions` by closing its HTTP request. The gateway
then stops the provider exchange, closes its connection to the provider and finishes the
call once. There is no cancel endpoint.

| When the caller goes away | What the gateway records (log, and capture if on) | Caller's own evidence |
| --- | --- | --- |
| Before the request is sent | `not_sent`; the provider receives nothing | none |
| After sending began, no status yet | `possibly_sent` | no reply |
| After the provider's status arrived | `response_received` with that status | no reply |

- **A disconnect is not proof of zero cost.** The provider may finish and bill after the
  gateway hangs up. The gateway has no provider job id and no kill request.
- A call that finishes at the same moment is finalized once, one way or the other.
- A dispatched call cancelled by something else (a service shutdown, say), alone or
  together with a disconnect, is logged once with `outcome=cancelled` and the same attempt
  classification, and then stays cancelled. Nothing is logged if the process is killed
  (`SIGKILL`) or fails.
- A departed caller gets no reply; the gateway's log line is the only record.
- The final dispatch authorization (expiry, revocation, approval) is unchanged and still
  runs immediately before the send. The disconnect watcher is a separate task that cannot
  run between that check and the send.
- The call's deadline is independent and still bounds the whole attempt.

## Capture

Capture writes one JSON record per call that reached dispatch, into the same store and
under the same limits the model service uses for `/generate`
(`LLM_PROVIDER_CAPTURE_MAX_BYTES`, `LLM_PROVIDER_CAPTURE_MAX_TOTAL_BYTES`,
`LLM_PROVIDER_CAPTURE_RETENTION_DAYS`; directories 0700 and files 0600 on POSIX).

### Who can turn it on

| `LLM_PROVIDER_CAPTURE_DIR` | `LLM_PROVIDER_CAPTURE_PER_REQUEST` | `X-LLM-Capture` on the call | Result |
| --- | --- | --- | --- |
| set | any | anything | recorded in that directory |
| unset | on (default) | exactly one `true` | recorded under `LLM_PROVIDER_CAPTURE_RUNTIME_DIR` (default `/runtime/provider-capture`) |
| unset | on | omitted, `false`, `1`, `yes`, empty, repeated, comma-joined | not recorded; no error |
| unset | `0`, `false`, `no`, `off` | anything | not recorded; no error |

- **Operator-wide capture wins.** A caller cannot opt out of it by omitting the header or
  sending `false`. There is no veto and no way to ask whether capture is on: neither the
  pin nor `GET /v1/gateway/limits` says. A call that is not recorded looks the same whether
  capture is off, the write failed or the diagnostic work was dropped.
- The header is read only after the caller token is accepted, only on gateway completions,
  and is never sent to a provider. The parsing is stricter than `/generate`'s on purpose.
- The caller token gives no access to the capture store.

### Do not enable operator-wide capture in the default deployment

The packaged deployment must leave `LLM_PROVIDER_CAPTURE_DIR` unset. Operator-wide capture
stores every prompt, tool schema, tool argument, tool result, reply and continuation value
of every caller. Enable it only on a deployment whose users know it, and keep the store
inside the access boundary you would give the prompts themselves.

If a workload requires that capture stays off, the caller cannot verify that. Get the
operator's assurance for the actual deployment, including who can change its configuration
and how fast, or do not send that content. Ordinary runtime requests omit the header.

### What a record holds

The model, provider, connection name and pin identifier; the request body the gateway sent
(which carries messages and tool definitions) and the provider's reply body; the provider's
status; the attempt classification; the raw finish reason, usage source and tool calls when
the reply was understood. A cancelled or failed call keeps only what was observed: nothing
is filled in. A record is never a billing ledger.

A record is built from named fields, so it never receives the caller token, the admin
secret, the pin, a signing or fingerprint key, the provider's request headers (including
its API key) or the provider's address. The existing credential scrubber then runs over the
whole record, which also covers a provider echoing a key. If building or scrubbing fails,
the record is dropped.

**Limits.** Scrubbing finds configured credentials and credential-like environment values
(see #511); it cannot recognize a secret a user typed into a message or a tool result, so
message content, tool arguments, tool results, reasoning and continuation data are in the
records as they were exchanged and are sensitive. POSIX modes do not give equivalent
protection on Windows or a shared volume. Retention is pruned when a record is written, not
on a clock; zero days turns pruning off.

### Diagnostics never hold up a call

Serialization, scrubbing, directory creation, quota checks, pruning and the write run on
one private thread. The call hands over a small record of what it saw and does not wait,
so a slow or stuck disk cannot delay a reply, a deadline or a cancellation.

- At most 4 records, waiting ones included, are outstanding, holding at most 64,000,000
  bytes of request and reply data. A record offered beyond that is dropped and counted; it
  is not retried. The byte figure bounds those bodies only. It is **not** a bound on process
  memory: serializing and scrubbing a record makes further copies that are not counted.
- A stuck write holds the one writer. Up to three more records wait in memory and the rest
  drop until the write returns, so **gateway capture stops while storage is stuck**. There
  are no background tasks and no persistent queue.
- **Shutdown.** A stuck write does not keep the service from exiting. At a normal exit,
  outstanding records get one second; the rest are discarded, and a write cut off part way
  can leave an incomplete, unparseable JSON file that still counts toward the total size.
  An exit by signal or a kill can discard records without that second. A filesystem call
  stuck in uninterruptible kernel I/O can still delay the operating system's reaping of the
  process; no service setting changes that.
- **The total size is a threshold, not a hard bound.** `LLM_PROVIDER_CAPTURE_MAX_TOTAL_BYTES`
  is checked before each write. The gateway's single writer cannot race itself, but
  `/generate` captures (which can write concurrently) and any other process sharing the
  directory check independently, so the store can exceed the limit by about one record
  (at most `LLM_PROVIDER_CAPTURE_MAX_BYTES`) for each other write in flight. An exact
  installation-wide quota would need coordination across all writers, which this slice does
  not add.
- A full store skips the record and the call goes on. A record over `LLM_PROVIDER_CAPTURE_MAX_BYTES` drops its bodies first and says so in
  an `omitted` member, keeping hashes and sizes.

## What this does not do

No cancellation endpoint, provider-side stop, billing proof, capture receipt or readback,
caller veto, discovery API, retry, fallback or new provider traffic. `/generate`, Ask and
summarization are unchanged. Native Ollama usage stays `source: "unknown"` (with the stated
counts) until the live-validation items in the
[slice 4 specification](/specs/022-tool-capable-gateway/slice-4-native-ollama.md) are met.
