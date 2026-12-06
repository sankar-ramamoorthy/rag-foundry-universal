---
title: "#489 and #492: a changed runtime setting reaches the provider request and is inspectable, with no restart"
date: 2026-12-06
type: test-result
status: current
summary: "Local combined verification of per-request generation settings and per-request capture against a real llm_service process and a mock OpenAI-compatible provider. Not a live provider run."
tags: [llm-service, runtime-settings, provider-capture, issue-489, issue-492, spec-021]
related:
  - "[Spec 021](/specs/021-runtime-model-settings/spec.md)"
  - "[Issue #489](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/489)"
  - "[Issue #492](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/492)"
  - "[Provider request capture](/DOCS/deployment/llm-provider-request-capture.md)"
---

# #489 and #492: combined verification

## What was run

`scripts/verify_runtime_settings.py` against one `llm_service` process (uvicorn,
one PID throughout) configured with a credentialed OpenAI-compatible endpoint
that pointed at a local mock provider, no capture directory configured, and the
runtime capture directory set to a temporary path. The script sent two
`/generate` requests with different settings and `X-LLM-Capture: true`, then
read the capture records the responses named.

## Result

| Check | A (`temperature` 0.1, `seed` 7) | B (`temperature` 0.9, `seed` 8) |
| --- | --- | --- |
| Effective record reports the applied settings | pass | pass |
| A capture record is named in the response | pass | pass |
| Provider-bound request in the record carries each value | pass | pass |
| No authorization value in the record | pass | pass |

The mock provider received `temperature` 0.1 then 0.9, both with the endpoint's
own key. The service process was alive and unchanged afterwards, with no
configuration edit or restart in between. The endpoint key was searched for in
both capture records and is absent.

## What this does and does not show

- It shows the mechanism end to end through real LiteLLM and a real HTTP
  process: a setting changed per request reaches the provider-bound body, the
  response names a record of it, and credentials are redacted.
- It uses a mock provider. It does not show that any live provider, including
  NEAR AI or a particular Ollama model, honors a setting; that remains
  operator-owned and is reported by the provider's own response.
- The deployed stack has not been exercised. For a deployed run, pass
  `--container` so the script also compares the container's `StartedAt`.
