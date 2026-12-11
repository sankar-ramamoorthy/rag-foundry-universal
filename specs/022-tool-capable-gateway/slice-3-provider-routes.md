# Slice 3: NVIDIA NIM, Groq, OpenRouter and Anthropic routes

**Status: delivered. Implemented and verified offline 2026-12-10, owner source
reviews and a final narrow correction 2026-12-10/11, merged with PR #526 (merge
commit a730673, 2026-12-11).** Authorized 2026-12-09 (owner); specification reviewed and
corrected 2026-12-10 (six owner decisions, below); implementation authorized for
S3-1 to S3-4. Verification:
[2026-12-10-516-slice-3-verification.md](/DOCS/test_results/2026-12-10-516-slice-3-verification.md).
Part of #516, spec 022. **Authorized for this slice only.** Plan and tasks:
[plan.md](plan.md), [tasks.md](tasks.md). Baseline: main at 49768fb (slice 2
merged, PR #524). Builds on [slice 2](slice-2-openai-transport.md); read it first.

## Scope

`POST /v1/chat/completions` served for four more routes: `nvidia_nim`, `groq` and
`openrouter` (OpenAI-compatible dialects) and `anthropic` (the Messages API). All
checked offline against loopback mock providers; no live inference, no provider
spending, no deployment, no container recreation.

Not in this slice: native Ollama (slice 4), prices and money limits (slice 5),
capture, privacy checks and explicit cancellation (slice 6), product integration,
extended thinking or reasoning-effort settings, streaming, images and other
non-text content, replacing LiteLLM for Ask. A route not listed here still gets
422 `unsupported_provider` with nothing sent.

## Owner decisions (2026-12-09)

1. **Anthropic API version.** `2023-06-01` is the built-in default, with an
   explicit registry override (the `anthropic-version` header of the registry
   entry). The **effective** version, default included, is part of the routing
   fingerprint.
2. **`model_context_window_exceeded` maps to `length`**, the original stop reason
   preserved in `foundry.provider_finish_reason`. Supported by Anthropic's
   documentation; live compatibility unverified.
3. **One draft PR**, with separate implementation commits for (a) provider-profile
   infrastructure, (b) NVIDIA NIM, Groq and OpenRouter, (c) Anthropic, (d) final
   verification. The specification, plan and tasks are committed first.

### Specification review (owner, 2026-12-10)

1. `NVIDIA_API_KEY` stays the Foundry convention; the LiteLLM name difference is
   diagnostic issue #527, and Ask's NIM code is untouched.
2. The agreed Contract B error envelope is preserved; no
   `foundry.provider_error_code`. Provider codes may classify internally and are
   never returned, nor are raw messages.
3. Spec 022 Boundaries corrected to the accepted direct HTTP provider-adapter
   architecture.
4. Criterion 12 is at most one outbound request, zero before transmission.
5. Public pin setting ranges preserved; `top_p` is not widened to include 0.
6. Criterion 18 matches the existing sanitized envelope.

**OpenRouter.** Gateway-controlled provider settings are sent on every request:
`provider: {"require_parameters": true, "allow_fallbacks": false}`. A caller cannot
override them, send a `provider` object, or send a model fallback list (`models`,
`route`, and every other unknown field stay `invalid_request`). The gateway's
guarantee is **one outbound request from the gateway**. It does not claim to
control or observe inference attempts, routing or retries inside an external
provider's infrastructure. This limitation is carried into slice 5 (money
accounting must not assume the gateway's single request means a single billed
inference).

**Provider settings.** Documented provider ranges and known unsupported
combinations are validated before sending; a documented-range violation is a
controlled refusal naming the field. Provider-level acceptance of a parameter
never implies that every model supports it: where model support cannot be known
offline the request is sent and the provider's refusal comes back as a sanitized
error. No live discovery, no second capability registry, no model-metadata
requests.

**Anthropic.** Preserve message meaning, tool-call identifiers, tool-result
association and content-block order. Thinking blocks, signatures and redacted
thinking blocks survive the continuation round trip unchanged and in their
required positions. Extended thinking is not enabled. Message sequences that
cannot be translated faithfully are refused. A two-turn regression test with
thinking blocks, tool use and tool results is required.

