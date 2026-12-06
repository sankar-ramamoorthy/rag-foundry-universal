---
title: "Assessment: Foundry Investigate roadmap placement and five-package breakdown"
date: 2026-12-06
type: assessment
status: preliminary
summary: "Pre-filing review of the proposed Investigate work packages (WP1, WP2a, WP2b, WP3, WP4): tracker and roadmap overlap, ADR-057 reconciliation, baseline preservation, React reuse, dependencies. Nothing filed or implemented."
tags: [investigate, roadmap, adr-057, frontend, evaluation, phase-6]
related:
  - "[Provider connections and model selection assessment](/DOCS/notes/2026-12-06-provider-connections-and-model-selection-assessment.md)"
  - "[ADR-057](/DOCS/adr/ADR-057-react-typescript-product-frontend.md)"
  - "[Enabling Investigate](/DOCS/notes/20261124-enabling-investigate.md)"
  - "[LAB boundary note](/DOCS/notes/20261120-lab-boundary-and-communication-folder.md)"
---

# Assessment: Investigate roadmap placement and five-package breakdown

Read-only review requested by the owner before any issue is filed. Nothing here
is a decision, a roadmap change or authorization to implement. Principal
usability criterion carried through: **zero deployment changes for routine
experimentation with already configured models.** The LAB's longer-term
evolution into an independent evaluation environment is a separate initiative
and is not expanded here.

## Scope and limits of this review

- Read: the owner-supplied December 2026 product direction brief, vision note
  and evaluation findings (working documents not committed to this repository,
  so they are cited here by description only), ADR-057, the roadmap, `core/investigation.py`, the React frontend,
  `llm_service` model endpoints, and the bodies of #439, #207, #404, #440,
  #402, #386 and #200. Other issues were matched by title only.
- **Not read:** the two handoff documents that live in the LAB repository.
  The [boundary note](/DOCS/notes/20261120-lab-boundary-and-communication-folder.md)
  (rule 2) bars reading that repository, and the owner's pointer was an offer
  ("may help if you need"), not an instruction to waive the rule. The review
  therefore used the five-package structure as summarized in the brief, not the
  issue text. To review the text, place the files in `communication-folder` and
  state "use X for Y" (rule 3); record the SHA-256 as read.
- The "three architectural diagnostic cases" could not be identified from any
  Foundry-side document and are not guessed here.

## 1. Tracker overlap and roadmap placement

| Item | Relation to the proposal | Recommendation |
| --- | --- | --- |
| #207 (general agentic investigator, deferred) | **Direct conflict with WP3.** Bars any implementation, design spike or prototype until #197–#200 and #203 ship and evaluation shows a deterministic-workflow gap. The roadmap repeats it twice ("AG3 must measurably fail first"). #203 is open; #200's full gate is open. | Owner amends the gate on #207 and in the roadmap; do not route around it. See below for the basis. |
| #439 (Investigate adapter) | Adapter merged (#452); real run refused 2026-11-26 (`run_authorization_used`, PR #456). | Stay open as verification of the existing adapter. Its "out of scope: model selection, durable runs" items belong to WP2a and WP4; cross-link. |
| #402, #404 | Both describe Investigate as a "separate peri-agent". | Comment pointing at the reconciling ADR. |
| #440 | Its second pass covers Investigate and overlaps WP4's workflow qualification. | #440 = Ask gate; WP4 = Investigate gate (or fold). |
| #386, spec 010 | Ask evidence-byte budgets (Auto/Compact/Custom). `llm_service` already accepts `x-rag-capacity` and `x-rag-output-reserve`. | WP2a per-run overrides must build on this, not add a parallel settings schema. |
| #200 | Roadmap decision 2026-10-12: no per-consumer sufficiency logic. | WP3's "evidence gap" uses #200's obligation vocabulary. |
| #371, #361, #202, #478, #486, #370 | Already track the Dec 5 Ask evidence-delivery, README source-exposure, deletion and limitation findings. | Cite; do not refile. |
| #123, #375, #377, PR #378 | #123 (fallback masks provider failure) feeds WP2b; #375/#377/#378 (model ladder) overlap WP1 model comparisons. | Cite. |

