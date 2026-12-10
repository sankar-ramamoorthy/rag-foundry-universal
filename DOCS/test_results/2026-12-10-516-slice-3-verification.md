---
title: "Gateway slice 3 (NVIDIA NIM, Groq, OpenRouter and Anthropic routes): verification"
date: 2026-12-10
type: test-result
status: current
summary: "Offline, against a mock provider on loopback: 489 new tests (1,311 gateway tests pass, 14 skipped by design; two non-gateway baseline failures reproduced on the pre-slice-3 commit); ruff clean; whole-project Pyright unchanged at 637 errors; 20 deliberate breaks of the new code all caught; all five CI checks pass on the last code commit. No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 3](/specs/022-tool-capable-gateway/slice-3-provider-routes.md)"
  - "[Slice 2 verification](/DOCS/test_results/2026-12-09-516-slice-2-verification.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 3: verification

**Outcome:** implemented and verified offline, awaiting owner review. Slice 3 only:
#516 stays open for slices 4 to 6. Nothing is merged.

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
| S3-4 verification record, status, slice outcome | the commit that adds this file |

## Results

| Check | Result |
|---|---|
| New tests (4 files, `llm_service/tests/gateway/`) | 489: profiles 21, continuation shapes 36, OpenAI-compatible routes 279 (each test once per route), Anthropic 153 |
| All gateway tests | 1,311 passed, 14 skipped (835 and 1 before; 13 of the skips are route-specific cases in the new parametrized tests, one is the POSIX file-mode test on Windows) |
| Full `llm_service` suite (local, Windows) | 1,541 passed, 15 skipped, 2 failed. Both failures, `tests/api/test_models_endpoint.py::test_models_endpoint_universal_without_remote_env` and `tests/core/test_llm_client_litellm.py::test_no_params_uses_local_ollama_default`, are **baseline failures, not caused by slice 3**: they fail identically on the pre-slice-3 commit `49768fb` (the slice 2 merge), run from a clean throwaway worktree of it with the same interpreter, with and without copies of the local `.env` and `llm_service/models.local.yaml`, and on the slice 3 head. The assertions are that no `remote` alias is listed and that the default model is `ollama/phi4-mini:latest` (got `ollama/Qwen3:4b`). The cause was not investigated and nothing in the owner's model configuration was changed; both pass in CI on `d718978` and `7fda18f` |
| Ruff, `llm_service` | clean |
| Pyright, whole project | 637 errors, the same as the recorded baseline. Run with the project interpreter (`--pythonpath .venv/Scripts/python.exe`) and `LITELLM_MODE=PRODUCTION`. A clean checkout of the slice 2 merge (`49768fb`) run the same way gives 612: the 25 extra are in untracked local files (raw captures and scripts) that a clean checkout does not have; no gateway file's count differs |
| Deliberate breaks of the new code | 20 tried, 20 caught (one was first missed because the break did not apply to a CRLF file, a fault of the check not of the code; it was repaired and caught) |
| CI (Linux), all five required checks | passed on `d718978`, the last code commit (bounded-memory, frontend-contract, integration-tests, lint, unit-tests). The result for the head with the documentation commit is on pull request #526 |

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
  A null or empty value is simply no continuation. Text continuation is unchanged.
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
  `cache_creation_input_tokens`, the usage is `unknown` (ambiguous).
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
