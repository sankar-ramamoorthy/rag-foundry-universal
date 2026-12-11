# Slice 4: native Ollama adapter

**Status: delivered. Implemented and verified offline 2026-12-11 (commit 8673cbe),
corrected after the owner's source review (a45c0ed), merged with PR #529 (c1f6b8a, 2026-12-11).** Specification approved with the owner's decisions of
2026-12-11 (below), implemented test first. Verification:
[2026-12-11-516-slice-4-verification.md](/DOCS/test_results/2026-12-11-516-slice-4-verification.md).
Part of #516, spec 022. Plan and tasks: [plan.md](plan.md),
[tasks.md](tasks.md). Baseline: main at a730673 (slice 3 merged, PR #526). Builds on
[slice 2](slice-2-openai-transport.md) and [slice 3](slice-3-provider-routes.md);
read them first. The live-validation items below remain open.

## Scope

`POST /v1/chat/completions` served for the pinned provider `ollama`: the gateway
builds the native chat request (`POST <address>/api/chat`, `stream: false`) itself
on its own transport and reads the native reply (spec 022 FR-042). This is the
last route in the initial scope; after it every provider in the spec's list is
served, all checked offline against loopback mock providers. No live inference, no
provider spending, no deployment, no container recreation.

Not in this slice: prices and money limits (slice 5), capture, privacy checks and
explicit cancellation (slice 6), streaming, images and other non-text content,
JSON schema mode (FR-013), the generate API (FR-012), any model-detail, listing or
other Ollama request (FR-040), changing Ask or the model library's Ollama
handling, and product integration. A provider not listed in this and earlier
slices still gets 422 `unsupported_provider` with nothing sent.

## What is already in place (no change needed)

- The built-in local Ollama approval (FR-026): provider `ollama`, a local host on
  port 11434, not a cloud tag. Withdrawable, survives restarts.
- Pin settings for Ollama (`pins.py`): `reasoning: off` and `context_window` are
  accepted only for kind `ollama`; the context ceiling applies.
- The provider key `ollama` (the registry spelling `ollama_chat` already maps to
  it), the fingerprint (no API version, so no existing Ollama pin changes), the
  one-attempt owned transport, bounded and decoded replies, the error envelope.
- The adapter table in `completions.py` and the per-route continuation lookup
  (`profiles.continuation_of`): this slice adds one entry to each.

## Design

New module `llm_service/src/gateway/ollama_route.py` with `build` and `interpret`
in the shape of the other adapters, registered as `ADAPTERS["ollama"]`. Nothing
under `src/core` or `src/api` changes, and Ask's Ollama calls are untouched.

### Request

| Part | Rule |
| --- | --- |
| URL | The connection's address plus `/api/chat`. An address that already ends in `/api` or `/api/chat` is refused as not usable (no guessing), nothing sent. |
| Model | The pinned route minus its provider prefix (`ollama/` or `ollama_chat/`), tag kept (`qwen3:4b`). The pinned model is the model sent. |
| Body | `model`, `messages`, `stream: false`, `tools` when given, `format: "json"` for `json_object`, and an `options` object. `json_schema` stays refused. No `keep_alive`, no `raw`, no `template`. |
| `options` | `temperature` and `top_p` and `seed` when the pin sets them; `num_predict` is always the call's `max_tokens` (a positive whole number); `num_ctx` only when the pin sets `context_window` (D4). |
| Reasoning | `default` sends no `think` field; `off` sends `think: false`. |
| Headers | `Content-Type: application/json`, `Accept`, `Accept-Encoding: gzip`, the gateway's user agent, the registry entry's own headers, and credentials as decision D2 says. No other header. |
| Never used | `OLLAMA_API_BASE` (the address comes from the pin), `OLLAMA_API_KEY` (D2), `/api/show`, `/api/tags` or any model discovery, any second request. |

### Message translation

| Foundry message | Native Ollama message |
| --- | --- |
| system, user | `{role, content}` |
| assistant text | `{role: "assistant", content}` plus `thinking` from the continuation |
| assistant tool calls | `tool_calls: [{function: {name, arguments}}]`; `arguments` is the JSON text parsed to an **object**; anything else is refused before sending |
| tool result | `{role: "tool", content, tool_name}` where `tool_name` is the name of the call it answers |

V1 uses the documented name-based native protocol (D1): the request carries no call
identifier, so pairing is by position and name. The gateway keeps the neutral
contract's identifiers on its own side only, to validate. In the turn after an
assistant message with tool calls, the tool results must appear **in the order of
the calls**, one per call, and each must answer the call at its position. A result
with no call, a call with no result before the next turn or at the end, a result
out of order, a result twice, and duplicate identifiers are refused before sending;
nothing is repaired, reordered or guessed (the Anthropic rule set, plus order).
`name` is refused except on a tool message that names the function called. No
conversation state is kept on the server. Identifiers are never sent to Ollama in
V1.

### Reply

A 200 whose body is one JSON object with `done: true`, a `message` object with
`role: "assistant"`, and no non-null top-level `error`.

| Part | Rule |
| --- | --- |
| Text | `message.content`, a string (empty allowed when there are tool calls). |
| Tool calls | `message.tool_calls[].function.{name, arguments}`: `name` non-empty text, `arguments` an object, returned as JSON text. A valid provider-supplied `id` (non-empty plain text of bounded length) is preserved; otherwise the gateway assigns `ollama_call_<token>_<n>` (n is the position, from 0; the token is 64 random bits drawn once per response, so a later response never repeats it). **Identifiers are unique within the reply, including a synthetic one colliding with a supplied one** (the synthetic id is made unique by a suffix; a duplicate among supplied ids is a controlled `provider_error`, never repaired) **and across the turns of one conversation**, because the request that carries every turn is validated as a whole (see the review correction below). Pairing uses them; they are not sent back (D1). |
| Continuation | `message.thinking`, text, returned unchanged as `foundry.continuation.thinking`; sent back unchanged as `thinking` on the assistant message it came with (D3). Absent, null and empty are none; any other non-text value is a controlled `provider_error` (the slice 3 rule), and the existing Unicode, size and privacy checks apply. The gateway never enables reasoning beyond the pin: `think` is `false` for `off` and absent for `default`. |
| Finish | `done_reason` `stop` is `stop`, or `tool_calls` when the message carries calls; `length` is `length` and **beats a tool call** (truncation precedence, FR-016); any other or missing value is null. The original is kept in `foundry.provider_finish_reason`. |
| Usage | **Always `source: "unknown"` in V1, with the stated counts kept** (decision D6): `input_tokens` is a well-formed `prompt_eval_count`, `output_tokens` a well-formed `eval_count`; a missing, malformed, negative, fractional or boolean count is null, never zero. `prompt_eval_cached_count` is not reported and is never added or subtracted: the documentation does not say whether `prompt_eval_count` includes it. Nothing is estimated and no total is derived. |
| Errors | A non-2xx reply is a `provider_error` with `provider_status`; the body, including Ollama's `error` text, is never returned (the sanitized envelope). A 200 that is not valid JSON, is several JSON objects (a streamed reply), has `done` not true, or carries a non-null `error` beside a message is a controlled `provider_error`, `response_received`, usage kept if stated. |
| Overflow | **No overflow signal is claimed** (D5). A non-2xx reply, including a 400, is the sanitized `provider_error`; Ollama's error text is never returned or interpreted. |

## Owner decisions (2026-12-11)

1. **D1. Tool-call identity and order.** Neutral-contract identifiers and ordered
   native tool-result translation, as in the message translation table. Valid
   provider-supplied identifiers are preserved, synthetic ones are assigned when
   absent, and uniqueness holds including synthetic against supplied. Duplicate,
   missing, unmatched and out-of-order results are refused, not repaired. Current
   upstream Ollama source has an optional `ToolCall.ID` and `Message.ToolCallID`,
   while the documented native examples use `tool_name`, so this slice does **not**
   claim that any Ollama version lacks identifiers; V1 uses the documented
   name-based protocol as its compatibility baseline, and version-dependent
   identifier support is a live-validation consideration. No server-side
   conversation state.
2. **D2. Credential isolation.** `OLLAMA_API_KEY` is never read: not for the standard
   local server and not for another endpoint. A secured custom or remote endpoint
   uses what the registry entry for that connection configures: its credential
   headers or its own key (`resolved.api_key`), sent as `Bearer`. No key is required
   at any address. A user name or password in the address is refused (no Basic
   substitution). Credential privacy, approval and fingerprint safeguards are
   unchanged (credential header values stay out of the fingerprint, as before).
   Ollama Cloud support is **not** part of this slice and is deferred: no
   environment-key handling for `ollama.com` is added, and no accepted contract
   requires it (FR-026 only keeps cloud tags out of the built-in local approval).
3. **D3. Continuation.** Native key `thinking`, as in the reply table. Reasoning
   `default` omits `think`; `off` sends `think: false`; no other value is sent.
4. **D4. Context window.** `options.num_ctx` only when the pin explicitly sets
   `context_window`. No invented size, no `/api/show` or other metadata or model
   discovery. **The configured context window does not guarantee that Ollama keeps
   every supplied message**: silent truncation or context shifting, and the
   version-dependent controls for them, need live verification. No truncation
   control is sent or claimed in this slice.
5. **D5. Overflow.** No `context_exceeded` from native Ollama without an established
   reliable signal; the sanitized `provider_error` envelope is used.
6. **D6. Usage accounting.** Reviewed 2026-12-11 against the documentation of
   `/api/chat` and the usage page (below). The docs define `prompt_eval_count` as
   the number of tokens in the prompt and `prompt_eval_cached_count` as the number
   of prompt tokens read from the cache, and **do not say whether the first
   includes the second**; the `/api/chat` example omits the cached count, so its
   presence depends on version and path. Therefore usage from this route is never
   labelled `provider` in V1: the stated counts are kept and `source` is `unknown`,
   so the runtime's own conservative charge for a call whose usage is unknown
   applies (FR-015; the runtime owns cumulative budgets). Nothing is double-counted,
   no total is derived, and the cached count is not reported as a breakdown,
   because a breakdown asserts it is part of the input total. This is revisited
   only after live validation shows the installed version's semantics.

### Documentation reviewed

[Ollama usage](https://docs.ollama.com/api/usage.md) and
[chat API](https://docs.ollama.com/api/chat.md), read 2026-12-11:

- `prompt_eval_count`: "How many input tokens were in the prompt";
  `prompt_eval_cached_count`: "How many prompt tokens were read from the cache";
  `prompt_eval_duration` covers the uncached tokens; `eval_count` is the output
  tokens. Inclusion of cached tokens in `prompt_eval_count` is not stated.
- `done_reason` is a plain string with no list of values (only `stop` appears in
  the examples): `stop` and `length` are mapped, anything else is null with the
  original kept.
- The response `message` role is `assistant`; `thinking` exists "when `think` is
  enabled"; `tool_calls[].function.arguments` is an object; the documented
  `ToolCall` schema has no `id`. The documented request message schema lists
  `role`, `content`, `images` and `tool_calls`, **not** `thinking`, `tool_name` or
  `tool_call_id`: the name-based tool result and a returned `thinking` rest on the
  owner's reading of the native examples and upstream source, and are
  live-validation items.
- `think` is a boolean, a model-defined string or null; `stream` defaults to true
  (the gateway always sends false); `format` may be `json` or a schema (only
  `json` is used); `num_ctx` is "context length size (number of tokens)";
  `num_predict` is the maximum tokens to generate.
- Error replies and context overflow or truncation are not documented.

## Acceptance criteria (offline, loopback mocks)

Slice 2 and 3 criteria still pass unchanged. For the `ollama` route:

1. **Wire request.** The exact body: model without prefix, messages, `stream:
   false`, tools, `format`, `options` with the pin's settings and `num_predict`,
   `think: false` only for `reasoning: off`, no `keep_alive`; path `/api/chat`; no
   other request ever (a test fails on any request to another path).
2. **Address.** An address ending in `/api` or `/api/chat` is refused, nothing
   sent; the routing inputs sent equal the fingerprinted ones; a changed address or
   header is `pin_connection_changed`; the fingerprint of an Ollama pin is the same
   as before this slice.
3. **Credentials (D2).** `OLLAMA_API_KEY` set in the environment is never sent, to
   the standard local address or to any other; a registry credential header or the
   entry's own key is sent as configured; no key is required at any address; a user
   name or password in the address is refused with nothing sent; no secret in any
   reply or log; a rotated credential header value does not change the fingerprint.
4. **Settings and context (D3, D4).** `temperature`, `top_p`, `seed`, `context_window`
   (as `num_ctx`) and `reasoning: off` (as `think: false`) applied; `reasoning:
   default` sends no `think`; with no pinned `context_window` the request has no
   `num_ctx`; the ceilings still refuse at the pin; a value that cannot be sent is
   refused, none dropped; no truncation control is ever sent.
5. **Translation.** System, text, tool calls with object arguments, two tool
   results in order, a tool schema, tool choice as the provider can express it (a
   choice it cannot express is refused, not dropped), a final assistant message.
6. **Untranslatable sequences refused, nothing sent.** Arguments not a JSON object
   (text, a list, `NaN`, a surrogate), a result out of order, a result with no
   call, a call with no result, duplicate identifiers, empty text, a tool with
   fields the route cannot express, `json_schema`.
7. **Reply.** Text, tool calls (a valid provider id preserved, an assigned id when
   absent, unique within the reply including a synthetic id that would collide with
   a supplied one, a duplicate supplied id a controlled error), thinking
   continuation round trip, empty content with calls, `think` never sent beyond the
   pin.
8. **Finish reasons.** `stop`, `stop` with calls (`tool_calls`), `length`,
   `length` with calls (truncation wins), an unmapped and a missing reason (null,
   original kept).
9. **Usage (D6).** Every case has `source: "unknown"`: both counts, one missing,
   malformed (negative, fractional, text, boolean), absent, and a reply that also
   states `prompt_eval_cached_count` (not reported, not added or subtracted);
   stated counts kept; absent is null never zero; no cache breakdown; nothing
   estimated and no total derived.
10. **Errors.** 400, 404, 422, 429, 500, 503, a redirect and a hang-up each produce
    exactly one request and a sanitized reply with no provider text; a 400, including
    one whose text mentions a context length, is `provider_error`, never
    `context_exceeded` (D5).
11. **Malformed replies.** Invalid JSON, invalid UTF-8, empty, not an object,
    several JSON objects (streamed), `done` not true, `message` missing or not an
    assistant, tool call with no name or non-object arguments, an unpaired
    surrogate, an oversize reply, truncated gzip: controlled `provider_error`,
    usage kept if stated.
12. **Error beside a message.** A 200 with a non-null `error` and a valid message is
    refused; a null `error` still succeeds.
13. **Continuation.** Another route's key, a wrong shape, an empty value and
    malformed Unicode are refused with nothing sent; a non-text reply value is a
    controlled error with usage kept.
14. **At most one request; no ambient configuration.** Zero before transmission on
    every refusal; `OLLAMA_API_BASE`, proxy and certificate variables change
    nothing; no model-detail request.
15. **Approval.** The built-in local approval pins and serves a local Ollama; a
    cloud tag, a remote address and a withdrawn approval are refused as before.
16. **Slice 2 and 3 suites pass untouched, and Ask is unchanged.** The one slice 3
    endpoint test that used native Ollama as the example of a route without an
    adapter now removes an adapter instead (every supported provider has one, and
    an unsupported provider is refused earlier, at approval), and says why.
17. **Wording.** Provider text, codes and the model's words never appear in an
    error; Contract B envelope unchanged.

## PA-05 integration requirements (owner, 2026-12-11)

The owner accepted the slice 4 implementation and, for now, the conservative usage
classification (D6). These are the live-validation requirements recorded for PA-05
integration. **None is implemented or run in slice 4**; each needs the owner's
authorization for live inference.

1. **Usage semantics.** Establish, for the installed Ollama version, what
   `prompt_eval_count` counts and whether `prompt_eval_cached_count` is present and
   included in it: with no cache reuse, with a reused prefix and with a fully cached
   prompt, on `/api/chat` with `stream: false`.
2. **Authoritative usage.** Decide from that evidence whether authoritative provider
   usage can safely be reported, and under what conditions, before any change to
   `source: "unknown"`. Until then the conservative classification stands.
3. **Budget effect.** Measure the effect of conservative unknown-usage charging on
   investigation budgets (the runtime's cumulative accounting is the caller's), using
   the stated counts the gateway keeps beside the charge.
4. **Tool choice.** Verify native `tool_choice` compatibility. The gateway accepts
   only `auto` (or none) and refuses `none`, `required` and a named function with
   `unsupported_setting`; PeriAgent must not assume forced tool-choice support from
   this route.
5. **Native behavior.** Verify `tool_name` on tool results, `thinking` accepted back
   as a continuation, several tool results in call order, context-window behavior
   (`num_ctx` honored, the default size), truncation and context shifting, the
   `done_reason` values and the error shapes (including what a context overflow
   returns), and whether the installed version sends `ToolCall.ID`.

## Not decided here, carried forward

- Live behavior of every item above: reply shapes (including whether `id` and
  `tool_name` are supported by the installed Ollama version), usage when the
  prompt is served from cache (D6), whether `prompt_eval_count` includes cached
  tokens, native identifiers (`ToolCall.ID`, `ToolCallID`) and `tool_name` support by
  version, the default context size, silent truncation and context shifting and
  their controls (D4), the actual overflow signal, and whether `thinking` is
  accepted back. None runs without your authorization for live
  inference.
- Cancellation and capture (slice 6); money (slice 5, where a local call has no
  provider charge but still needs a declared price of zero to be accounted).

## Review correction: synthetic identifiers across turns (owner review, 2026-12-11)

An independent source review found that the first version numbered an ID-less call by its position in
the reply alone (`ollama_call_0`). The next reply numbers from zero again, and the request that carries
both turns is validated for unique identifiers across the whole conversation, so a multi-turn
investigation against an Ollama that supplies no identifiers was refused on its third request (`messages[3].tool_calls[0].id: is used by another
tool call`). Corrected with a stateless, per-response component: each response draws one random token and
names its ID-less calls `ollama_call_<token>_<position>`. The format is opaque to the caller; the gateway
keeps no conversation state; identifiers are still never sent to Ollama; a valid supplied identifier is
still preserved; within-response uniqueness, collision avoidance against supplied identifiers, duplicate
detection and ordered, name-based pairing are unchanged. A content-derived identifier was rejected because a
model that repeats an identical call would repeat it.
