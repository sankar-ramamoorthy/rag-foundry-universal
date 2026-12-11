---
title: "Gateway slice 3 (NVIDIA NIM, Groq, OpenRouter and Anthropic routes): verification"
date: 2026-12-10
type: test-result
status: current
summary: "Offline, against a mock provider on loopback: 596 new tests including four corrections from the owner's source review and a final narrow pass on the thinking-block validator (1,412 gateway tests pass, 20 skipped by design; two non-gateway baseline failures reproduced on the pre-slice-3 commit); ruff clean; whole-project Pyright unchanged at 637 errors; every deliberate break caught; all five CI checks pass on the final head. No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 3](/specs/022-tool-capable-gateway/slice-3-provider-routes.md)"
  - "[Slice 2 verification](/DOCS/test_results/2026-12-09-516-slice-2-verification.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 3: verification

**Outcome:** implemented and verified offline, with four corrections from the
owner's independent source review and one final narrow correction to the
thinking-block validator (below). Slice 3 only: #516 stays open for slices 4 to 6.

Part of #516, Phase 6 workstream A, under the owner's authorization of 2026-12-09
for this slice and the six specification-review decisions of 2026-12-10. Every
request in these tests goes to a mock provider on the loopback interface; the
per-test guard refuses every other connection and name lookup. Credentials are
synthetic. No live inference, no provider spending, no deployment, no container
recreation, and Ask's provider code is untouched.

## Commits

| Task | Commit |
|---|---|
| Specification review decisions (documentation, before any code) | `6a40118` |
| S3-1 provider profiles, adapter dispatch, per-route continuation, API version | `244ffdb` |
| S3-2 NVIDIA NIM, Groq and OpenRouter | `6617927` |
| S3-3 Anthropic | `d718978` |
| S3-4 verification record, status, slice outcome | `7fda18f` |
| Record correction: the two baseline failures reproduced on `49768fb` | `a2d1ffd` |
| Review corrections 1 to 4 (code and tests) | `1fc13fa` |
| Review corrections, documentation | `a9a084f` |
| Final pass: the thinking-block validator needs a supported type before it looks up a content field (code, tests, documentation) | the commit that adds this text |

## Results

| Check | Result |
|---|---|
| New tests (4 files, `llm_service/tests/gateway/`) | 489 at `7fda18f`: profiles 21, continuation shapes 36, OpenAI-compatible routes 279 (each test once per route), Anthropic 153. The review corrections add 88 collected tests: Anthropic +35 (153 to 188), OpenAI-compatible routes +21 (279 to 300), and `test_openai_reply.py` +32 (124 to 156, net of the replaced test); continuation shapes stay at 36. The final pass adds 19 more (Anthropic 188 to 207), 596 in all |
| All gateway tests | **1,412 passed, 20 skipped after the final pass** (1,393 and 20 after the four review corrections; 1,311 and 14 at `7fda18f`; 835 and 1 before slice 3; 13 of the skips are route-specific cases in the new parametrized tests, one is the POSIX file-mode test on Windows) |
| Full `llm_service` suite (local, Windows) | **After the final pass: 1,642 passed, 21 skipped, 2 failed** (the two baseline failures below; the final-pass run before the last three tests gave 1,639 and 2 as well). After the four review corrections: 1,625 passed, 21 skipped, 0 failed. At `7fda18f` the same suite gave 1,541 passed, 15 skipped, 2 failed. Those two, `tests/api/test_models_endpoint.py::test_models_endpoint_universal_without_remote_env` and `tests/core/test_llm_client_litellm.py::test_no_params_uses_local_ollama_default`, are **baseline failures, not caused by slice 3**: run alone they fail identically on the pre-slice-3 commit `49768fb` (the slice 2 merge, in a clean throwaway worktree with the same interpreter, with and without copies of the local `.env` and `llm_service/models.local.yaml`), at `7fda18f` and at `1fc13fa`. The assertions are that no `remote` alias is listed and that the default model is `ollama/phi4-mini:latest` (got `ollama/Qwen3:4b`). In the one full run after the four corrections both passed, and in both full runs of the final pass they failed, so the outcome depends on which tests run before them or on the machine's state; the cause was not investigated (owner instruction) and nothing in the owner's model configuration was changed. Both pass in CI |
| Ruff, `llm_service` | clean, and the changed files are formatted. Scoped Pyright on `src/gateway` and `tests/gateway`: 0 errors |
| Pyright, whole project | 637 errors, the same as the recorded baseline, before and after the review corrections. Run with the project interpreter (`--pythonpath .venv/Scripts/python.exe`) and `LITELLM_MODE=PRODUCTION`. A clean checkout of the slice 2 merge (`49768fb`) run the same way gives 612: the 25 extra are in untracked local files (raw captures and scripts) that a clean checkout does not have; no gateway file's count differs |
| Deliberate breaks of the review corrections | 20 tried, 20 caught (listed in the section on the review corrections); the final pass adds 5 more, 3 caught at once, 1 equivalent, 1 caught after a test was added (see the final pass) |
| Deliberate breaks of the original code | 20 tried, 20 caught (one was first missed because the break did not apply to a CRLF file, a fault of the check not of the code; it was repaired and caught) |
| CI (Linux), all five required checks | passed on `d718978`, `7fda18f`, `1fc13fa` and on `a9a084f`, the head after the four corrections (bounded-memory, frontend-contract, integration-tests, lint, unit-tests). The final pass's head is on pull request #526 |