**Usage (Anthropic).** Total input is `input_tokens` plus
`cache_creation_input_tokens` plus `cache_read_input_tokens`. A documented
optional cache field that is absent is distinct from a malformed or ambiguous
value. No complete total is made from incomplete information, and a breakdown is
never added twice. A `cache_creation` breakdown that shows creation the total does
not state (the total absent or null, or smaller than a part), or that is not an
object or holds a part that is not a count, makes the usage `unknown`; no total is
derived from it. Tests: normal uncached, cached, partial and malformed.

**Authentication.** Provider-appropriate precedence and privacy. No silent Basic
authentication in place of a missing Anthropic key. A configuration that cannot be
represented faithfully by the existing connection configuration is refused.
Environment variable names come from the existing Foundry registry and deployment
configuration, not new names (see the table below).

## Design

| Piece | Content |
| --- | --- |
| `routes.py`-level dispatch (in `completions.py`) | `claims.provider` selects an adapter with the same two functions as slice 2: `build(verified, request) -> Outbound` and `interpret(reply) -> Completion`. An unserved provider is `unsupported_provider`. |
| Provider profiles (`profiles.py`) | A table for `openai`, `nvidia_nim`, `groq`, `openrouter`: key variable, whether a key is required at the default address, accepted settings and ranges, continuation key and shape, extra overflow phrases, fixed body additions (OpenRouter `provider`). `openai_route.py` reads its constants from a profile; `openai` behaviour is unchanged (its tests pass untouched). |
| `anthropic_route.py` | The one new translation: request, reply, usage, stop reasons, continuation, errors. |
| `completion_request.py` | Continuation values widen from text to bounded opaque JSON, per route key table (still only on assistant messages, still size-bounded, still checked for malformed Unicode). |
| `connections.py` | `RoutingInputs` gains an `api_version` that enters the fingerprint **only when set**, so every other route's fingerprint and existing pins are unchanged. For Anthropic it is the registry's `anthropic-version` header, else `2023-06-01`; that header is then the version, not a header collision. |

Unchanged and reused: `transport.exchange` (one attempt, one deadline, bounded and
decoded reply, attempt states, no proxy or certificate environment, the TLS
context built at start-up), `body.py`, `errors.py`, `pins.authorize_dispatch`,
`_render`, `response_limit`, the usage and error envelopes, header collision and
reserved-header rules, default hosted addresses (`connections.DEFAULT_ADDRESS`).

## Translation

**NVIDIA NIM, Groq, OpenRouter.** The slice 2 body, sent to
`{address}/chat/completions`. The model is the route with its first segment
removed (`openrouter/anthropic/claude-x` sends `anthropic/claude-x`). OpenRouter
adds the fixed `provider` object above. The gateway never sets or reads attribution
headers (`HTTP-Referer`, `X-Title`) from the environment (FR-028); a header the
registry sets is sent and fingerprinted like any other.

**Anthropic** (`POST {address}/v1/messages`, `anthropic-version`, `x-api-key`):

- Leading `system` messages become the `system` field (an array of text blocks).
  A `system` message after the first non-system message is refused.
- `user` and `assistant` text become text blocks. Tool calls become `tool_use`
  blocks (id kept, arguments parsed from the JSON text; arguments that are not a
  JSON object are refused). A `tool` message becomes a `tool_result` block with the
  matching `tool_use_id`, placed first in its user turn, followed by any user text.
  Consecutive `tool` messages share one user turn. Consecutive same-role messages
  are merged only where that does not change meaning.
- Refused, nothing sent: a tool result with no matching preceding tool call, a tool
  call with no result before the next assistant turn, duplicate tool-call ids,
  non-alternating roles that cannot be merged, `response_format`, and empty content
  Anthropic would reject.
- `tools` become `input_schema`; `tool_choice` `auto`, `required`, `none` and a named
  function map to `auto`, `any`, `none` and `tool`.
- `max_tokens` is always sent (Anthropic requires it).
- Reply content must be thinking blocks, then at most one text block, then tool-use
  blocks, in that order; any other block type or order is a controlled
  `provider_error` (it cannot be represented faithfully). Thinking and redacted
  thinking blocks go to `foundry.continuation.thinking_blocks` exactly as received.
  On the next turn they are placed first in the assistant message's content,
  unchanged.

