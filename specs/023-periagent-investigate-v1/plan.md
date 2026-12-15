# Plan: Investigate V1

Spec: [spec.md](spec.md). Accepted in architecture and phasing; only Phases 1
and 2 are authorized. The gate and the signed submission ticket are accepted in principle
(2026-12-14); that does not authorize implementing them.

## Contract reconciliation (0.3.0 adapter against 0.11.0)

The adapter's request and test bodies still validate against 0.11.0. New behavior
is unhandled:

| Contract 0.11.0 | Foundry at planning | Change | Phase |
| --- | --- | --- | --- |
| `cancelled` status | reported as unavailable | product status | 1 |
| `llm_unavailable` (503 and failure code) | generic | message | 1 |
| `invalid_setting`, `over_ceiling`, `unsupported_setting`, `ceilings_unavailable`, `idempotency_conflict` | generic | message, with known field and limit | 1 |
| `unavailable_selection` by `field` | always "configured model" | connection, repository or general | 1 |
| stop reasons `token_budget`, `cost_budget`, `cost_cap`, `cost_unknown`, `model_exhausted`, `scope_mismatch`, `invalid_source` | raw code | labels | 1 |
| `repo_id`, `provenance.repo_id` | not checked | check | 1 |
| `limitations`, `rejected_citations` | not displayed; count only | display | 1 |
| `llm_endpoint: "foundry"`, connection as `model_alias` | not sent; one env alias | send | 2 |
| cancel route (erratum) | none | route and button | 5a |
| `Idempotency-Key` replay | new key per call | signed ticket | 5b |
| `capabilities`, `limits`, `model_settings` | none | options route and form | 5c |
| `permitted_repo_ids` (0.12.0) | none | offer only listed repositories | 5c |
| `effective`, `gateway`, elapsed time, `token_usage`, `cost` | dropped | show | 5d |
| `partial_findings` and flags | dropped | display | 5e |

## What the proposed 0.12.0 does not yet define

It adds the cancel path, `permitted_repo_ids` and corrected descriptions; these
objects are as untyped as in 0.11.0. **Nothing here blocks phases 1 to 4.**
"Documentation" means stating what the service already does; "runtime" means its
behavior may have to change. No general schema redesign is wanted.

| # | Missing | Kind | Blocks |
| --- | --- | --- | --- |
| A1 | Members and types of `llm_endpoints.foundry` (`available`, `connections`, `cost_budget`; can `ceiling` be null) | documentation | 5c |
| A2 | `features.cancellation`, `per_request_repository`, `monetary_enforcement`, `durable_findings` declared as booleans | documentation | 5 |
| A3 | Where a gateway run's per-setting support, default and bounds are reported, by `kind`. `settings` describes the default direct alias, which a gateway-only deployment does not have | documentation if already reported (one example response answers it), otherwise runtime | 5c |
| A4 | Whether advertised maxima already apply the gateway's ceilings | documentation; runtime only if they are to be applied | 5c |
| B1 | Members of `effective.limits` and `model_settings`; unset as absent or null; whether `wall_seconds` is always present | documentation | 5c, 5d |
| B2 | `effective.sources` as a map to its four values | documentation | 5d |
| B3 | A completed run's `cost` as `CostUsage` for a gateway money budget (now `object, string or null`) | documentation | 5d |
| C1 | The values of `detail.field`; whether gateway names (`run_seconds`, `max_output_tokens`, `context_window`) arrive as contract names | documentation; runtime only if not translated | message detail |
| C2 | `field: "repo_id"` is in the delta note, not the artifact | documentation (behavior already planned) | message detail |
| C3 | The `field` of `unavailable_selection` when no gateway is configured | documentation | message detail |
| C4 | Price reasons exist only as message prefixes: declare them stable | documentation | 5c |

Gateway refusals are otherwise described on the submission route's 422 and 503
responses.

**Not needed:** per-connection price presence (the gateway's limits reply has
none, so it would need a gateway change), administrative ceiling routes,
`outcomes`, `coverage`, direct aliases, configuration digests, an active run ID
on `run_in_progress`, a lookup by idempotency key.

## Phases

