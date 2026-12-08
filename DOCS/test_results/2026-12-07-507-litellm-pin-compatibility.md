---
title: "#507: LiteLLM 1.112.2 pin, compatibility with 1.93.0 and offline image start"
date: 2026-12-07
type: test-result
status: current
summary: "The model service pins LiteLLM 1.112.2 and builds its environment from its own lockfile. Offline comparison of the Ask path under both versions, and a no-network container start. Not a live provider run."
tags: [llm-service, litellm, docker, dependencies, issue-507, phase-6]
related:
  - "[Issue #507](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/507)"
  - "[Issue #41](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/41)"
---

# #507: LiteLLM pin

1.112.2 is the version the deployed service reported (owner, 2026-12-07). CI
had been testing 1.93.0.

## Behavior comparison

Foundry's real Ask path (`generate_completion`) was driven against a local mock
provider under both versions: 37 scenarios over the Ollama, OpenAI-compatible,
Anthropic and Groq routes.

| Area | Result |
| --- | --- |
| Request bodies, settings, credentials, headers on success | Identical |
| Usage and cost on success | Identical |
| Capture records | Identical |
| Ollama 400, 401, 404 | **Changed.** 1.93.0 raised a connection error, which Foundry retries: 3 calls. 1.112.2 raises the matching error type: 1 call |
| Ollama 429, 500, 503, timeout, unreachable host | Still retried; error types are more precise on 1.112.2 (unreachable is unchanged) |
| Groq reply without `service_tier` | 1.93.0 failed to parse it; 1.112.2 accepts it. An artefact of the mock |

The Ollama change is what #125 intended: a mistyped model no longer burns
retries.

### Present in both versions, not addressed here

- Missing token counts are not reported as unknown: Ollama replies get
  LiteLLM's own estimate, OpenAI-compatible replies get zeros.
- `seed` is listed as supported for native endpoints, but Anthropic refuses it
  before any call, and Ask then reports a generic failure.

## Image

Both images built on Windows (Docker 29.7.2) and started with `--network none`.

| Image | Result |
| --- | --- |
| Before (`main`) | Exited: tried to download packages at start |
| After | Healthy; Python 3.12.12, LiteLLM 1.112.2, no development packages |

The same 37 scenarios run inside the new image matched the Windows run, apart
from background capture lookups landing in a different scenario window.

## Dependency changes

Direct dependencies of `llm_service` keep their versions on Python 3.12.
LiteLLM 1.112.2 requires newer `anyio`, `certifi`, `aiohttp`, `openai` and
`pydantic-settings`, and adds `boto3`. The OpenAI SDK is set to 2.46.0, the
version the root lock already had. The service lock also drops an unused
`ollama` package it should not have held.

## Limits

- No live provider and no deployed host was used. **The newly locked
  transitive dependencies have not been verified through live provider calls.**
  The first deployment of this image is the first time they serve real traffic.
- The versions of LiteLLM's own dependencies on the deployed host are unknown;
  they were resolved at container start and may differ from this lock.
- LiteLLM still downloads its price table at start when it can, and falls back
  to the bundled copy. That is data, not a dependency.
- The base image tag `astral/uv:python3.12-bookworm-slim` is not pinned.
