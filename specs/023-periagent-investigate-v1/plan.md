# Plan: Investigate V1

Spec: [spec.md](spec.md). Architecture and phasing accepted. Phases 1
and 2 are authorized and done, plus the records (R0) and bounded correction (R1)
of 2026-12-15 that move the consumer from contract 0.11.0 to 0.12.0-draft, and
Phase 3 slice 1 (T301, T303, static T304, done offline). The owner also
accepted corrected Slice 2 after independent review of local mock evidence.
T313 (#439), authorized for offline implementation and review only, is accepted
after independent review within its local verification scope.
T306 (slice 3), authorized for offline implementation only, is accepted after
independent review within its documented offline scope. The owner accepted
local T310 credential remediation on Windows and Linux on 2026-12-17. Remaining
operator work, signed tickets and live integration remain unauthorized.

## Reconciliation against 0.12.0-draft (accepted 2026-12-15)

The accepted target is 0.12.0-draft, SHA-256
`57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205`. R1 pinned the consumer to it.
The reconciliation was offline: the existing checker, re-pinned and with the
cancel erratum removed, reports no problem against the exact file, so the
request body, examples and vocabularies already conform.

What the new file changes for Foundry:

| Change | Effect | Where |
| --- | --- | --- |
| Cancel declared at the served path | the one erratum disappears | R1 re-pin |
| `permitted_repo_ids` required in capabilities; `per_request_repository` true | eligibility display | 5c |
| `settings_by_kind` and typed `features`, `llm_endpoints`, `effective` | options form, effective configuration | 5c, 5d |
| `Error.detail.field` gains `repo_id` and `llm_endpoint`; gateway names pass through | refusal messages | R1 |
| Accounting `complete`, `cost` and cancelled-run descriptions | wording | 5d |
| `foundry_unavailable` includes a failed first orient | wording | R1 |
| `SubmitRequest`, submit responses, run states' required members, `StopReason` and `ErrorCode` | unchanged | none |

**R1 scope (only):** re-pin; no active erratum; a missing-cancel-route drift
test; the three refusal-message decisions; repository-ID canonicalization at
the route boundary; error-body examples; a `foundry_unavailable` case.
Capabilities, cancellation, tickets, accounting presentation and later
phases are untouched.

### Integrated gates, all open

Offline conformance is not integrated verification. None of these has been
run: **G1** runtime network isolation; **G2** compatibility with the real
gateway; **G3** compatibility with the real evidence service; **G4**
cancellation propagation through the gate; **G5** provider accounting; **G6**
answer quality.

## Earlier reconciliation (0.3.0 adapter against 0.11.0, historical)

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

## What the proposed 0.12.0 did not yet define (answered 2026-12-15, historical)

The runtime side answered A1 to C4 in 0.12.0-draft and its final response
(typing, `settings_by_kind`, `effective`, field names, price prefixes); the
table is kept as the record of what was asked.

It adds the cancel path, `permitted_repo_ids` and corrected descriptions; these
objects were as untyped as in 0.11.0. **Nothing here blocked phases 1 to 4.**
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
| 3. Secure deployment configuration | loopback ports, dedicated network with gate, token volume | #519, #535 | phase 1; operator verification. Slice 1 (ports, token volume) done offline; corrected slice 2 accepted locally; slice 3 (T306) accepted within its offline scope |
| 4. First unpriced end-to-end run | first integrated checkpoint | #535, #440 | phases 2 and 3, **separate authorization** |
| 5. Product controls | 5a cancel, 5b recovery and retention, 5c settings and eligibility, 5d accounting, 5e partial findings | #439 | phase 4; 5c reads the 0.12.0 capabilities |
| 6. Final acceptance | AC-01 to AC-42 recorded | #440 | phase 5; priced and quality runs **separately authorized** |

The runtime states that it supports a gateway-only deployment (no direct model)
and per-request repositories, so phase 4 is no longer limited to one
repository; the repository must appear in the runtime's permitted list.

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

**Native Linux correction (T314, 2026-12-18).** An internal bridge alone
can reach host listeners. Require isolated IPv4 gateway mode on the internal
investigation network, no IPv6 and a single unprivileged runtime attachment
without raw sockets. Retain the existing named gate interfaces. A separate
Linux override gives only the three local Ollama consumers an ordinary
internal client bridge. Access depends on a separately approved host input
rule. See [operator checks](/DOCS/deployment/production-docker-compose.md#native-linux-ollama-access)
and [disposable results](verification.md#t314-native-linux-networking).

Residual either way: processes on the host and containers on the general network
can still reach unauthenticated model-running routes, `/generate` included. The
gate restricts the runtime only; #519 stays open for local and general-network
exposure.

## Gateway credential provisioning (#535, accepted)

A named volume `foundry-gateway-token`, written by the model service at
`/gateway-token` and mounted read-only by the runtime (file `caller-token`), in
both compose files. No `.env` edit and no code change. The model service writes the file
only when `LLM_GATEWAY_TOKEN` is not supplied; a supplied value is used instead
and the volume stays empty, which the runtime cannot recover from because it
does not read that variable when the token directory is set. **For the
integrated deployment `LLM_GATEWAY_TOKEN` must be unset in Foundry.** The
variable remains the route for a runtime on a separate host.

Still operator-provisioned: the runtime's API token as
`INVESTIGATION_SERVICE_TOKEN`, `INVESTIGATE_RUN_SECRET`, the runtime address, and
connection approval (with any price) through the gateway's admin routes.

## Phase 3 decisions and slices (owner, 2026-12-15)

The twelve decisions are in the specification. Their consequences for the build:

- **Binding.** Every `ports` entry in `docker-compose.yml` and
  `docker-compose.test.yml` reads `${FOUNDRY_BIND_ADDRESS:-127.0.0.1}:host:container`.
  Services reach each other by name and are unaffected; the host's own
  `localhost` still works, including the `prod-refresh.sh` health checks. What
  changes is reachability from other hosts, which now needs SSH forwarding or an
  explicit override. The Windows-to-Linux HTTP verification described in
  `DOCS/deployment/agent-execution-and-verification.md` must use a forwarded
  port, or the operator sets the variable.
- **Gate.** Compose profile `investigation` with `docker-compose.investigation.yml`; a `gate/` directory with its own
  Dockerfile and provenance labels, as the frontend has; alias
  `investigation-gate`; listener 8080 for the runtime (evidence and gateway)
  and 8081 for Foundry to the runtime (`periagent:8088`). Neither is published.
  The frontend already publishes host port 8080, but from its own container, so
  there is no conflict; this is confirmed again when the gate is built. Without
  the profile nothing about Ask changes, and `prod-refresh.sh` (which brings up
  the default services) does not start the gate.
- **Network and volume.** Foundry's compose creates `foundry-investigation`
  (`internal: true`) and `foundry-gateway-token`, each with an explicit `name:`.
  The volume belongs to the default services (the model service writes the
  token file), so it exists whether or not the gate profile is on; the network
  exists when the gate starts.
- **Prod override.** `docker-compose.prod.yml` replaces `llm_service` volumes
  with `!override`, so the token volume must be listed there too. The merged
  configurations are what is tested.
- **Cutover.** Today `/gateway-token` is in the container layer, so the caller
  token is already regenerated whenever the container is recreated. A named
  volume makes it stable from the first creation. Nothing in this repository
  reads that token (to be re-confirmed in code at the slice); an external
  consumer of the old value has to take the new one once.
- **Limits and timeouts.** A request-body limit above the gateway's
  `max_request_bytes` (1,048,576) by a stated margin, so that the gateway's own
  refusal is what a caller sees; a 330 s read timeout on the gateway routes. The
  nginx read timeout bounds idle time between two reads, not total execution;
  the total deadline stays with the runtime and the gateway. nginx cannot cap a
  response's size; response-size limits stay with the services, and buffer
  settings only decide whether a response spills to a temporary file.
- **Logs.** Route label only; no query, body, credential or pin; error paths and
  container output checked with synthetic canaries.

### Slices

| Slice | Tasks | State |
| --- | --- | --- |
| 1 | T301, T303 and their static tests (T304, part) | done offline 2026-12-15 ([verification.md](verification.md)) |
| 2 | T302, T308, T309, T305 and their tests (T304, rest) | T311 and T312 included, accepted for local mock coverage only ([verification.md](verification.md)) |
| 3 | T306 note and operator script | accepted after independent review, offline scope only ([verification.md](verification.md)) |
| Operator | T310 | Local rotation and container retirement accepted. Gateway migration and operational verification remain open. |
| Operator | T307a (probe container, no runtime), T307b (real runtime) | not authorized |

**Slice 2 originally made two intentional test updates** (not made in slice 1):

- `tests/test_frontend_packaging.py` assumes the frontend is the only
  profile-gated service (`test_frontend_is_opt_in_so_plain_up_and_prod_refresh_do_not_include_it`).
  The gate adds a second, `investigation`.
- `tests/test_compose_exposure.py` assumes `ragnet` is the only network
  (`test_the_default_service_set_and_its_network_are_unchanged`). The gate adds
  `foundry-investigation`.

Both are updated deliberately, keeping their guarantees: the default services
are unchanged, on `ragnet` only and independent of any profile service; Ask-only
operation needs no profile; only profile services may join the new network, and
the runtime is never on `ragnet`.

**Slice 2 additional requirements.** Separate listeners do not establish
source-network isolation. The tests cover access to each listener from each of
the two networks, show that no request can pick the upstream and that no
authentication or authorization is bypassed, and that Foundry's callers cannot
use the runtime-facing routes and vice versa. If they show a material gap, work
stops and the gap is reported; the architecture is not widened in place.

### Slice 2 security correction decision (#519, #535)

Use the investigation-only Compose override to name both bridge interfaces.
The unprivileged startup hook derives two distinct IPv4 networks, failing on
missing, extra or ambiguous attachments. Nginx geo uses the connection peer.
Require investigation on 8080 and Foundry on 8081 in addition to the raw map.
Keep loopback health separate. Check all 48 combinations and compare each
mock's request log, including zero deliveries for every denial.

One external operator list supplies both deployments. Generate a literal
membership map at startup. Recreate both on change. Slice 3 must verify
agreement against effective configuration and capabilities before enabling
integration. See the [deployment guide](../../DOCS/deployment/production-docker-compose.md).
T313 (#439) response limits passed independent review in local verification.
The runtime's corresponding limits are still to be checked before live use.

### Slice 2 gate (2026-12-16)

The accepted architecture is unchanged. What was decided inside it:

- **Files.** `gate/Dockerfile`, `gate/docker-entrypoint.d/25-gate-policy.sh`,
  `gate/policy.awk`, `gate/nginx.conf`, `gate/templates/default.conf.template`,
  `gate/snippets/proxy-common.conf`; service `investigation_gate` (profile
  `investigation`, container `investigation-gate`, no published port, no
  `depends_on`, no volume, no `env_file`, all capabilities dropped,
  `no-new-privileges`); network `foundry-investigation` (explicit name,
  `internal: true`). Base image `nginxinc/nginx-unprivileged:1.27-alpine`, the
  frontend's. Upstream names are environment values (`ORCHESTRATOR_URL`,
  `LLM_SERVICE_URL`, `RUNTIME_URL`) resolved per request, so the gate starts
  with none of them present. Compose's default render has neither the gate nor
  the network.
- **Allowlist.** In addition to source and repository checks, one `map` keyed on the listener port, the method and the raw
  `$request_uri`, with anchored patterns; anything else is 404. The listener is
  part of the key, so a route of one listener is 404 on the other from either
  network (AC-40). Repository and run IDs must be lowercase canonical UUIDs
  (Foundry now sends canonical IDs); a citation ID is 1 to 128 of
  `[A-Za-z0-9._~-]` not starting with `.`. A query string is accepted on the
  four evidence routes only and is passed through byte for byte; its values are
  not policed (the evidence service validates them). Matrix in
  `tests/gate_docker/matrix.py`, also run against the gate's own patterns by
  `tests/test_investigation_gate_config.py`.
- **Upstream choice.** The upstream comes from the route label and the
  environment only. An absolute-form request target is reduced to its path by
  nginx before routing, so it can reach only a listed route's own upstream.
- **Headers and credentials.** Two headers are the gate's own: `Host` names the
  upstream (nginx's default), never what the caller sent, and `Connection` is
  cleared (`proxy_set_header Connection ""`). `Authorization`, `X-Foundry-Pin`,
  `Idempotency-Key` and `Content-Type` are forwarded as the caller sent them,
  and the gate adds no credential. A missing or wrong credential is answered by
  the upstream, not by the gate.
- **Limits.** Runtime-to-Foundry request body 1536 KiB (margin 512 KiB over the
  model gateway's 1 MiB; the gateway's own refusal is what a caller between the
  two sees). Foundry-to-runtime request body 32 KiB (margin 16 KiB over the
  runtime's 16 KiB). Read timeout 330 s on the runtime-facing listener (a model
  call may take 305 s), 60 s on the Foundry-facing one (the adapter waits
  30 s between reads). The gate streams responses without a cap. Under T313
  (#439, FR-053) Foundry applies the 512 KiB decoded limit during reads of
  success and error bodies. The adapter uses the existing overall
  `INVESTIGATE_DEADLINE_SECONDS` setting (default 120 s). It requests identity
  and supports one gzip or zlib-wrapped deflate stream with bounded output.
  Unsupported or stacked encodings and incomplete streams fail closed.
  The runtime states limits
  of 4,000,000 B for gateway responses and 2,000,000 B for evidence. Verify
  those separately. The read timeout measures idle time between reads.
- **No retry.** `proxy_next_upstream off`, tries 1, and a client that goes away
  closes the upstream exchange (`proxy_ignore_client_abort off`).
- **Logs.** A route-label format only (time, listener, route label, method,
  status, upstream status, duration, bytes). No request line, query, header,
  body or address. `error_log` is `crit` because nginx's `error` level writes
  the request line, query included. The base image's own `nginx.conf` is
  replaced for that reason.
- **Health.** A third listener on the container's loopback (8082) serves the
  container health check and is reachable from no network.
- **Production tooling.** `docker-compose.prod.yml` gives the gate the same
  provenance build arguments. `scripts/prod-refresh.sh` is unchanged: a plain
  `compose build` and `up -d` do not build, recreate or label-check a profile
  service, and the script never removes orphans or runs `down`, so a running
  gate is left alone. Label verification of the gate image belongs to the
  slice 3 operator script (T306).
- **Tests.** `tests/gate_docker` (Docker, mock upstreams, a CI job of
  its own, left out of an ordinary `pytest tests/`),
  `tests/test_investigation_gate_config.py` (static), and
  `rag_orchestrator/tests/test_evidence_routes_make_no_model_calls.py` (AC-34).

### Slice 3 preflight (T306, owner decisions of 2026-12-16)

One read-only script, `scripts/investigation_preflight.py`, with its checks,
exit codes and manual equivalents in the
[release guide](../../DOCS/deployment/production-docker-compose.md#investigation-preflight-spec-023-t306).

1. **Two stages.** The infrastructure stage (no runtime) cannot satisfy FR-052
   and can never exit 0: its success is exit 3 and says it is not an integrated
   pass. Only the integrated stage exits 0, and only when every check passed.
2. **Capabilities** are read from inside the orchestrator container, so the
   token never leaves it.
3. **FR-044** is checked: capture off, and three distinct credentials resolved
   as the services resolve them.
4. **Release identity:** the gate image must carry the orchestrator's revision,
   so the gate is rebuilt at each release while integrated.
5. **AC-13 is split.** T307 records the route refusals. Disconnect, size and
   timeout behaviour through the gate stays mock evidence until G4.
6. **Runtime response limits** need implementation and verification evidence
   before T401.

The capabilities members the script reads are part of Foundry's consumer
definitions, so the pinned contract check covers them.

## Integration parameters stated by the runtime side (Phase 3 and 4 inputs)

Information from the runtime's interface summary and example capabilities,
restated as Foundry's requirements; the OpenAPI file takes precedence over
the explanatory documents. The binding default, token volume and gate have offline
coverage. The operator checks and live runtime remain outstanding.

**Names and ownership.** Foundry creates the network and the volume; the
runtime's files declare both `external`. Compose must give them explicit
`name:` values, `foundry-investigation` and `foundry-gateway-token`, or the
project name prefixes them and the runtime will not find them. The network is
`internal: true`, holds only the gate and the runtime (alias `periagent`,
port 8088), and publishes no port. The runtime must never be attached to
Foundry's general network, not even to fix a connection problem.

**Start order.** Foundry's stack first (the volume holds `caller-token`), then
the gate, whose first start creates the network, then the runtime. Drain runs before changing the operator policy.
Recreate both the runtime and the gate and recheck policy agreement before use.

**Token file.** `caller-token` in the volume, mounted read-only at
`/gateway-token` in the runtime, with `LLM_GATEWAY_TOKEN_DIR` set and
`LLM_GATEWAY_TOKEN` empty there. Contents: 43 base64url characters and at most
one trailing newline, readable by the runtime's user (uid 10001). The model
service writes it as mode 0644 in a 0755 directory, which satisfies this
(read in code 2026-12-15).

**Addresses.** The runtime's evidence URL, its evidence-confirmation URL and
its gateway URL are the same gate address, `http://<gate alias>:<port>`.
The orchestrator's `INVESTIGATION_SERVICE_URL` names the gate for the other
direction. Three different credentials: the runtime's API token (what Foundry
presents), its optional administrative token, and the gateway caller token.

**Allowed traffic (method and path, exact; everything else refused).**

| Direction | Routes | Limits stated by the runtime |
| --- | --- | --- |
| Foundry to runtime | `POST /v1/investigations`, `GET /v1/investigations/{id}`, `POST /v1/investigations/{id}/cancel`, `GET /v1/investigations/{id}/citations/{citation_id}`, `GET /v1/capabilities` (health stays on gate loopback only) | request at most 16 KiB, response at most 256 KiB; headers `Authorization`, `Idempotency-Key`, `Content-Type`; no administrative route |
| Runtime to evidence for listed repositories only | `GET /v1/repos/{id}/orient`, `source/files`, `source/read`, `locate` (query strings allowed) | no credential; response up to 2,000,000 bytes; the runtime waits 15 s |
| Runtime to gateway | `GET /v1/gateway/limits`, `POST /v1/gateway/pins`, `POST /v1/chat/completions` | headers `Authorization`, `X-Foundry-Pin`, `Content-Type`; request up to 1 MiB; response up to 4,000,000 bytes; a model call may take 305 s |

The gate therefore needs: an explicit request-body limit (the nginx default is
exactly 1 MiB); a read timeout of at least 320 s on the gateway routes;
response buffering that does not truncate; `X-Foundry-Pin` passed through;
upstream retry off; and a client disconnect propagated upstream so the
runtime's worker and connection end (G4).

**Phase 4 preflight (T401).**

- The integrated preflight exits 0 for the deployment as it will run.
- The runtime's response limits (4,000,000 B gateway, 2,000,000 B evidence) are
  implemented and verified, with the evidence recorded.
- Gateway ceilings are at or above the runtime's defaults. A default above a
  gateway ceiling is not lowered by the runtime: a submission that omits the
  setting is refused at the pin. Owner decision 4: this is an operator
  prerequisite, checked against `GET /v1/gateway/limits` and the runtime's
  capabilities before the first run. Foundry sends no explicit values until
  Phase 5c, and no resolution mechanism is added.
- The repository is listed in the runtime's permitted repositories (and
  Foundry has a current generation for it).
- The connection is unpriced for the first run, so no monetary ceiling is set
  in PeriAgent (its administrator `max_cost_usd` ceiling is the runtime's, not
  the gateway's): with that ceiling set, the runtime refuses any gateway
  connection that has no declared price. Set a token ceiling there only if
  token figures are wanted.
- `LLM_GATEWAY_TOKEN` is unset in Foundry; the volume holds the token file.
- T310 must be complete before **any live integration**. Local rotation is
  complete. The operator must still migrate from the direct model alias to
  an approved gateway connection and verify the effective configuration
  ([tasks.md](tasks.md)).

## Contract conformance (accepted: option B)

- `rag_orchestrator/tests/contracts/`: Foundry's own definitions of the shapes it
  sends and reads, and fixtures. Always run in CI. No text copied from the
  private file.
- `scripts/check_investigation_contract.py <file>`: verifies the pinned SHA-256,
  validates the same fixtures and request against the file, checks the used
  routes, and applies only the errata listed for that hash (none, from R1).
  Missing or altered file: non-zero exit. Mandatory before merging a
  contract-affecting change; the result is recorded in the PR.
- The check is run by hand against a file Foundry does not keep. Detecting
  contract drift automatically is a **future V1 release-hardening
  consideration**, not part of this plan.

## Verification

- Offline in CI: adapter and route tests on mock transports, Vitest, contract
  tests, compose assertions (bind addresses, network membership, gate allowlist).
- Operator, phase 3: AC-10, AC-11 and the route refusals of AC-13 on the Linux
  host. AC-13's disconnect, size and timeout behaviour stays open until G4.
- Phase 4: one owner-authorized run.
- Phase 6: the remaining criteria, including two repositories, cancel, gateway
  unavailable, restarts, replay, priced and quality assessment.
- Offline results are never recorded as integrated results. G1 to G6 (above)
  stay open until each has its own recorded run.

## Agreed with the runtime side (2026-12-15)

All five items below were answered in the runtime side's final response and
interface summary r5, as proposals from their side. They stay unverified
until the integrated gates pass.

1. The gate as the only address the runtime uses, for both evidence and gateway.
2. `internal: true`, and whether a direct model is needed.
3. Network `foundry-investigation`, runtime alias `periagent`, port 8088.
4. How the runtime reads the token (setting name, file or value).
5. A1 to C4 above.
