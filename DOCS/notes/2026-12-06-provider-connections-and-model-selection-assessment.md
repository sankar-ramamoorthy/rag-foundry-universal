---
title: "Assessment: provider connections, credentials, model selection and runtime settings"
date: 2026-12-06
type: assessment
status: preliminary
summary: "Read-only inventory of Foundry's existing provider, registry, catalogue, parameter, capture and React capability, plus a proposed minimum scope and acceptance gates for Ask-first friction reduction (Ollama and NEAR AI first). Nothing filed, decided or implemented."
tags: [llm-service, litellm, credentials, model-selection, ask, frontend, near-ai, ollama, adr-needed]
related:
  - "[LiteLLM provider plan (WP-M1 to M8)](/DOCS/audit/06-LLM-Provider-LiteLLM-Plan.md)"
  - "[Three-layer model config pattern](/DOCS/patterns/three-layer-model-config-pattern.md)"
  - "[Provider request capture](/DOCS/deployment/llm-provider-request-capture.md)"
  - "[Product API access enforcement review](/DOCS/notes/20261124-product-api-access-enforcement-review.md)"
  - "[ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md)"
  - "[Investigate roadmap assessment](/DOCS/notes/2026-12-06-investigate-roadmap-and-issue-breakdown-assessment.md)"
---

# Assessment: provider connections, credentials, model selection and runtime settings

Part 1 is the read-only inventory the owner asked for. Part 2 is a proposed
minimum scope, written before any issue, ADR or code. Nothing here is a
decision, a roadmap change or authorization to implement. It is independent of
the Investigate work packages: it targets Ask first and does not wait for
Foundry-owned Investigate.

Principle carried through: **model evaluation is never a prerequisite for
selection.** Qualification may be recorded as a tag, never enforced as a gate.

## Part 1: What exists

### Verification status

Read from code and docs, plus two local checks that did not touch any provider:

- LiteLLM 1.93.0 has no `near` provider. NEAR AI must be an OpenAI-compatible
  connection (`openai/<model>` with `api_base` and `api_key`).
- A local mock OpenAI-compatible server received, per call: the per-call
  `api_key` as `Authorization: Bearer <key>` (two calls with two keys, two
  different headers), `extra_headers`, and `temperature`, `max_tokens`, `top_p`
  and `seed` in the request body. This proves the mechanism, not NEAR AI itself.
- LiteLLM's Bedrock module references `aws_access_key_id`,
  `aws_secret_access_key`, `aws_region_name`, `aws_session_token` and
  `aws_profile_name`. Not exercised.

Not verified: live NEAR AI behavior (model list shape, auth scheme, which
parameters it honors), any live Bedrock call, bind-mount write permissions on
every host, per-provider parameter support, and whether the summarize path
honors model selection.

### Inventory

