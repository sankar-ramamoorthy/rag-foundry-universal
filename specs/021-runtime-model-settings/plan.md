# Plan: runtime model selection and generation settings (Ask)

Implements [spec.md](spec.md). One issue per package; each is test-first and mergeable on its own.

## Package order and dependencies

| Pkg | Issue | Depends on | Notes |
| --- | --- | --- | --- |
| R1 endpoint credentials | R1_ISSUE | none | llm_service only |
| R2 per-request settings | R2_ISSUE | none | llm_service, orchestrator |
| R5 runtime capture control | R5_ISSUE | none | llm_service only |
| R3 product model and settings contract | R3_ISSUE | R2 (settings shape) | orchestrator, OpenAPI |
| R4 React Ask controls | R4_ISSUE | R3 | frontend only |

R1, R2 and R5 start in parallel. R3 starts when R2's settings model is merged, or as a read-only listing earlier. R4 starts when R3's OpenAPI is committed. The tracking issue is TRACKING_ISSUE.

Governance gates before each package's first code: its issue exists with acceptance criteria and a roadmap phase; a skeletal failing test exists in the same change (Test-Guided Development); required CI is green on the PR head before merge. No package here needs an ADR. R6 does and is tracked separately (R6_ISSUE).

## Findings that shape the design

Verified locally against LiteLLM 1.93.0 with mock servers, no provider calls:

- A per-call `api_key` and `extra_headers` reach an OpenAI-compatible endpoint, and two calls with two keys send two authorization headers.
- `_complete()` already merges its `options` mapping into the call's keyword arguments, so `num_ctx` arrives as an Ollama option. Passing LiteLLM's own `options=` keyword instead nests it one level too deep and `num_ctx` is lost. R2 must use the existing top-level form and have a test that inspects the provider-bound body.
- On both Ollama routes (`ollama/` and `ollama_chat/`) a `think` keyword reaches the request as `think`, boolean or string. `reasoning_effort` is converted to `think: true` and loses the level. R2 therefore maps Ollama reasoning to `think` directly.
- `reasoning_effort` on a model LiteLLM does not know raises an unsupported-parameter error rather than being sent. R2 must test the OpenAI-compatible reasoning path against an OpenAI-shaped mock before claiming support, and must not set global parameter dropping.
- LiteLLM has no NEAR AI provider. NEAR AI is an endpoint with provider `openai`, an `api_base` and an `api_key`, listed only when its variables are set.

Unverified until the operator runs it: NEAR AI's model-list shape, authentication scheme and which parameters it honors.

## R1: endpoint credentials

Touch points: `llm_service/src/core/model_registry.py` (endpoint parsing, `ResolvedModel`), `llm_client.py` (`_complete`, `_complete_captured`), `llm_service/models.yaml` (a commented NEAR AI example endpoint listed only when `NEAR_API_BASE` is set), `.env.example`.

- `ResolvedModel` gains optional `api_key` and `extra_headers` taken from the endpoint entry; `_complete` adds them only when present.
- Resolved key values are registered with the capture scrubber, not only matched by variable name.
- Descriptions of endpoints expose `configured`, never the key.
- Tests: mock OpenAI-compatible server with two endpoints and two keys; sentinel key absent from listings, errors and capture records; unchanged behavior for every existing provider.

## R2: per-request settings

Touch points: a new `llm_service/src/core/generation_settings.py` (model, per-kind support table, bounds from configuration, mapping to call keywords), `main.py` (`/generate` accepts `settings`, returns `effective`), `llm_client.py` (apply settings, fallback control, attempted list), `rag_orchestrator/src/core/service.py` (`_generate_rag_answer` forwards settings), the product `AskRequest` and `ProductAsk`.

- Kind comes from the endpoint's provider: Ollama routes are `ollama`, provider `openai` with an `api_base` is `openai_compatible`, every other provider-prefixed route is `native`. No new configuration field.
- Validation happens at the product edge and again in `llm_service`, so a direct caller cannot bypass bounds.
- The existing capacity headers and profile remain; explicit settings replace profile defaults and the capacity check sees the effective values (spec 010 and #386 stay authoritative for evidence fit).
- Tests: provider-bound body inspection per kind; 422 before any call with zero recorded provider calls; fallback disabled returns the named primary error; omitted settings leave current tests green.

## R3: product contract

Touch points: `rag_orchestrator/src/api/v1/product_routes.py` (new read-only model listing and per-endpoint catalogue routes, capabilities flag), a server-side client for `llm_service` `/v1/models`, `frontend/openapi/product.openapi.json` regeneration.

- Presets, endpoints (kind, hosted, configured), settings schema with per-kind support, and bounds, all derived from `llm_service` so the UI never hard-codes them.
- The existing nginx allowlist already routes `/v1/product/*`; no edge change.
- Tests: listing contains no credential material; schema matches R2's table; OpenAPI drift check passes.

## R4: React Ask controls

Touch points: `frontend/src` (a model selector and an advanced-settings section inside the existing Ask panel, a small effective-record disclosure), fixtures and `fakeApi`.

- Selector: presets, discovered models labeled advisory, free text. Hosted endpoints show a notice that evidence leaves the machine.
- Settings render from the contract and collapse by default; only supported fields for the selected endpoint appear.
- No router, no shared Ask and Investigate workspace refactor, no Gradio change.
- Tests: existing three frontend test files unchanged and green; one fixture per state (loading, ready, unsupported setting rejected, provider error, fallback fired).

## R5: runtime capture control

Touch points: `llm_service/src/core/provider_capture.py` (`is_enabled` consults a runtime state file under `/runtime`, falling back to the environment), a small administrative route beside the existing policy routes using the same secret gate, `main.py` (`capture_id` in the response).

- Records already carry a `capture_id`; this exposes it. No route returns record content.
- The browser does not toggle capture in this increment. That needs the administrative edge designed under R6, so toggling stays an authenticated API call.
- Tests: toggle on, one call, toggle off, one call, without restart; fail closed without the secret; environment default honored when no state exists.

## Documentation

Each package updates `DOCS/status.md` when it ships and the LiteLLM provider plan entry for its work package. The README is unchanged unless a shipped behavior it describes changes (README accuracy policy).

## Risks

Provider parameter support varies by model, so the per-kind table is a floor, not a guarantee. Mock tests prove mechanism, not provider behavior; live verification is operator-owned. Settings on shared product routes are reachable by any caller of the product API, which has no authentication (#438 records the accepted audience); bounds, not identity, limit what a request can ask for.
