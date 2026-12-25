---
title: "Enabling Investigate on a Foundry deployment"
date: 2026-11-24
type: note
status: current
tags: [frontend, investigate, deployment, phase-6]
related:
  - "[Issue #439](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/439)"
  - "[ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md)"
  - "[Access enforcement review](/DOCS/notes/20261124-product-api-access-enforcement-review.md)"
  - "[Verification plan](/specs/016-product-frontend/verification-plan.md)"
---

# Enabling Investigate

Investigate is off by default. When it is off, `GET /v1/product/capabilities`
reports `"investigate": false` and the UI does not show the mode. Ask is
unaffected either way.

## Settings

All are environment variables on the **orchestrator**. None has a default
address, token, secret or model, and none is sent to the browser.

| Variable | Meaning |
| --- | --- |
| `INVESTIGATE_BACKEND` | `disabled` (default), `fixture` or `http`. |
| `INVESTIGATE_RUN_SECRET` | A long random string. It signs run IDs so a run can only be read back through the repository and generation it was started for, and the per-run evidence passes. Required for any backend. Changing it makes open run IDs unreadable and invalidates passes. |
| `INVESTIGATION_SERVICE_URL` | Address of the investigation service, reachable from the orchestrator only. `http` backend. |
| `INVESTIGATION_SERVICE_TOKEN` | Bearer token the service expects. `http` backend. |
| `INVESTIGATION_MODEL_ALIAS` | Optional. The name of an **approved gateway connection**, used only for submissions that select no connection and model. The React UI selects both for each run. `http` backend. |
| `INVESTIGATE_DEADLINE_SECONDS` | Per-call deadline to the service, default 120. |

With `http`, if the URL or token is missing the mode stays off and the
orchestrator logs why. Commented entries for all of these are in
`.env.example`.

## Which repositories can be investigated

With no repository list, every ready repository is eligible as soon as
ingestion finishes; nothing is configured or restarted. Each run then carries a
signed pass that lets it read only its own repository and generation. Setting
`PERIAGENT_REPO_IDS` restricts Investigate to the listed repositories. The
settings, the upgrade order and the limits of the pass are in the
[release guide](/DOCS/deployment/production-docker-compose.md) and
[spec 030](/specs/030-investigate-all-repositories/spec.md).

## The model connection