The local `pyright` hook was skipped for the commits only, under the owner's scoped
exception for #516 (`SKIP=pyright`). Pyright was run first: the new and modified
code adds no diagnostic.

## The six specification-review decisions

| Decision | Where it is tested or recorded |
|---|---|
| `NVIDIA_API_KEY` stays the convention; the LiteLLM name is a separate low-priority issue; Ask's NIM code not touched | `test_profiles.py`: the NIM profile's variable equals `models.yaml` (`NVIDIA_API_KEY`) and no second name exists; the issue is #527; `git diff` shows no change under `src/core` or `src/api` |
| Contract B envelope preserved; no `foundry.provider_error_code`; provider codes never returned | `test_provider_routes.py` and `test_anthropic_route.py`: a refusal carrying a message, a code, a type and a parameter name returns none of them, the error holds only `code` and `message` (plus `field` and `limit`), `foundry` holds only `provider_attempt`, `provider_status` and `usage`; statuses 400, 404, 422 on the compatible routes and 400 to 529 on Anthropic |
| Boundaries corrected to the direct HTTP adapter architecture | `spec.md` (`6a40118`) |
| Criterion 12 is at most one outbound request, zero before transmission | A failure before transmission (an empty message list, an over-ceiling `max_tokens`, `json_schema`, malformed tools, an unsupported setting, a missing key, a changed connection, an untranslatable sequence) sends nothing; 400, 401, 404, 422, 429, 500, 503 (and 529 on Anthropic), a redirect and a hang-up each produce exactly one request |
| Public pin ranges preserved; `top_p` not widened | `top_p` 0 and 1.5 and `temperature` -0.1 and 2.1 are still refused at pin issue on every route; `top_p` 0.01 to 1 and `temperature` 0 to 2 still accepted. Anthropic's narrower `temperature` (above 1) is refused **at the call**, `unsupported_setting`, field `settings.temperature` |
| Criterion 18 matches the sanitized envelope | See the second row |

## Criteria

