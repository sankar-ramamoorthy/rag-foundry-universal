---
title: "Gateway feasibility: reading each provider's own reply, with one attempt"
date: 2026-12-08
type: test-result
status: current
summary: "Offline: feasible on six routes if the gateway owns the HTTP transport and reads the raw reply. The library's own retries and normalised fields cannot be relied on."
tags: [llm-service, litellm, gateway, phase-6]
related:
  - "[Spec 022](/specs/022-tool-capable-gateway/spec.md)"
  - "[ADR-060](/DOCS/adr/ADR-060-gateway-authentication-pins-and-ceilings.md)"
---

# Gateway feasibility results

Part of #516. **No gateway code exists.** Mock providers on the loopback address
and synthetic credentials only; no live inference.

LiteLLM 1.112.2, OpenAI SDK 2.46.0 and httpx 0.28.1 from `llm_service`'s lock,
on Windows with Python 3.12. 99 cases passed. The test file is not yet in the
repository (see below).

## Verdict

Feasible on `openai` (custom address), `nvidia_nim`, `groq`, `openrouter`,
`anthropic` and `ollama_chat` routes, if the gateway:

1. passes its own client whose transport sends one request and refuses a second
   (an `AsyncOpenAI` client for the first two, LiteLLM's `AsyncHTTPHandler` for
   the rest);
2. reads usage and finish reason from the raw reply;
3. takes the attempt state from the transport, not from the library's exception.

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

### Side lookups on `ollama_chat`

The library also requests model details (`/api/show`) from an address other
than the one given: `OLLAMA_API_BASE` if set, otherwise `localhost:11434`. The
request carries the model name and no key. It does not pass through the owned
transport. In a container `localhost` is the container itself.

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
- A run on Linux.

## Windows tokenizer defect

The Windows build of LiteLLM 1.112.2 ships its `cl100k_base` tokenizer file with
CRLF line endings. On first use the tokenizer library sees a wrong hash, deletes
the file and downloads a replacement. The test works from a corrected temporary
copy. The Linux x86_64 build named in the lock was checked and is correct.

## Why the test file is not committed

The repository's pre-commit configuration runs `pyright` over the whole project
when any Python file is committed, and it reports 637 errors on `main`. CI does
not run it. The new files themselves have none.