Since [PR #541](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/541)
the React UI discovers models and the user picks a connection and model for each
run. It lists the standard local Ollama endpoint and a configured NEAR AI
endpoint, once approved. **Operator setup** on the same page approves an
endpoint, sets up NEAR AI for the first time and declares prices; see
[model selection](/specs/023-periagent-investigate-v1/runtime-model-selection.md).
Discovery reads the registry's `endpoints`, which the Mac local-only registry
does not declare. The rest of this section also applies to the optional alias.

Every submission goes through the Foundry gateway (`llm_endpoint: "foundry"`).
There is no option to use the service's own direct model aliases, and a refused
run is not retried another way.

- **The connection must be approved.** The gateway denies by default. Aliases
  that point to the standard local Ollama have a built-in approval. Anything
  else needs the administrator to approve it, with `X-Admin-Secret`, through
  `PUT /v1/gateway/admin/settings`:

  ```json
  {"approve": [{"kind": "alias", "name": "<connection name>"}]}
  ```

  For `INVESTIGATION_MODEL_ALIAS` use a model alias, so that the name stands
  for exactly one model. An endpoint approval covers every model on it. The
  [price declaration guide](/DOCS/deployment/gateway-price-declarations.md)
  describes the same administrator route.
- **Check the name.** `GET /v1/gateway/limits`, with the gateway caller token,
  lists the approved connections. `INVESTIGATION_MODEL_ALIAS`, if set, must be
  one of those names.
- **The service needs the gateway too.** It must be configured with the
  gateway's address and caller token. The token volume, the isolated network and
  a [preflight](/DOCS/deployment/production-docker-compose.md#investigation-preflight-spec-023-t306)
  are described in [spec 023](/specs/023-periagent-investigate-v1/spec.md)
  (phase 3, #535).

### Moving from a direct model alias

A deployment that set `INVESTIGATION_MODEL_ALIAS` to one of the service's own
model aliases has every new run refused once it runs this version. Ask is not
affected. In this order:

1. Configure the service with the gateway's address and caller token. It needs a
   network path to the gateway: the
   [investigation gate](/DOCS/deployment/production-docker-compose.md#the-investigation-gate-spec-023-opt-in),
   which needs `LLM_GATEWAY_TOKEN` unset in Foundry.
2. Approve the connection (above), unless it is a standard local Ollama alias.
3. Confirm its name in `GET /v1/gateway/limits`.
4. Set `INVESTIGATION_MODEL_ALIAS` to that name.
5. Deploy this version and **recreate** the orchestrator. A restart keeps the
   old environment.
6. Run the preflight. Enable only after its integrated stage exits 0.

## Credential checks before deployment (T310)

Windows and Linux each completed precautionary rotation on 2026-12-17 after
suspected exposure. See the [local verification limits](/specs/023-periagent-investigate-v1/verification.md#t310-local-credential-remediation-2026-12-17).
Before deployment, ensure any other environment that used the affected values
has also rotated them. Verify that `INVESTIGATION_SERVICE_TOKEN` matches the
runtime token within that environment and that Foundry uses the replacement
`INVESTIGATE_RUN_SECRET`. A new run secret makes earlier run IDs unreadable.
T310 remains open for gateway migration and operational verification.

## Trying the screens without the service

`INVESTIGATE_BACKEND=fixture` with a run secret serves clearly labeled
synthetic runs ("Synthetic fixture data"). It reads no repository and calls no
model.

## What to expect from the real service

These come from the service's contract (0.13.0-draft; 0.12.0-draft is also read
during [spec 030](/specs/030-investigate-all-repositories/spec.md)'s transition; see [spec 023](/specs/023-periagent-investigate-v1/spec.md)). Most have
not been checked against a run:

- **One active run at a time.** A second submission while one is running is
  shown as "Another investigation is running. Try again when it finishes."
- **A deployment may allow only a limited number of runs.** That is shown as
  "This deployment has no further investigation runs available."
- **A refusal names its cause** where the service does: the model connection,
  the repository, a setting and its limit, or an unavailable model gateway. No
  run is started and no direct model is used instead. A service with no model gateway configured is
  reported as "No model gateway is configured for the investigation service", a
  repository outside the service's list as a repository refusal, and a refusal
  with no field as a general refusal, never as a repository problem. Repository
  identifiers are canonicalized (lowercase, hyphenated) before they are sent.
- **The service may be gateway-only.** It can run with no direct model of its
  own. Foundry never sends a direct selection and never falls back to one.
- **A run can end because Foundry's evidence could not be read.** If the first
  read of the repository fails, the run ends before any model call with the
  stop reason `foundry_unavailable`, no findings and no charge.
- **`partial` and `none` are normal.** The UI shows the stop reason, the
  limitations the service reported and any rejected citations. A run that ends
  without an answer is shown as `failed` (with its short failure code) or
  `cancelled`, not as a service outage. Foundry cannot cancel a run yet.
- **A long run** is polled for 330 s; after that the UI offers to check again.
- **The pin.** Foundry sends the generation the user was shown. If the
  repository is re-indexed first, the run ends `stale_generation` and the UI
  asks the user to refresh.
- **Recorded excerpts.** Each citation can show the text the investigation
  stored. It is not read from the repository now and may differ from the
  current source; the UI says so.

## What this does not do

Enabling the mode authorizes nothing. A real investigation contacts the
investigation service and its model host, which is a separate decision for the
owner each time it is wanted. The first-release audience is a single local
user ([access review](/DOCS/notes/20261124-product-api-access-enforcement-review.md));
turning Investigate on does not change that.

## Verification state

The adapter is tested against mock transports, with contract tests for what it
sends and reads. The comparison with the service's private contract file is run
locally with `scripts/check_investigation_contract.py`, which fails if the file
is absent or not the pinned one.

As of 2026-12-20 one developer deployment on Linux has run the real service
through the gateway with local and hosted models. Hosted runs returned supported
findings; no local run has. This is not acceptance: the integrated gates in
[spec 023](/specs/023-periagent-investigate-v1/spec.md) remain open, a clean
install and macOS are unverified, and hosted price accounting has not been
verified. Cancellation from Foundry is not built.
