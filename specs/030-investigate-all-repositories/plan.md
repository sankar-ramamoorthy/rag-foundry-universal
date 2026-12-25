# Implementation plan: spec 030 (#551)

Planned against Foundry `1c02f64`. Nothing here is implemented, and nothing
starts until the owner approves the design.

## Changes

| Component | File | Change |
| --- | --- | --- |
| Pass | new module in `rag_orchestrator/src/core/` | create and verify (FR-010 to FR-012); constant-time comparison |
| Evidence routes | new router in `rag_orchestrator/src/api/v1/` | the four routes of FR-020, reusing the existing handlers; read the header from the request directly so validation errors cannot echo it |
| Submission | `core/investigation.py`, `core/investigation_http.py`, `api/v1/product_investigate.py` | create the pass and send it as a header |
| Gate policy | `gate/policy.awk` | unset, empty or `*`: one anchored canonical-UUID key in `repositories.inc` (not `default 1`: gateway and runtime rows require `listed=0`); write the evidence forwarding prefix as a generated include |
| Gate template | `gate/templates/default.conf.template` | `proxy_pass` the upstream plus that prefix plus the raw request target for evidence routes; other routes unchanged. Test that query bytes arrive unchanged |
| Adapter | `core/investigation_options.py` | versions, presence rule, `evidence_pass` (FR-050) |
| Consumer contract | `tests/contracts/investigation_consumer.json`, its test, `scripts/check_investigation_contract.py` | accept two versions. Pin the new hash only when PA-10 is final |
| Page | `InvestigationControls.tsx`, its test, product fixture | FR-060; remove "Eligibility unknown" |
| Preflight | `scripts/investigation_preflight.py` | FR-070, FR-071, including an in-container refusal probe |
| Docs | release guide, Mac and Windows setup, `.env.example`, enabling note, `DOCS/status.md` | default, list, order, rollback |
| Spec 023 | `spec.md` | dated notes at FR-035, FR-037, FR-046, FR-047, FR-052, AC-17, AC-41 and FR-017 (a later ticket resend needs a fresh pass), original wording kept |

Unchanged: ingestion and vector services (source reads already bind a generation
and cursors to their repository), database, model gateway, budgets, Gradio, MCP,
product API schema, compose files.

## Tests

- Unit: every pass refusal in FR-023, key separation from run IDs, expiry
  boundary, repeated `generation_id` parameters, a canary absent from logs and
  responses.
- `tests/gate_docker` and `tests/test_investigation_gate_config.py`: both modes;
  forwarded path and query bytes; the runtime cannot name either route family
  directly; today's deny-all assertions for an empty list change.
- Preflight: each case in AC-13.
- Frontend and adapter unit tests.
- Integration with the finished runtime and a mock model, recorded under
  `DOCS/test_results/`.

## Order

1. Owner approves the design and answers D5 to D7.
2. PA-10 takes up R1 to R6 and finishes; Foundry then reads and pins the final
   contract.
3. Foundry implementation PR, CI green.
4. Isolated integration run.
5. Operator deploys.

## Deployment (operator only)

`scripts/prod-refresh.sh` rebuilds the orchestrator but not the frontend or the
gate; each needs its own rebuild.

1. Make the release env file name the running runtime image (#597).
2. Foundry: orchestrator, frontend, gate. Keep the list. The old runtime ignores
   the pass header and behaves as today.
3. Runtime: deploy the new image, keep the list, record its tag.
4. Remove the list; recreate gate and runtime; run preflight.

| Combination | Result |
| --- | --- |
| New Foundry, 0.12 runtime, list | as today |
| New Foundry, new runtime, list | works; pass not enforced (D5) |
| New Foundry, new runtime, no list | the goal; pass enforced |
| New gate without list, runtime that sends no pass | every read refused |
| New gate without list, old orchestrator | every read 404 |
| Old Foundry, new runtime | model options and preflight fail |

Rollback: restore the list first, then the runtime image, then Foundry if needed.
A `0.12.0-draft` runtime does not start without a list, so keep the policy file.