| # | Criterion | Evidence |
|---|---|---|
| 1 | Pinned model, route path, authentication header, `anthropic-version` | `/v1/chat/completions` with the model minus its first segment and `Authorization: Bearer` on the three compatible routes; `/v1/messages`, `x-api-key` and `anthropic-version` on Anthropic |
| 2 | Precedence, privacy, names; no Basic substitution | Registry credential header, then the entry's key, then the route's variable, on every route; another route's variable is never used; a key is required at the hosted address (refused before sending, no variable name in the reply) and a self-hosted address may carry none; Anthropic needs a key or credential header at any address and refuses a user and password in its address with or without a key; no secret in any reply or log |
| 3 | Changed address or header refused; effective version fingerprinted; other fingerprints unchanged | The legacy fingerprint formula is recomputed in a test and equals the new one for every route without a version; the Anthropic default, an override and a change of either each change the fingerprint; the old pin is refused with nothing sent |
| 4 | Settings | Applied: `temperature`, `top_p`, `seed` (not Anthropic), `reasoning: default` sends nothing; refused with the field named: `reasoning: off` and `context_window` at the pin, `seed` on Anthropic at the pin and again for a forged claim, a caller's own setting fields at the call |
| 5 | Anthropic round trip, exact wire bodies | System, text, two tool calls, two tool results (one as text parts), trailing user text, tool schema, all four tool choices, a final assistant message |
| 6 | Untranslatable sequences refused, nothing sent | 24 sequences (system after a turn, a result with no call, a call with no result before the next turn or at the end, a result twice, duplicate ids in one turn and across turns, starting with an assistant, consecutive assistants, arguments not a JSON object, with `NaN` or with a surrogate, empty text, `name` on a user message or on a result for another function) plus `response_format` in three forms and tools carrying fields the route cannot express |
| 7 | Usage per route | Uncached, cached, partial and malformed on every route; Anthropic: 13 cases, plus usage that is absent or not an object (absent optional fields, a null field, a breakdown object not added twice, a breakdown that contradicts its total, negative, fractional, text and boolean counts); stated counts kept when the total is unknown; absent stays unknown; OpenRouter's `cost` ignored |
| 8 | Finish reasons | Every row of each table, an unmapped value, a missing or unprintable value; truncation beats a tool call |
| 9 | Overflow and errors | Overflow signal on a 400 is `context_exceeded`, any other 400 `provider_error`, a 200 carrying an error object is controlled and sanitized |
| 10 | Continuation | Round trip on each route's own key and shape; another route's key, a wrong shape, an empty list, too many items, too deep, too large and malformed Unicode (a value, a nested value, a key) are refused with nothing sent; a reply continuation the gateway could not accept back is a controlled error |
| 11 | Malformed replies | Invalid JSON, invalid UTF-8, empty, not an object, truncated gzip, two gzip members, an unpaired surrogate and an oversize reply, on every route |
| 12 | At most one request; no proxy, certificate, address or model library | As above; `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` and `SSL_CERT_FILE` set to unusable values change nothing; `NVIDIA_NIM_API_BASE`, `ANTHROPIC_API_BASE` and `OPENAI_API_BASE` are not used |
| 13 | Slice 2 suite and Ask unchanged | The slice 2 tests pass untouched, except one endpoint test (below); the privacy and Ask-isolation tests pass |
| 14 | OpenRouter | The fixed `provider` object (`require_parameters: true`, `allow_fallbacks: false`) is on every request; a caller's `provider`, `models`, `route` or `transforms` is `invalid_request` with the field named and nothing sent; no other route sends a `provider` field |
| 15 | Anthropic two-turn regression | A reply with thinking, redacted thinking, text and tool use; the second request carries the thinking blocks unchanged and first, the tool use with its id, and the tool result associated with it; neither request carries `thinking` |
| 16 | Unrepresentable reply blocks | 14 block shapes and 5 non-message replies (an unknown block, text before thinking, two text blocks, tool use before text, thinking or text after tool use, input not an object, a missing id or name, duplicate ids) are `provider_error`, with the usage it stated kept |
| 17 | Key variables equal `models.yaml` | `test_profiles.py`; Anthropic's and OpenAI's are checked against `.env.example` |
| 18 | Sanitized model-specific refusal | See the six decisions |

## Review corrections (owner's independent source review, 2026-12-10)

The owner reviewed the six source files at `7fda18f` and accepted the architecture,
profiles, dispatch, fingerprint, OpenRouter fixed parameters and transport reuse.
Four narrow findings were corrected. Each was reproduced with failing tests first
(72 failing tests in three files, with every existing test, including the Anthropic two-turn
regression, still passing), then fixed; none was found to be wrong or already
covered by another layer.

