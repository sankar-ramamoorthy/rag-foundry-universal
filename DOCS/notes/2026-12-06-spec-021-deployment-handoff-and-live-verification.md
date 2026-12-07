---
title: "Spec 021 (R1-R5) deployment handoff and live verification"
date: 2026-12-06
type: note
status: draft
tags: [deployment, runtime-settings, ollama, near-ai, frontend, capture]
related:
  - "[Spec 021](/specs/021-runtime-model-settings/spec.md)"
  - "[Local verification of runtime settings and capture](/DOCS/test_results/2026-12-06-489-492-runtime-settings-verification.md)"
  - "[Agent execution boundaries](/DOCS/deployment/agent-execution-and-verification.md)"
---

# Spec 021 (R1-R5): deployment handoff and live verification

Deployment is operator-owned. This lists what shipped, what to change on the
host, and how to check it. Nothing here was run against a deployed stack.

## What shipped (tracking #494)

| Item | PR | Effect |
|---|---|---|
| R1 #488 | #495 | `near` endpoint (OpenAI-compatible) with its own key; per-call credential isolation |
| R2 #489 | #496 | per-request settings (`temperature`, `top_p`, `max_tokens`, `seed`, `stop`, `timeout_seconds`, `num_ctx`, `reasoning`, `allow_fallback`); unsupported ones rejected with 422 naming the field |
| R5 #492 | #497 | per-request capture (`capture: true`), redacted, no restart |
| R3 #490 | #498 | `GET /v1/product/models`, `/models/{source}/catalog`, `/models/resolve`; product API 0.7.0; `effective.capacity` |
| R4 #491 | #499 | React Ask controls and execution details |

Not shipped: R6 (#493, runtime connections and encrypted credentials; ADR and
security review only) and R7. #488 stays open until the NEAR AI check below.

## Host changes

1. **Rebuild** `llm_service`, `rag_orchestrator` and `frontend` images. `models.yaml`
   is baked into the `llm_service` image, so the `near` endpoint needs the rebuild once.
   The frontend runs only with `docker compose --profile frontend up --build`.
2. **NEAR AI** (optional): set `NEAR_API_BASE` (ends in `/v1`) and `NEAR_API_KEY` in
   the gitignored `.env`. Without both, `near` does not exist and nothing else changes.
3. **Capture** needs `./volumes/llm-runtime` writable by the llm_service user (compose
   mounts it at `/runtime`). Records go to `/runtime/provider-capture` (0600 files).
   `LLM_PROVIDER_CAPTURE_PER_REQUEST=0` disables the per-request path.
4. **Optional ceilings:** `LLM_SETTINGS_MAX_OUTPUT_TOKENS` (8192),
   `LLM_SETTINGS_MAX_TIMEOUT_SECONDS` (600), `LLM_SETTINGS_MAX_NUM_CTX` (32768).
5. No migration, no port change, no new dependency. The product API still has no
   caller authentication (single local user); capture records contain redacted
   prompts, so keep `/runtime` private.

## Live verification (about 15 minutes)

Use endpoints from env or a local file, never committed.

1. **Contract.** `GET /v1/product/models` returns 200 with `presets`, `endpoints`,
   `kinds`, `bounds`, `ask_capacity` and `capture.per_request: true`. The body has no
   addresses and no key. `near` shows `credential_configured: true` if set.
2. **Ollama.** In the React app open a ready repository, expand **Model and settings**,
   choose an Ollama preset, ask a question. Expand **Execution details**: kind
   `ollama`, "Not hosted", **route `litellm`** (Ask uses `context_mode=auto`; the
   native `ollama_native` route is used only for `context_mode=custom` on the
   legacy `/v1/rag` API), and `preset <alias>`, not an endpoint. The evidence line
   gives the measured passage count and bytes against the 4096-byte budget. Without
   a capacity profile for the model the window line says it was **not verified**
   and the output line says **no limit was sent** with the configured reserve
   marked not enforced; with a profile, both are shown as verified and sent.
   Open **Advanced settings**: set temperature 0.1, Ask, then 0.9, Ask. Both
   answers' details show the value under "Settings applied" and "Sent to the provider".
3. **Discovery and custom identifier.** The model select lists "Discovered on local".
   Pick **Custom identifier**, type `ollama/<any pulled model>`, **Check route**
   shows the kind, Ask works. A mistyped model fails with the service's error, not a block.
4. **NEAR AI** (closes #488). Choose a discovered `near/<model>` or type it. The
   hosted notice appears before asking. Ask: details show endpoint `near`, kind
   `openai_compatible`, "Hosted provider". Set Reasoning to a level and confirm it
   is accepted; expect 422 naming `reasoning` if the model rejects it.
5. **Rejection.** With an Ollama model, `POST .../ask` with `settings.num_ctx` set
   returns 422 naming `num_ctx` (Ask fixes the window by evidence capacity); the
   React panel does not offer it.
6. **Per-request capture.** Tick **Capture this request**, Ask. Details list a
   capture record id. On the host, `/runtime/provider-capture/<id>.json` shows the
   provider-bound request with the same temperature or seed; the API key is absent
   (`grep` for the key finds nothing). An Ask without the box creates no record.
7. **One-shot script (llm_service level):**
   `python scripts/verify_runtime_settings.py --llm-url <url> --model <alias>
   --capture-dir <host path> [--container llm_service]` compares two settings values
   against the captured provider bodies and checks the process was not restarted.
8. **Regression.** An Ask with no controls changed behaves as before (no `settings`
   or `capture` in the request).

## Rollback

Previous images work with the new data: nothing is persisted. Unset `NEAR_*` to
disable NEAR; set `LLM_PROVIDER_CAPTURE_PER_REQUEST=0` to disable capture.

## Known test flake

#500 records one unexplained failure of
`test_hard_kill_after_vector_ack_retains_data_and_recovers` (passed on rerun,
unrelated code). It is not a deployment concern.
