# Slice 4: native Ollama adapter

**Status: specified 2026-12-11 for owner review. Not authorized; nothing is
implemented.** Part of #516, spec 022. Plan and tasks: [plan.md](plan.md),
[tasks.md](tasks.md). Baseline: main at a730673 (slice 3 merged, PR #526). Builds on
[slice 2](slice-2-openai-transport.md) and [slice 3](slice-3-provider-routes.md);
read them first. Implementation starts only after the owner approves this document
and says so.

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
| `options` | `temperature` and `top_p` and `seed` when the pin sets them; `num_predict` is always the call's `max_tokens` (a positive whole number); `num_ctx` only when the pin sets `context_window`. |
| Reasoning | `default` sends no `think` field; `off` sends `think: false`. |
| Headers | `Content-Type: application/json`, the registry entry's headers, and credentials by the precedence in decision D2. No other header. |
| Never used | `OLLAMA_API_BASE` (the address comes from the pin), `/api/show`, `/api/tags`, any second request. |

### Message translation

| Foundry message | Native Ollama message |
| --- | --- |
| system, user | `{role, content}` |
| assistant text | `{role: "assistant", content}` plus `thinking` from the continuation |
| assistant tool calls | `tool_calls: [{function: {name, arguments}}]`; `arguments` is the JSON text parsed to an **object**; anything else is refused before sending |
| tool result | `{role: "tool", content, tool_name}` where `tool_name` is the name of the call it answers |

Ollama's request has no call identifier, so pairing is by position and name. The
gateway therefore requires (decision D1) that in the turn after an assistant
message with tool calls, the tool results appear **in the order of the calls**,
one per call, each naming its call's function. A result with no call, a call with
no result before the next turn or at the end, a result out of order, a result
twice, and duplicate identifiers are refused before sending (the same rule set as
Anthropic, plus order). `name` is refused except on a tool message that names the
function called.

### Reply

A 200 whose body is one JSON object with `done: true`, a `message` object with
`role: "assistant"`, and no non-null top-level `error`.

| Part | Rule |
| --- | --- |
| Text | `message.content`, a string (empty allowed when there are tool calls). |
| Tool calls | `message.tool_calls[].function.{name, arguments}`: `name` non-empty text, `arguments` an object, returned as JSON text. The identifier is the provider's `id` when it sends a non-empty string, otherwise the gateway assigns `ollama_call_<n>` (n is the position, from 0), unique within the reply (FR-011). Ids are used to pair results with calls and are not sent back. |
| Continuation | `message.thinking`, text, returned as `foundry.continuation.thinking`. Absent, null and empty are none; any other non-text value is a controlled `provider_error` (the slice 3 rule). |
| Finish | `done_reason` `stop` is `stop`, or `tool_calls` when the message carries calls; `length` is `length` and **beats a tool call** (truncation precedence, FR-016); any other or missing value is null. The original is kept in `foundry.provider_finish_reason`. |
| Usage | Input is `prompt_eval_count`, output is `eval_count` (FR-033). `provider` only when both are whole counts; a stated count is kept when the other is missing, malformed, negative, fractional or boolean; absent stays unknown, never zero. No breakdown is reported and none is added. |
| Errors | A non-2xx reply is a `provider_error` with `provider_status`; the body, including Ollama's `error` text, is never returned (the sanitized envelope). A 200 that is not valid JSON, is several JSON objects (a streamed reply), has `done` not true, or carries a non-null `error` beside a message is a controlled `provider_error`, `response_received`, usage kept if stated. |
| Overflow | **No overflow signal is claimed.** Ollama truncates an over-long prompt to its context size rather than refusing it, so a 400 is `provider_error` unless a signal is observed live (decision D5). |

## Owner decisions requested

D1 to D5 each have a recommendation. Implementation follows what you decide; the
acceptance criteria below assume the recommendations.

1. **D1. Tool-call identity and order.** Native Ollama has no call id. Recommended:
   use the provider's id when sent, else assign `ollama_call_<n>`; require tool
   results in call order, each naming its function; refuse otherwise. Alternative:
   accept any order and pair by name (ambiguous when the same function is called
   twice, so I do not recommend it).
2. **D2. Credentials.** Recommended: the registry entry's credential header, then
   the entry's key, then `OLLAMA_API_KEY` **only when the address is not the
   standard local server**, so a local call never carries a hosted key; no key is
   required at any address. (The library's side lookups sent `OLLAMA_API_KEY` to
   an address the call never named; the gateway makes no such lookup.) No
   Basic-from-address substitution, as on Anthropic.
3. **D3. Continuation key.** Recommended: `thinking`, text, the native field name,
   accepted back only on assistant messages for this route's own key. Alternative:
   `reasoning_content`, the name the library used; it adds a translation with no
   benefit.
4. **D4. `num_ctx` when the pin sets none.** Recommended: send none, so Ollama's own
   default applies; the caller should pin `context_window` when it needs more.
   Risk, recorded: if the installation's default context is small, Ollama
   truncates a long prompt silently. The reply's `prompt_eval_count` shows what was
   read; the gateway does not compare it with anything. Alternative: always send
   the effective ceiling, which could force a large context allocation on a small
   machine.
5. **D5. Overflow.** Recommended: no `context_exceeded` from Ollama until a live
   signal is observed and written down. This is a limitation, not a defect.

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
3. **Credentials (D2).** Precedence, no key required, `OLLAMA_API_KEY` never sent
   to the standard local address and sent to another one only when nothing
   higher applies; no secret in any reply or log.
4. **Settings.** `temperature`, `top_p`, `seed`, `context_window` (as `num_ctx`) and
   `reasoning: off` applied; `reasoning: default` sends nothing; the ceilings still
   refuse at the pin; a value that cannot be sent is refused, none dropped.
5. **Translation.** System, text, tool calls with object arguments, two tool
   results in order, a tool schema, tool choice as the provider can express it (a
   choice it cannot express is refused, not dropped), a final assistant message.
6. **Untranslatable sequences refused, nothing sent.** Arguments not a JSON object
   (text, a list, `NaN`, a surrogate), a result out of order, a result with no
   call, a call with no result, duplicate identifiers, empty text, a tool with
   fields the route cannot express, `json_schema`.
7. **Reply.** Text, tool calls (provider id used, assigned id when absent, unique
   within the reply), thinking continuation round trip, empty content with calls.
8. **Finish reasons.** `stop`, `stop` with calls (`tool_calls`), `length`,
   `length` with calls (truncation wins), an unmapped and a missing reason (null,
   original kept).
9. **Usage.** Both counts, one missing, malformed (negative, fractional, text,
   boolean), absent; stated counts kept; absent is null never zero; nothing
   estimated.
10. **Errors.** 400, 404, 422, 429, 500, 503, a redirect and a hang-up each produce
    exactly one request and a sanitized reply with no provider text; a 400 is
    `provider_error`, never `context_exceeded` (D5).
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
    adapter is changed to another unlisted provider, and says why.
17. **Wording.** Provider text, codes and the model's words never appear in an
    error; Contract B envelope unchanged.

## Not decided here, carried forward

- Live behavior of every item above: reply shapes (including whether `id` and
  `tool_name` are supported by the installed Ollama version), usage when the
  prompt is served from cache (the count may be absent: that is `unknown` here),
  the default context size and silent truncation, the actual overflow signal and
  continuation acceptance. None runs without your authorization for live
  inference.
- Cancellation and capture (slice 6); money (slice 5, where a local call has no
  provider charge but still needs a declared price of zero to be accounted).
