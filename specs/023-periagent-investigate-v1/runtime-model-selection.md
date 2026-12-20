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

## Operator setup and compatibility

With an enabled Investigate deployment and a ready repository, open
**Investigate → Operator setup** on a trusted loopback or HTTPS page.
Authenticate each change with the gateway admin secret. The packaged service
generates it in its private gateway state directory unless already configured.
The separate runtime token cannot authorize these changes.

- Standard local Ollama uses the existing registry address and port 11434.
  Enable it if necessary, then refresh models. Discovery excludes cloud tags
  and models known to lack completion support.
- For a new NEAR connection, choose **Set up NEAR AI for the first time**.
  The model catalog is public. Setup checks the key with a random, unused
  request ID through the [NEAR cost lookup](https://docs.near.ai/cloud/guides/cloud-platform-management)
  at cloud-platform.near.ai without sending evidence or running inference. It stores
  it once in the model service's private gateway volume (near-key, 0600).
  Existing registry credentials take precedence. There is no readback or
  key replacement on the page. Protect this volume and its backups. Keep
  request headers out of proxy logs. The orchestrator forwards these headers
  only during setup. PeriAgent never receives provider credentials.
- Approve the configured NEAR endpoint separately. Approval covers all models
  on that endpoint. Hosted runs send repository evidence to NEAR. Refresh
  models, then select the connection and model. Catalog entries with known
  non-text input or output are excluded. Action mode support depends on the
  actual model even when the runtime offers both choices.
- Optionally declare input and output USD per million tokens and UTC expiry
  for the exact NEAR model. Set a token budget to request token accounting.
  USD accounting requires a money budget and a valid price. Without a money
  ceiling or budget, unknown cost does not block submission. A budget cannot
  guarantee the bill.

The packaged single-worker model service refreshes its inventory on demand
after 60 seconds, with a 120-second expiry and a limit of 128 candidate IDs
per endpoint. Use **Refresh models** after installing or removing a model.
For discovered routes the pin response echoes the advertised selector because
the 0.12 worker checks it against admission. The signed endpoint identity,
route, approval, credential lookup and ceiling checks stay unchanged. The
displayed route is the gateway's pin. It cannot independently establish
which weights a hosted provider ran. Clients omitting selection may still
use the deployment's legacy alias.

## Developer evidence on 2026-12-20

A single browser session used the developer stack with disposable Foundry
services, the gate, the deployed PeriAgent image and real local Ollama.
Both requests used three model calls maximum and a 32,000-token budget.
No edits or restarts occurred between them.

| Model and mode | Execution | Reported input / output | Budget charge | Actions and answer |
| --- | --- | --- | --- | --- |
| granite4:350m, JSON | Finished at model call limit | 4,226 / 143 | 11,191 | One source request refused, no findings |
| Qwen3:4b, native | Finished with invalid model output | 2,122 / 1,024 | 5,042 | Invalid output, no findings |

The first attempt exposed a worker refusal when the pin reply omitted the
model suffix. The table records the rerun after correcting that mismatch.
The operator form refused an incorrect secret and accepted the disposable
gateway's admin secret for local enablement. The existing NEAR catalog
responded. Hosted execution, first-time setup with a real provider key
and priced accounting remain unverified. These observations close no gate.
