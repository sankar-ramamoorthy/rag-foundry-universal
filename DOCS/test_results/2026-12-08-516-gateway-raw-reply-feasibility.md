---
title: "Gateway feasibility: reading each provider's own reply, with one attempt"
date: 2026-12-08
type: test-result
status: current
summary: "Offline: feasible on six routes if the gateway owns the HTTP transport and reads the raw reply. The library's retries, normalised fields and side requests cannot be relied on. Not live provider qualification."
tags: [llm-service, litellm, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway feasibility results

Part of #516. **No gateway code exists.** Mock providers on the loopback address
and synthetic credentials only; no live inference.

LiteLLM 1.112.2, OpenAI SDK 2.46.0 and httpx 0.28.1 from `llm_service`'s lock,
on Windows with Python 3.12. 110 cases passed, in
`llm_service/tests/feasibility/`. They run in their own process, locally and in
CI (the CI run is their Linux run):

```
FOUNDRY_FEASIBILITY=1 uv run --locked pytest tests/feasibility
```

## What this does and does not show

| Level | Status |
| --- | --- |
| Offline protocol behaviour of the pinned library, against mock providers | Tested here |
| Live provider compatibility | **Not tested** |
| Whether a model investigates well | **Not tested**, and not something the gateway claims |

## Verdict

Feasible on `openai` (custom address), `nvidia_nim`, `groq`, `openrouter`,
`anthropic` and `ollama_chat` routes, if the gateway:

1. passes its own client whose transport sends one request and refuses a second
   (an `AsyncOpenAI` client for the first two, LiteLLM's `AsyncHTTPHandler` for
   the rest);
2. reads usage and finish reason from the raw reply;
3. takes the attempt state from the transport, not from the library's exception.

The Ollama route was tested through the library. Because of the side requests
below, the design now calls Ollama directly (spec FR-042), which is not yet
tested.

## Results

| Check | Result |
| --- | --- |
| Raw reply, plain and gzip | Read as sent on all six |
| Truncated tool call | Visible in the raw reply on all six. The library reports `tool_calls` for `ollama_chat`, hiding the truncation |
| No usage, no finish reason | Absent in the raw reply. The library reports `tool_calls` with 0 and 0 tokens (`openai`, `nvidia_nim`, `openrouter`), `stop` (`groq`), its own input estimate (`ollama_chat`), or raises (`anthropic`) |
| 429, 500, 503, redirect, hang-up, read timeout | One request on all six. `nvidia_nim` tried twice more after an error status despite both retry settings being 0; the transport blocked it |
| Refused connection | `not_sent` on all six. Five routes tried again by themselves (all but `openai`); blocked |
| Cancelled before transmission | Nothing sent |
| Cancelled in flight | Provider connection closed; `possibly_sent` |
| Two overlapping calls | Each reads only its own reply |
| Process-wide settings | Unchanged by a tool call. The `ollama/` generate route with tools does switch on a global flag (FR-012 confirmed) |
| Explicit address against environment overrides | The conversation always goes to the given address |

### Network requests other than the inference call

The owned transport carries only the inference call. Seen outside it:

| Source | Behaviour |
| --- | --- |
| `ollama_chat` model details | The library requests `/api/show` several times per call, at `OLLAMA_API_BASE` if set, otherwise `localhost:11434`, not at the address given. **If `OLLAMA_API_KEY` is set it is sent with them.** This repository sets neither variable. No per-call setting was found to turn the lookup off |
| URL inside a message | On `anthropic`, an `http://` image URL is fetched by the library. Other cases passed the URL on to the provider |
| Windows tokenizer | Downloaded on first use after the shipped copy is deleted (#521) |
| `openai`, `nvidia_nim`, `groq`, `openrouter`, `anthropic` text and tool calls | No other connection seen |

An earlier version of this record said the Ollama lookup carries no key. That
was measured with the key variable removed and was wrong.

The lookup comes from the library's general completion path, so it is expected
for Ask's Ollama calls too; Ask was not measured (#522).

### Tokenizer loading while serving

A one-off probe on Windows, not one of the 110 cases and not in CI. No download
switch was set, the tokenizer loader was replaced by a recorder, and the model
names contained `llama-3`, `llama-2` or `command-r`. Counting tokens directly
asked for a download (the control). Completions on the five library routes asked
for none. Replies carried no usage, except on `anthropic`, where the library
raises without it, so the probe supplied it. Spec 022 acceptance 13 makes this
a test at implementation.

### Continuation data

Sent back to the provider unchanged by the library:

| Route | Message field to supply |
| --- | --- |
| `anthropic` | `thinking_blocks`, including signature and redacted blocks |
| `openrouter` | `reasoning_details` |
| `groq` | `reasoning` |
| `openai`, `nvidia_nim` | `reasoning_content` |
| `ollama_chat` | `reasoning_content` (sent on as `thinking`; supplying `thinking` is dropped) |

## Needs live verification

- Real replies match the mocked shapes, including where cached and reasoning
  tokens are reported.
- Which models require continuation data, and that providers accept it back.
- Whether a provider stops work and billing when the connection closes.
- DNS and TLS failures classify as `not_sent`; only a refused connection was
  tried.
- Proxies: an owned transport is not expected to use proxy environment
  variables.
- Networking by the library's native code, which the offline guard cannot see.

## Windows tokenizer defect

The Windows build of LiteLLM 1.112.2 ships its `cl100k_base` tokenizer file with
CRLF line endings. On first use the tokenizer library sees a wrong hash, deletes
the file and downloads a replacement. The test works from a corrected temporary
copy. The Linux x86_64 build named in the lock was checked and is correct.
Tracked in #521.

## Test-isolation deviation

The tests are meant to reach their mock endpoints only. Early runs did not
enforce that.

- The first guard allowed any loopback port. A model server was listening on
  the development machine, and the library's Ollama lookup probably reached it
  with `/api/show` for a made-up model name. No prompt, credential or inference
  was involved.
- The second guard covered synchronous connections only and was removed after
  each test, so asynchronous connections and the library's background lookups
  could still have left it. Whether any did was not measured.

The current guard refuses synchronous and asynchronous connections to anything
but a mock, is never removed within its process, and fails a test on any refused
destination other than the known Ollama lookup.

## Intermittent failure

One continuation case (`anthropic`) failed once in a full run of the model
service tests. Its error was not captured. The likely cause is the 3-second call
timeout, since that call took longer in full runs, and the timeout was raised to
20 seconds. It has not recurred, but **the cause is not established**.

## Type checking

The new files have no `pyright` errors. The repository's pre-commit hook checks
the whole project, which has existing errors (#520).