| Phase | Result | Issue | Needs |
| --- | --- | --- | --- |
| 1. Contract and adapter compatibility | 0.11.0 states and errors handled; reproducible conformance | #439 | **authorized** |
| 2. Minimum gateway investigation | submissions go through the gateway; offline proof | #439 | **authorized**, phase 1 |
| 3. Secure deployment configuration | loopback ports, dedicated network with gate, token volume | #519, #535 | phase 1; operator verification |
| 4. First unpriced end-to-end run | first integrated checkpoint | #535, #440 | phases 2 and 3, **separate authorization** |
| 5. Product controls | 5a cancel, 5b recovery and retention, 5c settings and eligibility, 5d accounting, 5e partial findings | #439 | phase 4; 5c needs A1 to A4 and 0.12.0 |
| 6. Final acceptance | AC-01 to AC-37 recorded | #440 | phase 5; priced and quality runs **separately authorized** |

Phases 1 to 3 do not depend on 0.12.0. On 0.11.0, phase 4 is limited to the
deployment's one configured repository, and today's service may also need a
direct model configured even for gateway runs (to be confirmed).

## Design

**Where code changes.** `core/investigation.py`, `core/investigation_http.py`,
`api/v1/product_investigate.py`, `frontend/src/components/InvestigatePanel.tsx`
and its API client. No new application service, database table or gateway code.

**Model selection.** Connections come from the runtime's `capabilities`.
`INVESTIGATION_MODEL_ALIAS` becomes the default connection. The orchestrator
holds no gateway token and calls no gateway route.

**Recovery (5b).** Without server storage Foundry cannot know whether a lost
submission was admitted, and a flag from the browser would be untrusted. So:

1. `POST .../investigations/tickets` checks the generation is current and returns
   a signed ticket: repository, generation, exact upstream body, idempotency key,
   expiry (one hour).
2. The browser stores the ticket, then submits it. Recovery is the same request.
3. On submit Foundry checks signature, expiry and repository, then forwards the
   signed bytes. If the generation is no longer current, the runtime answers
   either **200** (admitted earlier: return the run; evidence withheld, lifecycle
   and cancel available) or **202** (never admitted: it will end
   `stale_generation` before any model call; Foundry cancels it and answers
   stale).

Run IDs are a signature over repository, generation and upstream ID, so a replay
yields the same ID. The accepted residual: case 202 creates a runtime record that
briefly holds the one active slot. Avoiding that would need a replay-only request
in the runtime, which is not proposed. 5b therefore needs 5a's cancel method.

Accepted in principle, with the one-hour expiry. In case 202 there must be no
model call and no provider charge, and the run must end and release the slot.
If Foundry's cancel fails, the contract's stale-generation ending still applies;
Foundry reports the failure and returns the admitted run's ID so that it can be
observed and cancelled. Both paths are tested in 5b.

**Accounting.** Runtime objects are copied into typed product models without
arithmetic. A token ceiling set in the runtime gives every run token figures.

**Gateway.** No code change. A 300 s run needs a 315 s pin run time, which is the
built-in ceiling. A context window above 32,768 needs the ceiling raised by the
operator. A money budget needs a declared **USD** price for the connection;
OpenRouter cannot be priced; native local Ollama may be declared at zero.

## Retention across repository changes and reloads (accepted)

Move the run list above the repository-and-generation view key and mirror it to
`sessionStorage`. Signed run IDs carry repository and generation, so reading and
cancelling work from any view. It does not survive closing the tab or changing
`INVESTIGATE_RUN_SECRET`.

## Partial findings (accepted, 5e)

The finding shape is the one already validated, and each citation carries its own
repository and generation. Depends on 5a, which makes `failed` and `cancelled`
records instead of errors. 5e also changes a completed run on a replaced
generation from a `stale` error to a record with evidence withheld (FR-064).

## Exposure and isolation (#519)

Published on all interfaces today: 5434 (database, with a password written in
`docker-compose.yml`), 8001, 8002, 8003, 8004 and 7860. Only 8080 is loopback.
`docker-compose.test.yml` also publishes 5433.

| Depends on | Effect of loopback binding |
| --- | --- |
| Containers calling each other, the runtime | none |
| `scripts/prod-refresh.sh` checks, host `alembic`, Vite proxy, README examples | none on the same host |
| Development from the second machine; experiment scripts with `--host`; a remote browser | needs SSH forwarding |

1. Publish every port as `${FOUNDRY_BIND_ADDRESS:-127.0.0.1}:…`. SSH forwarding
   is preferred. A non-loopback bind address is reachable from containers and is
   **not allowed for integrated runs**. On Linux, verify AC-10 from a second
   host: some older Docker Engine releases let same-segment hosts reach
   loopback-published ports.

### Model execution by the runtime (C4)