| # | Finding | Correction | Tests |
|---|---|---|---|
| 1 | Anthropic inbound `thinking_blocks` copied any bounded object into the outbound assistant content, so a `tool_use` or `text` block could bypass tool-call bookkeeping and message validation | The continuation may hold only `thinking` and `redacted_thinking` blocks whose content field (`thinking`, or `data`) is text. The same function, `completion_request.is_thinking_block`, now decides what a reply may carry out and what a caller may send back. Everything else in a block stays opaque and unchanged. A bad block is `invalid_request` before anything is sent, with the field naming its position (`...thinking_blocks[2]`). No server-side state, signature check or new format | 16 refused blocks (an injected `tool_use`, one that duplicates a declared call's id, `tool_result`, `text`, `image`, `server_tool_use`, no type, a type that is not text or is a list, thinking without its text or with null or non-text text, redacted without `data`, `data` not text, a block holding the other type's field), zero outbound requests; the position of a bad block; opaque fields and nesting kept exactly; the caller's object untouched; the legitimate two-turn test unchanged |
| 2 | With `input_tokens` 100, `cache_creation.ephemeral_5m_input_tokens` 500 and no `cache_creation_input_tokens`, usage was `provider` with 100 input tokens | Usage is `unknown` when the breakdown shows creation the total does not state (total absent or null while a part is above zero, or a part above the total), when it is not an object, or when a part is not a count. Counts that are stated and well formed are still reported, and no total is derived from the breakdown | The reported case, a null total, a one-part breakdown, a total of 0 against a positive part, a part above or below the total with the other part absent, parts that are text, negative or fractional, a breakdown that is a list or text; and unchanged: ordinary uncached, zero cache fields, an all-zero, empty or null breakdown, a consistent total, the breakdown never added twice |
| 3 | A text continuation (OpenAI, NIM, Groq) that was present, not null and not text was silently dropped | Absent, null and empty text are no continuation; any other non-text value is a controlled `provider_error` (`response_received`, the provider's status, the usage the reply stated, a fixed message). Valid text and OpenRouter's object list are unchanged | Numbers, booleans, objects and lists, empty and non-empty, on each of the three profiles, at the unit level and through the route (one outbound request, usage kept); valid text still carried; absent, null and empty still none; the OpenRouter tests unchanged |
| 4 | A reply with a non-null top-level `error` and valid `choices` could be accepted | Refused as a `provider_error` with the existing sanitized envelope. The Anthropic equivalent (a `message` that also carries `error`) had the same hole and has the same correction. A null `error` does not spoil a good reply | A 200 with `error` and valid choices or message on every route and profile: status 502, `provider_status` 200, the usage the reply stated, neither the error text nor the answer returned, one outbound request; a null `error` still succeeds |

**Existing tests that described the old behavior.** `test_reasoning_content_that_is_not_text_is_not_continuation`
(unit) and `test_a_text_route_ignores_a_continuation_that_is_not_text` (route) asserted the dropping that
finding 3 removes; they are replaced by the tests above. Three Anthropic cases in
`test_continuation_shapes.py` (the item, depth and size bounds) used arbitrary objects as thinking
blocks, which finding 1 correctly refuses; they now use thinking blocks with extra fields, with the same
bounds and the same outcomes.

**Deliberate breaks of the corrections.** 20 tried, 20 caught: the inbound check skipped; any object
accepted as a thinking block; a redacted block that needs no `data`; a thinking block that needs no
text; the position left out of the field; the reply side no longer using the shared check; a breakdown
that is not an object accepted; a malformed part ignored; creation with no total accepted; a part above
the total accepted; a complete breakdown that need not add up; a total derived from the breakdown;
a non-text continuation dropped; an empty text continuation carried; an absent text continuation
treated as an error; OpenRouter's empty-list rule changed; an error beside choices accepted (OpenAI-compatible
and Anthropic); a null error refused (both). The source was restored byte for byte after each.