| Area | Current state |
| --- | --- |
| Credentials | Env-only, from `.env` via compose `env_file`; LiteLLM reads them natively. `config.py` states keys are never accepted in requests. WP-M7 listed key vaulting as out of scope "for now". Changing a key means editing `.env` and recreating the container. |
| Per-connection credentials | None. `_complete()` passes `model`, `messages`, `timeout`, `num_retries`, optional `options` and `api_base`, never `api_key`. Two OpenAI-compatible services would share `OPENAI_API_KEY`. |
| Registry | `models.yaml` (aliases, named endpoints, providers, fallbacks, timeouts) with `${VAR}` interpolation, baked into the image. `MODELS_CONFIG_PATH` can point elsewhere. |
| Resolver | alias, then `<endpoint>/<model>`, then any raw LiteLLM string, then legacy (provider, model) pair. Raw passthrough means custom IDs already work and the catalogue never gates selection. |
| Runtime overlay | WP-M7: `/runtime/model-policy.json` on a gitignored bind mount (`volumes/llm-runtime`), atomic write plus `flock`, `reset_registry()` rebuilds the singleton. `PUT`/`DELETE /v1/admin/policy/{slot}` need `X-Admin-Secret`, fail closed when `LLM_ADMIN_SECRET` is unset. The service runs as a single uvicorn process, so a singleton reset is sufficient. Overrides model only; a new slot name creates a new alias. |
| Discovery | `model_catalog`: OpenRouter, Groq, NIM, Ollama `/api/tags`. 1 h TTL, last-known-good fallback, advisory. `GET /v1/models` returns `configured` as a boolean only. |
| Per-call parameters | None on `/generate` (`context`, `query`, `evidence_passages`; query `provider`/`model`). Only `num_ctx` and `max_tokens` are injected from the Ollama capacity profile (`x-rag-capacity`, `x-rag-output-reserve`). |
| Request-level RAG settings | `RAGQuery` has `context_mode`, `max_evidence_bytes`, `top_k`, `rerank`, `language`, `provider`, `model`. Product `AskRequest` exposes `question`, `generation_id`, `top_k`, `provider`, `model`. |
| Capture (#344) | Opt-in per-attempt records, header and URL redaction, scrubbing of values of env vars named like `KEY`, `TOKEN`, `SECRET`, `PASSWORD`, `CREDENTIAL`, 0600 files, retention pruning, replay script (`--set-option`), trace, repo and generation correlation headers. No API or UI. Enabling needs an env change and recreate (compose does not reference capture settings; they come from `.env`). Wire-level capture is Ollama-only. |
| React | No model or provider UI. `AskPanel` does not send `model` although the generated schema has it, and only displays `model_used`. The Gradio dropdown is frozen for features under ADR-057. |
| Edge | The frontend nginx forwards only `/v1/product/*` to the orchestrator; everything else under `/v1/` returns 404. It is published on `127.0.0.1:8080`. |
| Port exposure | `8001`, `8002`, `8003`, `8004`, `7860` and Postgres `5434` are published on all interfaces. No product-API authentication (single local user, #438). |

### Reusable as is

Registry and resolver; catalogue fetchers (`_fetch_openai_compatible`,
`_fetch_ollama` already cover NEAR AI and any Ollama host); the `/runtime`
mount with its atomic write and lock pattern; `reset_registry()`; fallback
chain; the `configured` flag; capture redaction and replay; the
`/v1/product/capabilities` hook; React `RepoPicker` and `useRequest` as
templates, `ErrorNotice`, fixtures, `fakeApi` and OpenAPI regeneration.

## Part 2: Proposed minimum scope (for owner reconciliation)

### Shape

Seven provisional packages. Labels are placeholders; numbering is assigned at
filing. All stay inside the existing three-layer pattern: committed defaults,
advisory catalogue, runtime overlay.

| Pkg | Scope | ADR needed | Depends on |
| --- | --- | --- | --- |
| R1 | Per-endpoint credential passthrough: an endpoint may carry `api_key` and `extra_headers` (via `${VAR}` in `models.yaml`), passed per call. Makes NEAR AI configurable as a named endpoint. | No | none |
| R2 | Allowlisted per-call generation settings on `/generate`, the orchestrator and product Ask. Effective values returned. | No | none |
| R3 | Product contract: read-only model listing (aliases, endpoints, discovered, `configured`) and the settings schema with bounds, via `/v1/product/*`; OpenAPI regeneration. | No | R2 shape |
| R4 | React Ask controls: `ModelSelect` (presets, discovered, custom text), advanced settings, effective-values display. | No | R3 |
| R5 | Runtime capture control, `capture_id` in the response, scrubber that covers stored secrets. | Light (extends #344) | none |
| R6 | Runtime connections with encrypted credentials: store, crypto, admin routes, edge, test-connection, React panel. | **Yes** | R1; ADR accepted |
| R7 | Bedrock, OpenRouter and direct-provider connection kinds. | No (kind templates) | R6 |

Fully independent now: R1, R2, R5. R3 and R4 follow R2.

### Smallest useful end-to-end

**Tier A: R2 + R3 + R4.** With only models already in `models.yaml`, a user
picks a preset, a discovered model or a custom ID, changes temperature,
`max_tokens`, `top_p`, `seed`, `stop` or Ollama `num_ctx`, submits, and sees the
effective values, with no deployment change. This is the principal acceptance
criterion, reached with no ADR. Ollama is fully served.

**Tier A+: add R1.** NEAR AI becomes a named endpoint. Setup stays a one-time
`.env` key and `models.yaml` entry (an image rebuild, or a mounted
`MODELS_CONFIG_PATH`), after which models change freely. The product brief
classes credentials and registration as setup, so this is within the stated
acceptance principle. It does not satisfy "save or replace credentials in the
UI".

**Tier B: add R6.** Closes the credential gap. This is the smallest package
that satisfies the full intent and the only one that needs the ADR.

### R1 detail

`ResolvedModel` gains optional `api_key` and `extra_headers`, populated from
the endpoint and sent in `_complete()` and `_complete_captured()`. Existing
providers keep using env vars unchanged. The key value is added to the capture
scrubber at registry build, not only matched by env-var name. Provider kinds
that do not take `api_key` (Ollama without auth, Bedrock) ignore it.

### R2 detail

- Allowlist, not pass-through: `temperature`, `max_tokens`, `top_p`, `seed`,
  `stop`, `num_ctx` (Ollama), `reasoning_effort` (only where the connection kind
  declares support), `timeout`. Everything else rejected 422 before inference.
- Per connection kind, a declared support matrix, tested against a mock for each
  kind. LiteLLM drops or errors on unsupported options differently per provider,
  so support is declared, not discovered.
- Admin bounds (max `max_tokens`, max timeout, max `num_ctx`) from config, not
  from the request.
- Interaction with the existing capacity headers: explicit settings win over
  the capacity profile and the response says which. Do not add a parallel
  settings schema next to #386/spec 010.
- Response returns `effective_settings`, `model_used`, `connection` and
  whether fallback fired (#123: the effective model must be truthful).
- Fallback: a per-request flag to disable it, so an experiment cannot silently
  run on another model.

### R3 / R4 detail

- Presets: today's aliases, with the runtime-policy slot overrides applied.
- Discovered: the existing catalogue, labeled advisory, with a stale or
  unavailable indicator.
- Custom: free text accepted for any connection, validated only by `resolve()`
  and by the provider's own response. No qualification gate; an optional
  "qualified" tag is display-only.
- Hosted versus local is stated beside the selector, with a short note that
  hosted models send repository evidence to that provider.
- Reuse `QuestionForm` extraction from the Investigate assessment; do not wait
  on the shared workspace refactor. Selector and settings can be added to the
  existing `AskPanel`.
- Gradio is not touched.

### R5 detail

Runtime enable and disable of capture without recreating the container (a flag
in the runtime store, read per call), `capture_id` returned with the response,
and a read-only way to retrieve one record by ID gated like other admin routes.
Capture record content still never leaves the host through the public product
API. Scrubbing must include stored credential values (see R6).

### R6 detail

**Connection record.** `name`, `kind`, non-secret `params` (`api_base`,
`timeout`, region), `secrets` (named map, encrypted), `enabled`, `updated_at`.
Kind templates declare which secret fields each kind takes: Ollama (none or an
optional bearer), OpenAI-compatible (`api_key`, optional headers), OpenRouter
(`api_key`), Bedrock (AWS key pair, region or profile; fields verified to exist
in LiteLLM, not exercised). Only Ollama and OpenAI-compatible are implemented
first, which covers NEAR AI.

**Registry integration.** Connections become registry endpoints through an
overlay applied exactly like `_apply_policy`, so the resolver is unchanged:
`<connection>/<model>` already resolves. A runtime connection may not shadow a
`models.yaml` endpoint name. Presets can reference `connection/model`.

**Store.** `/runtime/connections.json`, atomic write plus `flock`, 0600, same
pattern as `model_policy.py`. Secret values are never returned: reads give
`configured` and `updated_at` only. No last-four display.

**Encryption.**

- AEAD (AES-256-GCM), random 96-bit nonce per value, associated data covering
  connection name, field name and format version, so ciphertexts cannot be
  swapped between records.
- Master key supplied by `LLM_CREDENTIAL_MASTER_KEY`, or a file path
  (`..._FILE`) for Docker secrets. It is **never stored in `/runtime`** and is
  never generated silently by the service (a generated key would land beside the
  ciphertext). A documented one-line helper generates it.
- Records carry a key ID (`kid`) so rotation is possible later. A rotation tool
  is deferred.
- Fail closed: no master key means credential writes return 503; env-only
  providers and Ollama keep working. A record that cannot be decrypted marks
  that connection `unavailable`; it does not crash the service (same posture as
  a corrupt policy file).
- Loss of the master key means credentials must be re-entered. No recovery path.
- Honest limit: this protects volume copies, backups and snapshots. It does not
  protect against a compromised container or host, because the key is in that
  container's environment. State this in the ADR rather than implying vault-grade
  protection.
- New dependency: `cryptography`. It is not in `llm_service/pyproject.toml` and
  is not installed in the root `.venv`. It must be added to the service
  pyproject and mirrored in the root `pyproject.toml` for CI, with
  `uv lock --upgrade-package`, and approved as a dependency.

**Administration and the port-exposure problem.**

| Option | Assessment |
| --- | --- |
| Credential routes on the orchestrator product API | Rejected. Port 8004 is published on all interfaces with no authentication; ADR-059 (on a branch, not yet on `main` at the time of writing) accepts that API for external agents, so the port cannot simply be closed. |
| Browser holds the admin secret | Rejected. The secret must never be in the browser. |
| Routes only on `llm_service`, reached from React through a dedicated nginx location on the loopback-bound frontend that adds `X-Admin-Secret` server-side | **Recommended.** The orchestrator exposes no credential route. 8003 still requires the secret and fails closed. Only a process reaching `127.0.0.1:8080` can write. |
| CLI or script only | Fallback if the owner rejects the edge route; no UI. |

The recommended option turns the loopback origin into ambient authority: any web
page open in the owner's browser could try to POST to it. Required controls:
a custom request header plus `application/json` (forces a CORS preflight, which
nginx does not answer), `Origin` and `Host` checks in nginx (also blocks DNS
rebinding), no CORS headers, and no GET that returns secrets. The secret is
substituted into the nginx configuration from the container environment, so it
is readable by anyone who can exec into that container; note this in the ADR.

Residual exposure to decide separately: 8003 is reachable from the LAN, guarded
only by the admin secret. Binding 8003 (and 8001, 8002, 5434) to loopback is a
simple hardening, but off-host consumers (the LAB and the owner's second
machine) may use them, and I cannot inspect the LAB. Recommend an owner
inventory of off-host consumers before deciding; do not couple this to R6.
Minimum for R6: reject an admin secret shorter than 32 characters.

**Spend exposure.** Anyone reaching the product API can select any enabled
connection and spend its credit. That is already true of env-keyed hosted
providers. R6 adds a per-connection `enabled` flag and a `hosted` marker shown
in the UI; it does not add authentication (#438 remains the owner of that).

**Test connection.** Runs catalogue discovery (or a list call), never inference,
so testing costs nothing and works for custom models.

### Acceptance gates

Each is observable through HTTP, response fields or container state, per
Test-Guided Development.

**Gate A (R2, R3, R4): the principal criterion.**
1. Two consecutive Ask requests use two different already configured models and
   one changed supported setting; each response carries its effective values
   and model; container `StartedAt` is unchanged between them.
2. An unsupported setting, or one above an admin bound, returns 422 before any
   provider call (asserted with a mock that records zero calls).
3. A custom model ID not present in the catalogue is accepted and reaches the
   provider; a bad ID surfaces the provider's error, not a silent fallback.
4. With fallback disabled, a failing primary returns an error naming that model,
   not another model's answer.
5. Omitting all new fields reproduces today's behavior (existing tests pass
   unchanged).
6. React: selector shows presets, discovered and custom entry; advanced settings
   collapsed by default; effective values displayed; the three existing frontend
   test files remain green and a new fixture covers each state.

**Gate A+ (R1).**
7. Two named OpenAI-compatible endpoints with different keys send different
   `Authorization` headers to a mock server in the same process.
8. No key value appears in `GET /v1/models`, logs, errors or capture records
   (asserted by planting a sentinel key).
9. Existing providers (env keys, Ollama) behave exactly as before.

**Gate B (R6).**
10. Create, list (no secret returned), replace credential, delete and test
    connection through HTTP; a replaced credential is used by the next call
    without restart.
11. The stored file contains no plaintext secret (sentinel search); wrong or
    missing master key fails closed with the documented status; secrets are
    swapped between records and decryption fails.
12. A cross-origin or wrong-`Host` request to the edge admin route gets 403;
    the admin secret never appears in any response or in the built frontend
    bundle; routes absent from the orchestrator OpenAPI.
13. A runtime connection cannot shadow a `models.yaml` endpoint.
14. Capture records for a call using a stored credential contain no plaintext
    (sentinel again).
15. Live NEAR AI verification stays operator-owned: model list, one completion,
    parameter support recorded as a test result, not asserted from mock tests.

### Governance reconciliation

- **ADR.** Required for R6 only. It reverses two stated positions: WP-M7's
  "API-key encryption/vaulting out of scope" and the "keys never accepted in
  requests" invariant in `config.py`. Both should be cited and amended, not
  silently overridden (constitution Principle VII). The ADR records: store
  location (file under `/runtime`, keeping Postgres access exclusive to
  `ingestion_service`), the encryption design and its limits, the administration
  route and the edge CSRF controls, the new dependency, and the explicit
  non-goals (no multi-user access control, no key rotation tooling, no
  recovery). Number is the next free one at filing; ADR-059 exists on another
  branch, and `main` currently ends at ADR-058 (with a duplicated 055).
- **Specification.** One Spec Kit feature spec for the connection and credential
  work, referencing the ADR rather than restating it.
- **Issues first.** One issue per package before code, each stating its roadmap
  phase. Proposed placement: Phase 6, workstream P (product experience), with
  the LLM provider plan recording R1, R2, R5, R6 and R7 as WP-M successors. R1,
  R2 and R5 need no ADR and can be filed immediately; R6 waits on the ADR.
- **Roadmap.** Update the WP-M7 non-goal note when the ADR is accepted. This is
  separate from the #207 gate question in the Investigate assessment: this work
  concerns Ask and shared inference infrastructure and does not touch #207.
- **Relation to the five Investigate work packages.** R1, R2, R3, R5 and R6 are
  the substance of WP2a and part of WP2b. If the owner agrees, WP2a becomes this
  work, and WP2b's call-level settings reuse R2's allowlist rather than a second
  schema.
- **Open owner decisions:** approve the admin-edge design or choose the CLI
  fallback; approve the `cryptography` dependency; decide whether to bind
  8003 and the other service ports to loopback (needs an off-host consumer
  inventory); confirm that Tier A+ (one-time env-based NEAR AI setup) is
  acceptable as an interim step before R6.

### Risks and unknowns

- NEAR AI specifics are unverified: auth scheme, `/models` shape, supported
  parameters, streaming and tool behavior. R1 should be exercised against the
  live service by the operator before R4 shows it as selectable.
- Parameter semantics differ by provider (`num_ctx` is Ollama-only, and
  reasoning controls vary). The support matrix must be tested per kind.
- Bind-mount permissions on Windows Docker Desktop may ignore `chmod 0600`;
  confirm on the actual hosts.
- Wire-level capture is Ollama-only, so capture of a NEAR AI call records what
  LiteLLM saw, not the bytes on the wire.
- The summarize path was not checked for model selection.
- No cost or spend limits exist per connection. Cost fields come from LiteLLM
  where available; unknown cost must be shown as unknown.

## Addendum: owner decisions and further local checks (2026-12-06)

**Decisions recorded.** The direction is approved in principle. The
`cryptography` dependency is approved for authenticated credential encryption.
The nginx-mediated administrative route is approved in principle, subject to an
explicit security design and acceptance tests. Port-binding changes are deferred
until existing external consumers are understood. One-time NEAR AI
configuration is accepted as an interim step before runtime connection
management. R1 to R5 are prioritized, initially through Ask. R6 requires its ADR
and security review. R7 is deferred. LAB and the Investigate algorithm are
unchanged. Supported thinking and reasoning controls are part of the runtime
settings design, and the existing OpenRouter integration is reused, not
duplicated. The work is specified in `specs/021-runtime-model-settings/`.

**Additional local checks** (LiteLLM 1.93.0, mock servers, no provider calls):

- `num_ctx` reaches Ollama as an option only in the top-level form that
  `llm_client._complete` already uses. LiteLLM's own `options=` keyword nests it
  one level too deep, where Ollama would ignore it. R2 needs a test on the
  provider-bound body, not on the settings object.
- A `think` keyword reaches both Ollama routes as a boolean or a string level.
  `reasoning_effort` becomes `think: true` and loses the level, so Ollama
  reasoning control should map to `think` directly.
- `reasoning_effort` on an OpenAI-compatible route for a model LiteLLM does not
  recognize raises an unsupported-parameter error instead of being sent. Support
  must be declared per connection kind and tested against an OpenAI-shaped mock;
  global parameter dropping would hide provider refusals and is not proposed.
- An attempt to check passthrough of `extra_body` on the OpenAI-compatible route
  was inconclusive because the mock returned an Ollama-shaped body. It is left to
  R2's tests.

## Not in scope

LAB's evolution, Investigate execution, the shared Ask/Investigate workspace,
authentication for the product API (#438), embeddings, streaming, a router or
History/Models/Settings pages, and a general policy engine.