Authenticating `/generate` alone does **not** stop the runtime executing models:
the orchestrator's `/v1/rag`, `/v1/rag/simple`, evidence and product Ask routes
call `/generate` for any caller that reaches them.

| Option | Closes | Cost |
| --- | --- | --- |
| Internal service token on `llm_service` `/generate` and summarize | direct calls only; orchestrator routes stay open | code in three services, a new credential |
| **A path allowlist gate on the dedicated network (recommended)** | every route not listed, on both services | one nginx service and config file; no application code, no credential |
| Both | also protects `/generate` from other local callers | both |

**The gate (accepted in principle).** One nginx container (the image and pattern the
frontend already uses), the only Foundry member of `foundry-investigation`:

- From the runtime: `GET /v1/repos/{id}/orient`, `source/files`, `source/read`,
  `locate` to the orchestrator; `GET /v1/gateway/limits`,
  `POST /v1/gateway/pins`, `POST /v1/chat/completions` to the model service.
  Everything else is 404.
- To the runtime: the orchestrator's `INVESTIGATION_SERVICE_URL` names the gate,
  which forwards to the runtime.
- Must keep gateway behavior: client disconnect closes the upstream request, no
  retries, no buffering of credentials to logs, request size and read timeouts
  no lower than the gateway's highest settable values.

Requirements (FR-046 to FR-048):

- Match method and path exactly; refuse everything else. Decide on the raw and
  the normalized path so that encoded or normalized variants cannot differ
  between the gate and the service behind it.
- Pass authentication through unchanged. Never retry model inference.
- Log no credentials, bodies or query text.
- Publish no gate port on the host, and leave no published port as a way around
  it.
- Restrict Foundry to runtime traffic to the routes Foundry uses.
- Ask and ingestion are unchanged.

**Evidence routes and models, read in code 2026-12-14:** `orient`,
`source/files` and `source/read` call ingestion reads only. `locate` also runs
the execution policy, in `python_inventory` mode with no model proposer, which
only finds and reads source. None calls generation, embedding or summarization.
AC-34 keeps this true by test, because a change behind an allowed route would
otherwise open a path to a model.

This replaces the previously approved network membership (the orchestrator and
model service are no longer joined to the network). The owner accepted that in
principle on 2026-12-14.

**Also recommended:** make the network `internal`, with the runtime attached
only to it. It then has no route to host ports, a host Ollama or the internet.
This depends on the runtime needing no direct model (to be agreed).

Residual either way: processes on the host and containers on the general network
can still reach unauthenticated model-running routes, `/generate` included. The
gate restricts the runtime only; #519 stays open for local and general-network
exposure.

## Gateway credential provisioning (#535, accepted)

A named volume `foundry-gateway-token`, written by the model service at
`/gateway-token` and mounted read-only by the runtime (file `caller-token`), in
both compose files. No `.env` edit and no code change. A supplied
`LLM_GATEWAY_TOKEN` remains the fallback for separate hosts.

Still operator-provisioned: the runtime's API token as
`INVESTIGATION_SERVICE_TOKEN`, `INVESTIGATE_RUN_SECRET`, the runtime address, and
connection approval (with any price) through the gateway's admin routes.

## Contract conformance (accepted: option B)

- `rag_orchestrator/tests/contracts/`: Foundry's own definitions of the shapes it
  sends and reads, and fixtures. Always run in CI. No text copied from the
  private file.
- `scripts/check_investigation_contract.py <file>`: verifies the pinned SHA-256,
  validates the same fixtures and request against the file, checks the used
  routes, and applies only the errata listed for that hash. Missing or altered
  file: non-zero exit. Mandatory before merging a contract-affecting change; the
  result is recorded in the PR.

## Verification

- Offline in CI: adapter and route tests on mock transports, Vitest, contract
  tests, compose assertions (bind addresses, network membership, gate allowlist).
- Operator, phase 3: AC-10, AC-11 and AC-13 on the Linux host.
- Phase 4: one owner-authorized run.
- Phase 6: the remaining criteria, including two repositories, cancel, gateway
  unavailable, restarts, replay, priced and quality assessment.

## Still to agree with the runtime side

1. The gate as the only address the runtime uses, for both evidence and gateway.
2. `internal: true`, and whether a direct model is needed.
3. Network `foundry-investigation`, runtime alias `periagent`, port 8088.
4. How the runtime reads the token (setting name, file or value).
5. A1 to C4 above.