**Remaining limitations of the corrections.**

- A thinking block is checked for its type and its text field only. Its signature and the rest of its
  content are not authenticated, so a caller can still send a thinking block that the provider will reject;
  that is the provider's refusal, returned sanitized.
- The `cache_creation` check knows the two parts Anthropic documents. A part the gateway does not know that
  shows creation while the total is absent is not detected; if a total is given and the known parts do not
  add up to it, the usage is `unknown` (the cautious outcome).
- Whether a live provider ever sends a `cache_creation` breakdown without its total, or an `error` beside a
  successful reply, is unknown; none of this has run against a live provider.
- The two baseline test failures remain, as above.

## Final pass: the thinking-block validator (owner, 2026-12-11)

**Finding.** `completion_request.is_thinking_block` looked up the content field with
`block.get(THINKING_FIELDS.get(kind, ""))`. For a type that is not a thinking type
the lookup fell back to the property name `""`, so an unsupported block carrying an
empty-named string property passed, for example
`{"type": "tool_use", "": "unexpected", "id": "call_1", "name": "example", "input": {}}`.
The same function decides what a reply may carry out as continuation, so on the
reply side such a `tool_use` block was taken for thinking and its call was lost.

**Correction.** The type must be a member of `THINKING_FIELDS` before any content
field is looked up (`completion_request.is_thinking_block`). Valid thinking and
redacted blocks, their opaque fields (including a property named `""` on a valid
block) and their order are unchanged. No other file's production code changed.

**Failing tests first.** 12 of the 19 new tests failed on the unfixed source:
4 on the inbound continuation path
(`test_an_inbound_continuation_may_hold_only_thinking_blocks`, a `tool_use`, a
`text`, an unknown type and the empty type, each with an empty-named property),
4 on the shared validator
(`test_the_shared_validator_needs_a_supported_type_not_an_empty_name`) and 4 on the
reply path (`test_a_reply_tool_use_with_an_empty_property_name_is_a_tool_call`,
which loses the call, and
`test_a_reply_block_of_an_unsupported_type_is_never_carried_as_thinking`, three
types). After the fix all pass. The other 7 are guards that already passed and
must keep passing: 4 valid blocks still accepted by the validator
(`test_the_shared_validator_still_accepts_valid_thinking_blocks`, including opaque
and empty-named properties on valid blocks), and 3 differently-cased types
(`Thinking`, `REDACTED_THINKING`, and the inbound `type-in-another-case`), added
after the break below showed no test covered them. One assertion in my first
version of the reply test was wrong (it expected the `continuation` key to be
absent; the reply carries `continuation: null`); the assertion was corrected, not
the code, and the corrected test was shown to fail on the unfixed source.

**Source and function.** `llm_service/src/gateway/completion_request.py`,
`is_thinking_block` (three lines changed). Used by `_check_thinking_blocks`
(inbound) and `anthropic_route._blocks` (reply).

**Deliberate breaks (5 tried, source restored byte for byte after each).**

| Break | Result |
|---|---|
| Membership check removed | 51 failed |
| Content-field lookup written as the old `.get(kind, "")` after the membership check | Not caught: an equivalent change, since the membership check precedes it |
| The content text no longer required | 7 failed |
| `redacted_thinking` dropped from the set | 8 failed |
| Type matched case-insensitively | First not caught (no test used another case); after the case tests were added, 3 failed |

The unfixed original expression itself is caught by the 12 tests above.

**Checks after the final pass.** Focused tests 33 passed; Anthropic file 207
passed; gateway 1,412 passed, 20 skipped; full suite 1,642 passed, 21 skipped, 2
failed (the baseline failures); ruff clean and the gateway files formatted; scoped
Pyright on `src/gateway` and `tests/gateway` 0 errors; whole-project Pyright 637,
the recorded baseline.

## Did the tests notice breakage

