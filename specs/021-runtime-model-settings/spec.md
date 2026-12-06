# Runtime model selection and generation settings (Ask)

**Feature Branch**: `021-runtime-model-settings`

**Status**: Draft

**Tracking Issue**: TRACKING_ISSUE

**Roadmap Context**: Phase 6, workstream P (product experience). Records its work packages in the LiteLLM provider plan as WP-M9 onwards. Does not touch #207 or the Investigate work.

Reduce experiment friction in ordinary Ask. A user selects an already configured model, or types a custom model identifier, and changes supported generation settings on consecutive submissions without a deployment change. The first release serves Ollama and one OpenAI-compatible hosted endpoint (NEAR AI). Selection never requires prior evaluation of the model.

This increment covers five packages: endpoint credentials (R1), per-request settings (R2), the product model and settings contract (R3), React Ask controls (R4) and runtime capture control (R5). Runtime-managed connections and encrypted credential storage (R6) need their own ADR and security review first and are **not** part of this spec. Other connection kinds (R7) are deferred.

The assessment this spec builds on is `DOCS/notes/2026-12-06-provider-connections-and-model-selection-assessment.md`. Spec 010 and #386 own evidence capacity; WP-M6 and WP-M7 own the catalogue and the runtime policy overlay; #344 owns provider capture. This spec reuses them and restates none.

## Contract

### Selection

Presets are the registry aliases with the runtime policy applied. Discovered models come from the existing advisory catalogue. A custom identifier is any string the registry resolver already accepts. The catalogue never gates a request, and nothing marks a model as qualified or unqualified in a way that blocks use. A bad identifier surfaces the provider's own error.

### Settings

Ask requests accept an optional `settings` object. Unknown fields are rejected.

| Field | Bounds | Applies to |
| --- | --- | --- |
| `temperature` | 0 to 2 | all kinds |
| `top_p` | greater than 0, up to 1 | all kinds |
| `max_tokens` | 1 to the administrative ceiling | all kinds |
| `seed` | integer | all kinds |
| `stop` | up to 4 strings, each up to 64 characters | all kinds |
| `timeout_seconds` | up to the administrative ceiling | all kinds |
| `num_ctx` | up to the administrative ceiling | Ollama only |
| `reasoning` | `default`, `off`, `on`, `low`, `medium`, `high` | per kind, below |
| `allow_fallback` | boolean, default true | all kinds |

Ceilings come from service configuration, never from the request. A value outside its bound, a field the endpoint's kind does not support, or a `reasoning` value the kind cannot express is rejected with a 422 that names the field and the reason, before any provider call.

Reasoning is one field with per-kind mapping. For Ollama endpoints `off` and `on` map to the thinking switch and `low`, `medium`, `high` map to a thinking level. For OpenAI-compatible and provider-prefixed endpoints `low`, `medium` and `high` map to the reasoning-effort option and `off` and `on` are rejected. Whether a particular model honors it cannot be known in advance, so it is declared per kind and the provider's response is reported truthfully: the service never silently drops an option the provider refused. Private reasoning text is not returned to the product.

Omitting `settings` reproduces current behavior. The existing capacity headers and the Ollama capacity profile keep working; an explicit setting replaces the profile default for that request and the capacity check runs against the effective values.

### Effective record

Every Ask answer carries an `effective` object: the serving model, endpoint, kind, whether it is hosted, the applied settings, whether fallback fired, the attempted models in order and, when capture is on, the `capture_id`. With `allow_fallback` false only the requested model is tried and its failure is reported by name, so an experiment cannot run on a different model than the one selected (#123).

### Product contract

The product API lists presets, endpoints with kind, hosted flag and configured state, the settings schema with per-kind support and bounds, and on demand a discovered-model list per endpoint with a stale or unavailable indicator. Credential values and administrative secrets never appear. Hosted endpoints send repository evidence off the machine; the contract exposes that so the UI can say so.

### Endpoint credentials

A named endpoint may carry its own `api_key` and extra headers, supplied through `${VAR}` interpolation like `api_base`. They are passed on each call to that endpoint and to no other. An endpoint whose variables are unset does not exist, as today. Provider-prefixed integrations (OpenRouter, Groq, NVIDIA NIM, Z.ai) keep their current environment-key behavior and are not reimplemented.

### Capture

Provider capture can be turned on or off at runtime through the existing administrative gate, without recreating the container. Environment configuration remains the default when no runtime state exists. Responses include `capture_id` when a record was written. Record content stays on the host; no endpoint returns it.

## Acceptance

| Case | Observable result |
| --- | --- |
| Two consecutive Ask requests use two different configured models and one changed setting | Each response's `effective` object shows its model and settings. The container start time is unchanged between them. |
| A custom identifier absent from the catalogue | Accepted and sent to the provider. |
| An unsupported field, a bound violation or a reasoning value the kind cannot express | 422 naming the field. A mock provider records zero calls. |
| `allow_fallback` false and the primary fails | The error names the requested model; no other model answers. |
| Reasoning `off` on an Ollama endpoint | The provider-bound request carries the thinking switch off. Other kinds reject `off`. |
| Two named OpenAI-compatible endpoints with different keys | Each receives only its own key in the authorization header. |
| A planted sentinel key | Absent from `GET` model listings, logs, errors, responses and capture records. |
| NEAR AI endpoint with its variables unset | Not listed; nothing else changes. |
| Capture toggled on, one request, toggled off, one request | The first response has a `capture_id` and a record exists; the second has neither. No restart in between. |
| `settings` omitted | Behavior and existing tests are unchanged, including the capacity profile. |
| React Ask panel | Selector offers presets, discovered models and custom text. Advanced settings are collapsed by default. Effective values and the hosted notice are shown. The existing frontend tests stay green unchanged and each new state has a fixture. |
| Live NEAR AI | Operator-owned verification of model list, one completion and parameter support, recorded as a result and not asserted from mock tests. |

## Out of scope

Runtime-created connections, credential storage, encryption and the administrative edge (R6, separate ADR and security review). Bedrock, direct-provider and other new connection kinds (R7). Investigate and its execution algorithm, LAB, authentication for the product API, port-binding changes, cost limits, streaming, embeddings and Gradio changes.