## Settings

| Setting | `nvidia_nim`, `groq`, `openrouter` | `anthropic` |
| --- | --- | --- |
| `temperature` | applied; pin range 0 to 2 | applied; pin range 0 to 2, and a value above 1 is refused at the call (Anthropic's documented range is 0 to 1) |
| `top_p` | applied; pin range above 0, up to 1 | applied; pin range above 0, up to 1 |
| `seed` | applied (integer) | refused (`unsupported_setting`) |
| `reasoning` | `default` sends nothing; anything else refused | same |
| `context_window`, `stream`, `n` | refused | refused |

A pin whose settings a route cannot apply fails at the call with the field named,
as in slice 2; none is dropped. The public pin ranges (`pins.py`) are preserved
unchanged: this slice does not widen `top_p` to include 0 or change any pin range
(owner decision 2026-12-10). Where a provider's documented range is narrower than
the pin's (Anthropic `temperature`), the route refuses the call, naming the field.

## Authentication

Precedence is the slice 2 order, per route: a credential header in the registry
entry, then the entry's `api_key`, then the route's key variable.

| Route | Header | Key variable (existing Foundry name) |
| --- | --- | --- |
| `nvidia_nim` | `Authorization: Bearer` | `NVIDIA_API_KEY` |
| `groq` | `Authorization: Bearer` | `GROQ_API_KEY` |
| `openrouter` | `Authorization: Bearer` | `OPENROUTER_API_KEY` |
| `anthropic` | `x-api-key` (+ `anthropic-version`) | `ANTHROPIC_API_KEY` |

The names are those in `llm_service/models.yaml` (`providers.*.credential_env`) and
`.env.example`; a test reads the shipped `models.yaml` and fails if a profile
differs. **Owner decision 2026-12-10:** `NVIDIA_API_KEY` stays the Foundry
convention. LiteLLM reads `NVIDIA_NIM_API_KEY` for NIM; whether Ask's NIM calls
authenticate with the documented name is a separate, unverified question tracked as
low-priority diagnostic issue #527. Ask's NIM implementation is neither investigated
nor modified here. The gateway uses the Foundry name and adds no second name.

A key is required for a route at its default hosted address. A self-hosted address
set in the registry (for example a NIM deployment) may carry none, as the `openai`
route allows. Anthropic needs a key or a registry credential header at any address;
user and password in an Anthropic address are refused, never turned into Basic
authentication. Environment address overrides (`NVIDIA_NIM_API_BASE`,
`ANTHROPIC_API_BASE`) are ignored: the gateway sends to the fingerprinted address.

## Usage and finish reasons

Compatible routes reuse slice 2's `usage_of` and finish table unchanged
(OpenRouter's cost field is ignored: money is slice 5; `error` stays unmapped).
Anthropic: input is the sum above, output is `output_tokens`, cache read and
creation are reported as the breakdown; a documented optional field that is absent
leaves the total known only if the others are present and well formed, a malformed
or negative or non-integer count makes usage `unknown`, and stated counts are
kept. A `cache_creation` breakdown is checked against the total, never used to
make one: it is `unknown` if the breakdown is not an object, a part is not a count,
a part (or the sum of the parts) is above the total, the total is absent or null
while a part is above zero, or both parts are given and do not sum to the total.

| Anthropic `stop_reason` | `finish_reason` |
| --- | --- |
| `end_turn`, `stop_sequence` | `stop` |
| `max_tokens`, `model_context_window_exceeded` | `length` |
| `tool_use` | `tool_calls` |
| `refusal` | `content_filter` |
| anything else (`pause_turn`, unknown) | null, original kept |

Truncation takes precedence as before. Overflow: the compatible routes use the
slice 2 signals plus any route phrase the offline tests prove; Anthropic uses its
"prompt is too long" 400. Any other 400 is `provider_error` with the status.
Provider error text is never repeated, and neither is any provider code, type or
parameter name: the error envelope stays exactly the agreed Contract B shape
(`code`, fixed `message`, optional `field`/`limit`; `foundry.provider_attempt`,
`provider_status`, `usage`). There is **no** `foundry.provider_error_code`
(owner decision 2026-12-10). A recognized provider code may be used inside the
gateway to classify an error (for example an overflow), and nothing else about it
leaves the gateway.

## Continuation

| Route | Field | Shape |
| --- | --- | --- |
| `nvidia_nim` | `reasoning_content` | text |
| `groq` | `reasoning` | text |
| `openrouter` | `reasoning_details` | list of objects, opaque |
| `anthropic` | `thinking_blocks` | list of `thinking` or `redacted_thinking` blocks, order kept |

Carried without being interpreted, size-bounded, returned unchanged in
`foundry.continuation`, accepted back only on assistant messages for the route's
own key. A wrong shape is `invalid_request`. Anthropic's list may hold only blocks
of those two types (matched exactly), each with its text field (`thinking`, or `data`) as text, the
same minimum a reply must meet; every other field is opaque. A `tool_use`,
`tool_result`, `text` or any other block there is refused before anything is sent,
so the continuation is not a way around message validation. On a text route a
reply value that is present, not null and not text is a controlled
`provider_error`, not a silent loss; absent, null and empty are no continuation.

## Acceptance criteria (offline, loopback mocks)

Slice 2 criteria still pass unchanged. For each new route:

1. The mock receives the pinned model, at the route's path, with the right
   authentication header (and `anthropic-version` on Anthropic).
2. Credential precedence, privacy and key-variable names match the table; nothing
   secret reaches a log or reply; no Basic substitution on Anthropic.
3. A change of address or header after verification is refused before sending; the
   effective Anthropic version, default included, changes the fingerprint; other
   routes' fingerprints are unchanged.
4. Every unsupported setting is refused with the field named, every supported one
   applied, ranges enforced.
5. Anthropic round trip: text, system, tool call, tool result and tool choice, with
   exact wire bodies.
6. Untranslatable sequences and `response_format` on Anthropic are refused and
   nothing is sent.
7. Usage per route: uncached, cached, partial, malformed; no double counting;
   absent stays unknown.
8. Every finish mapping per route, truncation precedence, an unmapped reason.
9. Overflow on a 400; any other 400 a `provider_error`; a 200 carrying an error
   object is controlled and sanitized, whether or not it also carries valid choices
   or a valid message.
10. Continuation round trip per route; malformed or oversize continuation refused.
11. Malformed JSON, malformed Unicode, concatenated gzip and oversize replies are
    controlled errors on every route.
12. At most one outbound provider request per call on every route and failure
    mode: zero for a failure before transmission (an unsupported setting, an
    untranslatable sequence, a missing key, a changed connection), exactly one once
    sending begins and the provider answers 429, 500, a refusal or a redirect;
    never a retry or a second address. Proxy and certificate environment ignored;
    no other address reached; no model library, tokenizer or download.
13. Slice 2 suite and Ask unchanged.
14. OpenRouter: the fixed `provider` object is sent on every request; a caller's
    `provider`, `models` or `route` field is refused; no fallback list reaches the
    mock.
15. Anthropic two-turn regression: a reply with thinking, redacted thinking, a text
    block and tool use; the second request carries the thinking blocks unchanged
    and first, the tool use with its id, and the tool result associated with it.
    Extended thinking is never requested.
16. Reply block types or orders that cannot be represented are controlled errors.
17. The profile key variables equal `models.yaml`'s `credential_env` values.
18. A model-specific refusal from a provider (a 4xx the gateway does not classify as
    an overflow) comes back in the existing sanitized envelope: `provider_error`,
    `provider_attempt` `response_received`, `provider_status` the status, the fixed
    message and any usage the reply stated. No provider text, code, type or
    parameter name is returned, and the envelope has no new field.

## Verification and governance

Failing test first for each task; focused provider tests, cross-provider
regression, the full `llm_service` suite, Ruff, the scoped Pyright comparison
(637 errors, no new diagnostic; `SKIP=pyright` on #516 commits only) and all five
CI checks on the final head. Verification record
`DOCS/test_results/<date>-516-slice-3-verification.md`; `DOCS/status.md` updated.
No merge without owner approval.

## Not decided here

- Live compatibility of every route (replies, usage fields, continuation
  acceptance, overflow wording).
- Which models accept which settings (the provider's answer is the truth).
- DNS and certificate failure classification, multi-worker start-up, cancellation
  and capture: carried forward from slice 2.