Twenty deliberate breaks, one at a time: OpenRouter's fixed object dropped, the NIM
key variable renamed to the LiteLLM name, the hosted-address key rule removed, the
Anthropic default version changed, the version left out of the fingerprint, a null
version always fingerprinted, Basic authentication allowed from the Anthropic
address, cache counts left out of the input total, cache counts added twice,
thinking blocks dropped from the next request, `model_context_window_exceeded`
mapped to `stop`, `response_format` allowed, Anthropic's temperature range not
enforced, its overflow signal lost, a tool result accepted with no matching call,
Anthropic dispatched to the OpenAI adapter, Groq's continuation key reverted,
the continuation item bound removed, malformed Unicode accepted in a continuation,
and a reply continuation returned without the size rule. All 20 are caught and the
code is restored (the tree was clean after the run).

## Deviations from the specification, and decisions taken while building

- **One slice 2 endpoint test changed.** `test_only_the_openai_route_is_served`
  asserted the limitation this slice lifts. It is now
  `test_a_route_without_an_adapter_is_not_served` and checks native Ollama (slice
  4). The matching test in `test_openai_outbound.py` still passes untouched,
  because `openai_route.build` called with its own profile still refuses another
  provider's pin.
- **Anthropic pins issued before this change are refused once** (`pin_connection_changed`),
  because the effective API version now enters their fingerprint. No other route's
  fingerprint changed (tested). Pins last at most 3,615 seconds.
- **The reply continuation of an object-list route is bounded too.** The slice 3
  document says continuation is "size-bounded" for what a caller sends back. A
  reply whose list the gateway could not accept back unchanged (more than 256
  objects, deeper than 8 containers, over 512 KiB, or malformed text) is a
  controlled `provider_error`, not a silent loss, because the next turn needs it.
  A null or empty value is simply no continuation. Text continuation was unchanged
  at this point; after the review, a present value that is not text is an error too.
- **Continuation text is now checked for malformed Unicode when a caller sends it
  back** (it was caught only on the reply side before). The check is the same one
  applied to the JSON values.
- **Missing key at a hosted address** is `unsupported_provider`, `not_sent`, fixed
  message, with no variable name.
- **Anthropic translation rules the slice 3 document left open:** consecutive user
  messages and tool results share one turn; consecutive assistant messages are
  refused (merging them could move thinking blocks); an empty string content is no
  text (an empty text part is refused); an empty tool result omits its `content`;
  `name` is refused except on a tool message that names the function that was
  called; a tool's `parameters` default to an empty object schema; a tool with
  fields the route cannot express (such as `strict`) is refused.
- **Anthropic usage:** a `null` cache field counts as absent. A `cache_creation`
  breakdown is never added; if its two parts are valid and do not sum to
  `cache_creation_input_tokens`, the usage is `unknown` (ambiguous). After the
  review: so it is when the breakdown shows creation the total does not state,
  or is malformed.
- **OpenRouter:** only `reasoning_details` is carried as continuation; the
  `reasoning` text field is not.
- **The gateway test fixture now clears** `NVIDIA_API_KEY`, `NVIDIA_NIM_API_KEY`,
  `NVIDIA_NIM_API_BASE`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`
  and `ANTHROPIC_API_BASE`, so no test depends on the machine's keys.
- **Source line endings:** several files mix LF and CRLF working copies under the
  repository's autocrlf setting; the commits normalize them.

## Not decided here, carried forward

- Live compatibility of every route: reply shapes, usage fields, continuation
  acceptance, overflow wording, and `model_context_window_exceeded` as a stop
  reason. None has run against a live provider.
- Which models accept which settings: where it cannot be known offline the request
  is sent and the provider's refusal comes back sanitized.
- **For slice 5:** the gateway guarantees one outbound request from the gateway. It
  does not control or observe attempts, routing or retries inside a provider's
  infrastructure (OpenRouter in particular), so money accounting must not assume a
  single request is a single billed inference.
- #527: whether Ask's NIM calls authenticate with the documented key name.
- DNS and certificate failure classification, multi-worker start-up, cancellation
  and capture, and proxy and private CA support (#525): carried forward from slice 2.
