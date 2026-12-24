# Implementation plan: spec 030 (#551)

Planned against Foundry `1c02f64`. Nothing here is implemented.

## Changes

| Component | File | Change |
| --- | --- | --- |
| Gate policy | `gate/policy.awk` | unset, empty or `*`: write one quoted, anchored canonical-UUID regex key to `repositories.inc`. Keep list validation. Do **not** use `default 1`: the gateway and runtime rows require `listed=0` |
| Gate template | `gate/templates/default.conf.template` | none expected; `$gate_repository` is empty for non-evidence routes and cannot match the regex key |
| Adapter | `rag_orchestrator/src/core/investigation_options.py` | accept the versions in FR-020 and FR-021; per-version presence rule; reject null and empty under 0.13 |
| Consumer contract | `rag_orchestrator/tests/contracts/investigation_consumer.json`, `tests/test_investigation_contract.py`, `scripts/check_investigation_contract.py` | pin 0.13.0-draft and its committed hash; `permitted_repo_ids` no longer required |
| Product route | `rag_orchestrator/src/api/v1/product_investigate.py` | none expected: submission already requires the current ready generation; add tests for deleted, unknown, building and failed |
| Page | `frontend/src/components/InvestigationControls.tsx`, `frontend/src/Investigate.test.tsx` | null list means eligible; restricted-repository message; remove the "Eligibility unknown" state. Today `includes` on an absent list yields undefined |
| Product fixtures | `frontend/fixtures/product/investigation_options.json` | add an unrestricted case |
| Preflight | `scripts/investigation_preflight.py` | two modes; optional `--policy-file`; capabilities probe returns the contract version and accepts an absent list; exact expected wildcard key line; accept the runtime's unset, empty or `*` |
| Compose | `docker-compose.investigation.yml` | unchanged (`${PERIAGENT_REPO_IDS:-}` already passes empty) |
| Docs | `production-docker-compose.md` (policy, check table and verbatim probe), `mac-local-setup.md`, `windows-local-setup.md`, `.env.example`, `DOCS/notes/20261124-enabling-investigate.md`, `DOCS/status.md`; README only if a claim changes | default, optional restriction, order, rollback |
| Spec 023 | `spec.md` | dated notes at FR-035, FR-037, FR-046, FR-052, AC-17, AC-41, in the implementation PR, original wording preserved |

Not affected: ingestion and vector services, database (no migration), model
gateway and budgets, Gradio, MCP server, product API schema.

## Tests

- `tests/test_investigation_gate_config.py`: the current assertions that an empty
  or absent list denies all become wildcard assertions; add invalid `*` mixes.
- `tests/gate_docker`: run the matrix with unset, empty, `*` and a list; prove
  gateway and runtime decisions are identical; non-canonical IDs refused with zero
  deliveries.
- `tests/test_investigation_preflight.py`, `tests/gate_docker/test_preflight.py`:
  each consistent and mixed state, version mismatch.
- Orchestrator and frontend unit tests per FR-002, FR-003, FR-020 to FR-031.
- AC-01 to AC-09, AC-11 and AC-14: an isolated stack with mock model and the
  finished runtime image, recorded under `DOCS/test_results/`.

## Order

1. Owner reviews this spec and answers D1 to D4.
2. Runtime commits PA-10. Foundry records the committed hashes and checks them
   against those in spec.md; a changed file is reviewed again.
3. Foundry implementation PR (gate, adapter, page, preflight, docs, spec 023
   notes). CI green.
4. Isolated integration run (acceptance criteria).
5. Operator deploys.

## Deployment (operator only)

`scripts/prod-refresh.sh` rebuilds the orchestrator but **not** the frontend or the
gate. Both need their own rebuild, and preflight requires gate and orchestrator at
the same revision.

With D1, in order:

1. Record the running runtime image tag in the release env file before recreating
   anything (see the revision note below).
2. Foundry: orchestrator, frontend and gate. **Keep the list.** Behaviour is
   unchanged with the old runtime.
3. Runtime: deploy the PA-10 image and record its tag.
4. Remove the list from the policy input; recreate gate and runtime; run
   preflight in unrestricted mode.

Without D1, steps 2 and 3 are one outage window; in between, the options call
fails and no model can be selected.

| Combination | Result |
| --- | --- |
| New Foundry (D1), 0.12 runtime, list | works as today |
| New Foundry, 0.13 runtime, no list | the goal |
| Old Foundry, 0.13 runtime | options and preflight fail; no model selectable |
| Gate unrestricted, runtime listed | page shows the runtime's list; safe |
| Gate listed, runtime unrestricted | page offers every repository, the gate refuses evidence and runs end unanswered; preflight must fail this |

Rollback: restore the list **first**, then the runtime image, then Foundry if
needed.

## Deployment revision note

The release record's env file names an older runtime image tag than the one
running, so recreating from the recorded files downgrades the runtime. This is a
release-record defect independent of eligibility and is tracked separately.
