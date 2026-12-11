---
title: "Gateway slice 4 (native Ollama route): verification"
date: 2026-12-11
type: test-result
status: current
summary: "Offline, against a mock provider on loopback: 156 new tests for the native Ollama adapter (1,567 gateway tests pass, 20 skipped by design; two non-gateway baseline failures unchanged); ruff clean; whole-project Pyright unchanged at 637 errors, scoped Pyright 0; 25 deliberate breaks of the adapter all caught (two only after tests were strengthened). Usage from this route is never labelled provider (owner decision D6). No live inference, no provider spending, no deployment."
tags: [llm-service, gateway, ollama, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[Slice 4](/specs/022-tool-capable-gateway/slice-4-native-ollama.md)"
  - "[Slice 3 verification](/DOCS/test_results/2026-12-10-516-slice-3-verification.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway slice 4: verification

**Outcome:** implemented and verified offline, awaiting owner approval. Slice 4
only: #516 stays open for slices 5 and 6. Nothing is merged.

Part of #516, Phase 6 workstream A, under the owner's authorization of 2026-12-11
(specification approved with decisions D1 to D6, PR #528). Every request in these
tests goes to a mock provider on the loopback interface speaking the native
`/api/chat` shape; the per-test guard refuses every other connection and name
lookup. Credentials are synthetic. No live inference, no provider spending, no
deployment, no container recreation, and Ask's provider code is untouched
(`git diff` shows no change under `src/core` or `src/api`).

## Commits

| Task | Commit |
|---|---|
| Specification, decisions D1 to D6, documentation review (documentation, before any code) | `3d3ff6b`, merged with PR #528 as `3338386` |
| S4-1 to S4-4 adapter, dispatch entry, continuation, tests, fixture and two existing-test changes | `8673cbe` |
| S4-5 verification record, status, slice outcome | the commit that adds this text |

The four code tasks are one commit, not four (deviation, below).

## Results

| Check | Result |
|---|---|
| New tests (`llm_service/tests/gateway/test_ollama_route.py`) | 156 |
| All gateway tests | 1,567 passed, 20 skipped (1,412 and 20 before slice 4; one adapterless-provider parameter was removed, see the test changes) |
| Full `llm_service` suite (local, Windows) | 1,797 passed, 21 skipped, 2 failed. The two are the documented baseline failures, unchanged and not investigated (owner instruction): `tests/api/test_models_endpoint.py::test_models_endpoint_universal_without_remote_env` and `tests/core/test_llm_client_litellm.py::test_no_params_uses_local_ollama_default`. They pass in CI |
| Ruff, `llm_service` | clean; the gateway source and tests are formatted |
| Pyright, scoped to `src/gateway` and `tests/gateway` | 0 errors |
| Pyright, whole project | 637 errors, the same as the recorded baseline (project interpreter with `--pythonpath .venv/Scripts/python.exe`, `LITELLM_MODE=PRODUCTION`) |
| Deliberate breaks | 25 tried, 25 caught; 23 at once, 2 only after a test was added (below). Source restored byte for byte after each |
| CI (Linux), all five required checks | recorded on pull request for this branch |

The local `pyright` hook was skipped for the commits only, under the owner's scoped
exception for #516 (`SKIP=pyright`). Pyright was run first: the new code adds no
diagnostic.

## Test changes to existing tests (justified)

| Change | Why |
|---|---|
| `conftest.py`: the gateway fixture also clears `OLLAMA_API_KEY` and `OLLAMA_API_BASE` | No test may depend on the machine's environment, and the new tests prove those variables are never used |
| `test_completions_route.py::test_a_route_without_an_adapter_is_not_served` now removes the `ollama` adapter (monkeypatch) instead of pinning native Ollama | The test used native Ollama as the example of a served-nowhere route; slice 4 serves it. Every supported provider now has an adapter and an unsupported one (Bedrock) is refused earlier, at approval, so the dispatch refusal is shown by taking an adapter away |
| `test_profiles.py`: `"ollama"` removed from the providers parametrized as adapterless | The same reason |

No other existing test changed. All slice 1 to 3 tests pass untouched.

## Owner decisions, and where each is tested

| Decision | Tests |
|---|---|
| D1 name-based tool results, unique identifiers, nothing repaired | The exact wire form of a full exchange (`tool_name` on each result, no identifier anywhere in the body); pairing in call order; 21 untranslatable sequences refused with nothing sent (results out of order, a result repeating the second call, a result with no call, a result twice, a call with no result before the next turn or at the end, duplicate identifiers in one turn and across turns, arguments that are text, a list, not JSON, `NaN` or a surrogate, empty user, system and part text, several text parts, `name` on a user message, a result naming another function, an empty assistant message); the refusal message says "order"; a valid provider identifier preserved; assigned `ollama_call_<n>`; a synthetic id that would collide with a supplied one made unique; duplicate supplied identifiers a controlled error; unusable supplied identifiers (number, list, object, 500 characters, a newline) a controlled error; missing or empty assigned |
| D2 no ambient credentials | `OLLAMA_API_KEY` set in the environment is sent on none of three aliases (no key, a key, a credential header); the entry's own key is a bearer token; a registry credential header is sent as configured; a registry `Authorization` replaces the key; no key required; a user and password in the address refused with nothing sent and the password not echoed; a rotated credential header value keeps the pin valid; a changed header refuses the old pin |
| D3 continuation, reasoning | `thinking` returned unchanged (leading and trailing spaces, a line separator, accents) and sent back unchanged on the assistant message; `think` absent on the second request; `think: false` only for `reasoning: off`; absent, null and empty are no continuation; 6 non-text values a controlled error with usage kept; another route's key, a wrong shape and malformed Unicode refused with nothing sent |
| D4 context | `num_ctx` only when the pin sets `context_window`; no `truncate`, `shift`, `keep_alive` or `num_keep` ever; the context ceiling still refuses at the pin; the only path requested is `/api/chat` (no `/api/show` even with `OLLAMA_API_BASE` set to a dead address) |
| D5 overflow | 400 with four context-length wordings is `provider_error`, never `context_exceeded`; 400, 401, 404, 422, 429, 500, 503 are one request each and none repeats the provider's text |
| D6 usage | 11 usage shapes, every one `source: "unknown"`: both counts, a reply that also states `prompt_eval_cached_count` (not reported, not added, not subtracted), one count missing, zero, negative, fractional, text, boolean, null, absent; stated counts kept; absent is null never zero; no cache breakdown or reasoning count; an error reply keeps the usage it stated |

## Criteria

| # | Criterion | Evidence |
|---|---|---|
| 1 | Wire request | The exact body (`model`, `messages`, `stream: false`, `options.num_predict`) at `/api/chat`; `max_tokens` becomes `num_predict`; no `keep_alive`, `think`, `format`, `tools`, `raw` or `template` unless asked; a model name with a slash and a tag (`hf.co/user/model:tag`) is sent whole; both registry spellings (`ollama/`, `ollama_chat/`) reach the adapter |
| 2 | Address | Addresses ending `/api` or `/api/chat` refused with nothing sent; an Ollama pin has no API version, so its fingerprint formula is unchanged |
| 3 | Credentials | See D2 |
| 4 | Settings and context | `temperature`, `top_p`, `seed`, `context_window` (`num_ctx`) and `reasoning: off` applied; `default` sends nothing; the pin ceilings and `reasoning: high` still refuse at the pin |
| 5 | Translation | System, text, two tool calls with object arguments, two results in order, tool schema (including a default empty-object schema when none is given), a final assistant message; `tool_choice` `auto` sends nothing and `none`, `required` and a named function are refused (`unsupported_setting`, field `tool_choice`); a tool with `strict`, an extra key or a non-text description refused; `json_object` is `format: "json"`, `text` nothing, `json_schema` still refused |
| 6 | Untranslatable sequences | See D1 |
| 7 | Reply | Text; tool calls with arguments as JSON text; empty content with calls; identifiers as in D1; thinking as in D3 |
| 8 | Finish reasons | `stop`; `stop` with calls (`tool_calls`); `length`; `length` with calls (truncation wins); `load`, `unload` and an unknown value (null, original kept); missing, a number and a 200-character value (null) |
| 9 | Usage | See D6 |
| 10 | Errors | See D5, plus a redirect (one request, status 307, not followed) and a hang-up (`provider_unreachable`, `possibly_sent`, one request) |
| 11 | Malformed replies | Invalid JSON, invalid UTF-8, empty, truncated gzip, two gzip members, a streamed reply (two JSON objects on two lines), an oversize reply, and 16 shapes (not an object, text, `done` false, missing or not a boolean, `message` missing or not an object, a role that is not assistant, content not text or missing, a tool call with no name, an empty name, text or list arguments, a call that is not an object, a calls value that is not a list), each a controlled `provider_error` with `response_received`; an unpaired surrogate in content or in arguments is a controlled error that echoes none of it |
| 12 | Error beside a message | `error` as text, an object, a number, `false`, `0` and `""` refused with the usage kept and nothing echoed; a null `error` still succeeds |
| 13 | Continuation | See D3 |
| 14 | One request; no ambient setup | Zero requests before transmission on every refusal; `OLLAMA_API_BASE`, `OLLAMA_API_KEY`, the proxy variables and `SSL_CERT_FILE` change nothing |
| 15 | Approval | Aliases are approved explicitly as in slices 1 to 3; the built-in local approval and the cloud-tag exclusion are covered by the existing slice 1 tests, which pass untouched |
| 16 | Slice 2 and 3 suites, Ask | They pass untouched except the two test changes above; `git diff` shows no change under `src/core` or `src/api` |
| 17 | Wording | No provider text, code or model words in any error; the Contract B envelope is unchanged |

## Did the tests notice breakage

Twenty-five deliberate breaks of `ollama_route.py`, one at a time, with the Ollama
test file run after each: `stream: false` removed; `think` always sent; `reasoning:
off` ignored; `num_ctx` always sent; the environment key used; a user and password in
the address allowed; an address ending in `/api` accepted; an out-of-order result
accepted; results paired by name instead of position; `tool_call_id` sent; usage
labelled `provider`; the cached count reported as a breakdown; the cached count added
to the input; an overflow claimed on a 400; truncation no longer beating a tool call;
`stop` with calls not mapped to `tool_calls`; duplicate supplied identifiers
repaired; synthetic identifiers allowed to collide; a non-text `thinking` dropped; an
error beside a message accepted; `done` not required; `tool_choice: required`
allowed; `thinking` not sent back; several text parts joined; the registry key
ignored. All 25 are caught. **Two were first missed**: the two that concern
out-of-order results. With either break every sequence I had written was still
refused, by a later check, so a wrong pairing could not be observed. They were caught
after one sequence (results answering the second call twice, which a position-less
check accepts and mispairs) and one assertion (the refusal says "order") were added.
The source was restored byte for byte after each break.

## Deviations from the specification, and decisions taken while building

- **One code commit** (S4-1 to S4-4) rather than the four the tasks list. The
  adapter, its tests and the dispatch entry are inseparable for a green build; the
  verification record is the second commit.
- **Several text parts are refused, a single part is joined.** The native request
  carries one string per message. Joining several parts without a separator would
  change what was said, so `must be one piece of text on this route`. The
  specification was silent.
- **Empty text.** An empty system or user message, and an empty text part, are
  refused as in the Anthropic adapter (criterion 6). An empty assistant `content`
  string is allowed when the message carries tool calls or thinking, and an empty
  tool result is allowed and sent as empty content: an empty result is a result.
  An assistant message with no text, calls or thinking is refused.
- **Tool choice.** Only `auto` (or none) is accepted; Ollama's chat API has no tool
  choice, so `none`, `required` and a named function are refused rather than dropped.
- **Tool `parameters` default.** A tool without parameters is sent with an empty
  object schema, because the documented tool definition requires `parameters`.
- **Synthetic identifier collisions** are resolved by a numeric suffix
  (`ollama_call_1_1`); the specification said only that they stay unique.
- **The fixture also clears `OLLAMA_API_BASE`**, which the adapter never reads.

## Unresolved limitations and live-validation items

- **Usage is never `provider` from this route (D6).** The stated counts are kept, but
  `source` is `unknown`, so the runtime's own conservative charge applies to every
  native Ollama call, local ones included. This is the cost of not asserting what the
  documentation does not state. It is revisited only after live validation shows the
  installed Ollama version's semantics for `prompt_eval_count` and
  `prompt_eval_cached_count`.
- **Documented but unverified live:** whether the installed version accepts
  `tool_name` on a tool message and `thinking` on an assistant message (the documented
  request schema lists neither); whether it sends `ToolCall.ID` (the gateway preserves
  one when sent); the list of `done_reason` values; the shape of its error replies.
- **Context.** `num_ctx` is a request, not a guarantee. Whether Ollama silently
  truncates or shifts context, its default context size and the controls for them are
  unverified, and none is sent.
- **No overflow signal** is claimed from native Ollama.
- **PA-05 requirements** for the live validation of all of the above are recorded in
  [slice 4](/specs/022-tool-capable-gateway/slice-4-native-ollama.md) (owner, 2026-12-11).
- **Ollama Cloud** is deferred; no environment-key handling is added.
- **Carried from earlier slices:** DNS and certificate failure classification,
  multi-worker start-up, cancellation and capture, proxy and private CA support
  (#525); slice 5 must not assume one gateway request is one billed inference.
- The two baseline test failures remain, as in slice 3, and were not investigated.
