# Investigate model selection

Phase 6 A/P, [#439](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/439),
T504, T505 and the run reporting portion of T506. Related #494, #535 and #440.
Developer implementation plan, 2026-12-19. No acceptance gate is closed.

## Baseline and delta

[021](/specs/021-runtime-model-settings/spec.md) already discovers endpoint
models. [022](/specs/022-tool-capable-gateway/spec.md) approves endpoint
identities, pins exact routes and stores per-route declared rates. PeriAgent
0.12.0-draft accepts a name listed in gateway limits, with settings by kind.
[023](spec.md) currently submits one configured name and drops accounting.

For this assignment review the model-service addition separately from AC-13's
original freeze. Keep the gate and credentials unchanged. Extend FR-005 to
use an advertised endpoint/model selector as the connection name on the
existing wire. The endpoint alone is the approval identity. Only the first
slash separates the model, which can itself contain slashes.

1. Reuse the registry and catalog. List standard local Ollama and configured
   NEAR only. Discovery may fail independently. Keep network access out of
   gateway limits. Read the same worker's recent inventory there. No new
   registry, alias per model or provider fallback. Validate endpoint ownership,
   approval and exact route at selection and pin issuance. A model listed for
   selection has no implied quality or tool qualification.
2. GET /v1/product/investigation-options returns only supported choices,
   permitted repositories, bounded setting metadata and optional USD budget
   support. Recheck runtime eligibility at submission. Readiness still uses
   the existing generation fence. Retain old callers and historical runs.
3. React requires an explicit connection and model. Send only overrides in
   limits and model_settings. Expose JSON/native where advertised. Honor
   restrictions and ceilings. Read routing, effective settings, elapsed time,
   token usage and decimal money directly from the run, including failures.
4. Provide operator setup on the page. Use separate admin authentication for
   endpoint approval and exact model pricing. No access to approval through the
   runtime, no credentials in URLs, client persistence, logs or run records.
   No dependency on price prediction. A requested money budget or an existing
   ceiling still requires an applicable declaration. Keep Ask independent.

## Acceptance and evidence

Check pins, unavailable and unapproved options, stale generations, ineligible
repositories, unsupported settings, price refusals, null accounting and UI
switching. For a developer run record revisions and preflight, select installed
local A, local B, then NEAR in React on the same repository generation.
Compare the reported connection, pinned model, settings, tokens and cost
against each request. Record unchanged container start times and configuration.
Report execution, action validity and answer quality separately. Do not infer
a provider invoice. No additional providers, automatic routing or new run engine.