**Basis for amending #207.** The Dec 5 evidence does not satisfy #207's own
gate: Ask's misses (Q06–Q09) are evidence-delivery problems tracked elsewhere,
and Investigate's failures were execution and delivery failures. The honest
basis is different: an Investigate mode already ships through #439, and the work
is making it usable. Record that on #207 and in the roadmap.

**Placement.** Phase 6 is correct. `DOCS/audit/07-Roadmap.md` does not mention
#402, ADR-057 or the React frontend, and workstream P still reads "before any
wholesale Gradio replacement". Proposed: WP1 under workstream E (shared
evaluation); WP2a, WP2b, WP3, WP4 under P (product experience); one small
roadmap PR to add the frontend line and relabel #207. Each issue states
"Roadmap phase: Phase 6, workstream X" (constitution Principle VI).

## 2. Reconciling ADR-057 with Foundry-owned Investigate

ADR-057 §6 ("the peri-agent stays a separate service behind this API
boundary") sits in a decision about Foundry owning the product API. Its context
says the agent project is a customer that supplies API requirements and that no
other repository modifies Foundry. The text contains no isolation or
performance argument for process separation; the decision follows from who
builds the agent, not from a finding about where investigation should run.

The seam already exists: `core/investigation.py` defines an
`InvestigationBackend` Protocol (disabled, fixture and http backends), signed run
IDs, scope validation and the stale-generation fence.

**Proposed amending ADR** (status note on ADR-057, as with the ADR-030
amendment; check the next free ADR number at filing). It separates three
questions:

1. **Ownership.** Foundry owns the contract, run identity, generation pin,
   outcome vocabulary, citation verification and authorization.
2. **Logical module.** Foundry-owned execution implements the same Protocol.
3. **Physical placement.** Left open. The http backend (the LAB prototype)
   remains a valid deployment choice.

Decide placement at WP3 exit against stated criteria: zero deployment change;
restart behavior (#205 is deferred); event-loop and memory isolation for a run
of about five minutes (the #270/#271 history); concurrency. Constraint on WP3
now: no request-scoped state and no orchestrator internals inside the loop, so
placement can move later. ADR-057 §3 (the UI holds presentation state only) is
unchanged.

## 3. Preserving the ten-question baseline

- One manifest, **two tiers, scored and reported separately, never one pass
  rate**: the ten implementation-grounded questions (Q01–Q10) and the three
  architectural diagnostic cases (identity to be confirmed by the owner).
- Q01–Q10 are a **development set**, already inspected and not held-out
  ([ADR-054](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)).
  Ground truth must be prepared independently at commit `f854303e`.
- Pin the commit and the corpus certification, not only `generation_id`: the
  #292/#286 history shows re-ingests losing pinned generations.
- Keep the Dec 5 results as historical and provisional (5 pass including
  qualified, 3 partial, 2 implementation correctness not established). Do not
  restate as 50%. Q01 alone was repeated, Q06's byte count is missing, and Q07
  and Q09 need clearer scoring scope before freezing.
- WP1's Ask arm can run now. Its Investigate arm, and any claim that
  Investigate earns its cost, wait on WP3.

## 4. React frontend: reuse assessment (design only)

**Exists.** `App.tsx` stacks Orient, Ask, Investigate and Locate in one column.
Already shared: `SourceViewer`/`ViewerTarget`, generation-keyed remount plus
`onStale`, `ErrorNotice`, `useRequest`, `RepoPicker`. The typed client is
generated from the committed `frontend/openapi/product.openapi.json`.
Per-state fixtures, `fakeApi` and three test files exist.

**Duplication and gaps.**

- The question form is duplicated (`maxLength` 8192 in Ask, 2000 in Investigate).
- Run-list and mounted-ref boilerplate appears three times.
- Citation rendering exists twice (`CitationRow` in Ask; an inline evidence list
  in Investigate), each with its own older-generation rule.
- No model selection in the UI. Backend `AskRequest` already accepts
  `provider`/`model` and returns `model_used`. `llm_service` `GET /v1/models`
  returns aliases, default, endpoints and providers but is reached only through
  the legacy orchestrator `/models`, outside the product OpenAPI.
- Investigate polls every 2 s, reports only `running`/`finished`, has a 300 s
  client wait, no cancel and no progress.

**Recommended shape (no router, no rewrite).**

1. Extract `QuestionForm` (question, model select, collapsed advanced
   settings), one `Citations` component and a `useRun` hook.
2. Replace the two stacked sections with one workspace and an Ask|Investigate
   toggle, still gated by capabilities.
3. Keep `SourceViewer` as the evidence pane.
4. Carry progress (elapsed time, tool and model call counts against bounds) on
   the run record over existing polling; no SSE.
5. Add a collapsible execution record (effective settings, IDs).
6. Extend `/v1/product/capabilities` with models, supported settings and admin
   bounds so the UI renders from server truth.

Defer the three-column shell and History/Models/Settings pages; they imply a
router. The three existing test files are the regression net and stay green
unchanged through the refactor. Private model reasoning is never shown as
progress.

## 5. Dependencies and unnecessary abstractions

**Suggested chain** (to compare with the handoff): WP2a → WP2b → WP3;
WP2a → WP4 (Ask increment); WP3 → WP4 (Investigate increment); WP1
independent for its Ask arm. WP4 has two different dependencies, so write its
acceptance in two stages or it will stay open as #439 did.

- **WP2a quick win.** The http adapter already sends `model_alias` per submit,
  but the value comes from the fixed `INVESTIGATION_MODEL_ALIAS` env var.
  Taking it per run from an allowlist is cheap. The service's own aliases are
  LAB-owned; an unknown alias returns `unavailable_selection`.
- **WP2b is the one real new surface.** `llm_service` `/generate` takes only
  `context` and `query`: no per-call output cap, timeout, response format or
  message turns. A minimal messages endpoint that reuses the registry, fallback
  chain and provider capture is justified. The fallback chain can silently
  change the model, so record the effective model per call or disable fallback
  for Investigate. Cost accounting currently lives in the LAB service: record
  tokens, resolved model and provider-reported cost when present, mark unknown
  costs explicitly, and do not build a ledger.
- **Reuse, do not reimplement:** signed run IDs, scope validation, the
  stale-generation fence, citation verification, provider capture, the
  `llm_service` registry.
- **Avoid:** a new model catalogue ("qualified for Investigate" can be a tag on
  an alias entry); a run database, queue or worker, SSE, resumable runs (the
  no-migration signed-ID design stays; #205 is separate); a generic policy
  engine (two named profiles, product default and strict experiment, as
  config); new observability (extend the existing trace/repo/generation
  headers with run ID and call index); automatic routing.

**Testable form of the principal criterion.** Two consecutive product requests
use different configured aliases and one changed supported setting; each
response returns its effective values; container `StartedAt` is unchanged; an
unsupported option is rejected with a 4xx before any inference. Provable
locally on `docker-compose.test.yml`; deployed verification stays
operator-owned ([agent execution and verification](/DOCS/deployment/agent-execution-and-verification.md)).

## Recommended refinements before filing

1. Owner decision: amend #207's gate on the basis above.
2. Draft the amending ADR and the small roadmap PR.
3. Rescope WP2a to build on #386/spec 010 and `GET /v1/models`.
4. WP1: two-tier manifest, pinned commit plus corpus certification, historical
   Dec 5 results preserved as provisional.
5. WP4: two-stage acceptance; Ask increment after WP2a, Investigate increment
   after WP3.
6. Every issue cites "Roadmap phase: Phase 6, workstream X" and states
   acceptance criteria observable through HTTP or database state.
7. Owner to identify the three architectural diagnostic cases and decide
   whether the handoff texts are to be reviewed through `communication-folder`.
