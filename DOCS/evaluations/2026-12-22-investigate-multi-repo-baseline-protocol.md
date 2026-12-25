---
title: "Investigate multi-repository baseline protocol (DRAFT)"
date: 2026-12-22
type: evaluation
status: draft
tags: [evaluation, investigate, baseline, httpx, mealie, py-coding-agent, issue-565]
related:
  - "[Issue #565](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/565)"
  - "[httpx run analysis](/DOCS/notes/2026-12-22-httpx-investigate-run-analysis.md)"
  - "[httpx triage and verifier test matrix](/DOCS/notes/2026-12-22-httpx-investigate-triage-and-test-plan.md)"
  - "[ADR-054: evaluation dataset isolation](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)"
  - "[#359 protocol (frozen)](/DOCS/evaluations/2026-11-13-359-route-grounded-evidence-selection-protocol.md)"
  - "[#345 inference-baseline protocol](/DOCS/evaluations/2026-11-12-inference-baseline-protocol.md)"
  - "[Source-range protocol](/DOCS/evaluations/2026-11-16-379-source-range-protocol.md)"
---

# Investigate multi-repository baseline protocol

**Status: draft for the owner. Nothing is run, built or changed by this
document.** It follows the owner's decision of 2026-12-22 to gather data and
experiments before starting any of #565's follow-ups. Roadmap: Phase 6.

## 1. Question

Across three repositories of different shapes, how well does Investigate
discover, read, connect, verify and explain implementation evidence today, and
**which layer loses it when it fails**: Foundry's delivery, the agent's
planning, the verifier, the result display, or a resource limit?

The output is a baseline and a failure classification. It authorises no change.

## 2. Evidence classes (ADR-054)

| Repository | Class | Why |
|---|---|---|
| `encode/httpx` | Development | Already studied (#565). Questions may be read and fixes shaped against it. |
| `sankar-ramamoorthy/py-coding-agent` | Development | Studied in October ([report](/DOCS/test_results/2026-10-10-py-coding-agent-real-repo-verification.md)). |
| `mealie-recipes/mealie` | **Independent-question validation** | The repository was studied in November (#359, route evidence), so it is not unseen. The questions are new and sealed, which gives question-level independence only. It is **not** a held-out repository in the ADR-054 sense. |

ADR-054 reserves previously unseen repositories for held-out generalisation, and
mealie no longer qualifies. A genuinely unseen fourth repository is reserved for a
later generalisation test and is not named, read or ingested here.

A fix is developed on the two development repositories and confirmed once on the
sealed mealie questions. That confirmation shows the fix holds on new questions
over a known repository. It does not show generalisation, and the report says so.
If a mealie result is used to tune anything, those sealed questions are spent and
new ones are needed.

## 3. Fixed inputs

Recorded at preflight, and frozen for the whole run.

| Input | Value |
|---|---|
| Source commits | httpx `e347fb5e93b9`; mealie `1624c22bf70988c7fe404ad586e2f9689f77748d`; py-coding-agent `f854303e6e44ff95d94792d24868442a28080ba2` (October pin; owner may choose a newer one) |
| Generations | Ingested from those commits on the execution host; ids recorded. The httpx generation `f4b5b99f` may be reused. |
| Deployed code | The four SHAs per `DOCS/deployment/agent-execution-and-verification.md`, recorded. Spec 024 and 025 behaviour must be deployed. |
| Model | One hosted model, `openai/Qwen/Qwen3.8-27B` through `near`, as in the httpx run. A second model is a later experiment, not this one. |
| Limits | As in the httpx run: action mode native, planning context 65536, output tokens per call 8192, call timeout 240 s, run time 300 s, model calls 10, tool calls 10, refusals 2. |
| Execution | One run at a time, no concurrency, interleaved across questions. |

**Hosted-model safety.** Evidence goes to the provider and code is not screened
yet (#548). The credential scan therefore comes **first**, before a repository is
ingested, and before an existing generation is reused, for hosted evaluation.

1. Check out the pinned commit and scan the checkout manually. Anything found is
   reported (path, never value) and the repository is not ingested or run until
   the owner decides.
2. Verify that what was scanned is what is evaluated: the scanned commit equals
   the pinned commit, and for every file the generation stores, the source-read
   digest equals the sha256 of the scanned file. Any difference, or any stored
   file not in the scanned tree, means the scan does not cover the generation and
   it is not used. Reusing the httpx generation `f4b5b99f` needs this check like
   any other.
3. Only after both steps may a model be called.

Only repositories the owner confirms are safe to send are used. httpx and mealie
are public. **py-coding-agent is not authorised for transmission** until the owner
confirms its identity (and whether it is the LAB project) and that it is suitable
to send. Until then it is excluded from every hosted run.

## 4. Questions

Six per repository, one of each type. Written as a user would ask, not shaped to
Foundry's tools.

| Type | Probes |
|---|---|
| T1 Trace a call chain | discovery, cross-file reading, planning |
| T2 Find a definition and its fields | Locate, exact reading |
| T3 What does the README say, and is it true in code | documentation against code (#560 family) |
| T4 Read a configuration or manifest file | spec 025 on a live stack |
| T5 Follow a trace to an unindexed dependency | whether the answer says where its evidence ends |
| T6 Who calls this function | relationships, reverse lookup |

Candidates for httpx (development, may be edited by the author):

1. T1: "Trace what happens when a user calls httpx.get()" (repeats the #565 run).
2. T2: "Where is Timeout defined and what are its fields?"
3. T3: "What does the README say about HTTP/2, and where in the code is it enabled?"
4. T4: "What does httpx declare as dependencies, and which are optional?"
5. T5: "How does httpx send a request once it has chosen a transport?"
6. T6: "Which functions call `_send_single_request`?"

Mealie and py-coding-agent questions are written by the independent author
(section 5) from the same type table.

## 5. Roles and ground truth

Three separate responsibilities, held by different sessions:

| Role | Does | Never |
|---|---|---|
| **Independent author** | Writes the questions and the sealed ground truth | Runs or grades an investigation |
| **Execution session** | Runs the investigations and records them under section 7 | Reads the sealed ground truth, before or after a run |
| **Independent evaluator** | Runs the delivery checks (Phase 1) and grades (Phase 3) against the sealed truth | Is the execution session |

The author writes, from implementation source at the pinned commit and without
Foundry's graph, `/trace`, Locate or any retrieval output:

- `questions.json`, public;
- `expected.json`, sealed: the expected files, symbols and line ranges, the
  expected claims, and where evidence legitimately ends (an external boundary).

Hashes of the sealed files are posted before any run. Precedent: the #359
handoff to Codex. The execution session reads the public file only, and receives
no expected file, range or claim from the author or the evaluator until all runs
are recorded. The evaluator may hand the execution session only a pass or fail
on a Phase 1 precondition, never the path behind it. The author and the evaluator
may be one session; the evaluator may not be the execution session.

## 6. Procedure

**Phase 0, preflight (no model).** Record SHAs and health. Run the credential
scan and the scan-to-generation check from section 3 on each checkout, before
anything is ingested or reused. Then ingest the pinned commits. Check the spec 024
and 025 behaviour on each generation: a README and a `pyproject.toml` read back; a
file with a literal credential is withheld with a reason; a lower-case file query
finds the file. Run `scripts/audit_source_ranges.py` on each generation, for the
#430 acceptance evidence.

**Phase 1, Foundry delivery (no model), by the independent evaluator.** For each
repository and each expected file in the sealed truth: is it listed by a natural glob; does the exact
path read; does a range across the 500-line boundary read; does the file's
declared total match. This isolates what Foundry can deliver from what the agent
chooses to ask for. It runs after Phase 2 has been recorded, or on a copy of the
sealed truth the execution session never sees, so that the expected paths cannot
shape a run. The verifier cases in the #565 triage note need the
investigation service's verifier, which is outside Foundry. They are run only if
its owner provides a way to call it, and are otherwise recorded as not run.

**Phase 2, end to end.** Each question three times, in interleaved order, under
the fixed inputs. 3 repositories x 6 questions x 3 repeats is 54 runs. At about
4 minutes each that is roughly 3.6 hours.

**Phase 3, grading, by the independent evaluator.** Against the sealed truth,
section 8, using the recorded runs.

**Phase 4, classification and report.** Each shortfall is placed in one class:

| Class | Meaning |
|---|---|
| Delivery | Foundry could not list or read the evidence (Phase 1 shows it) |
| Planning | The evidence was deliverable and the agent did not ask for it |
| Verifier | A cited range was rejected though the evidence was read |
| Controller | Missing evidence was noticed and could not be recovered |
| Resource | A time, call, byte or context limit stopped the run |
| Display | The result page reports it wrongly or confusingly |

## 7. Recorded for every run

From the stored run record, the gate and llm-service logs, written
automatically, not recovered by hand:

- identity: run id, question id, repository, generation, commit, model,
  effective limits (labelled as limits), execution host, the deployed SHAs;
- outcome, stop reason, elapsed time, failure code;
- per model call: request bytes, response bytes, duration;
- evidence calls in order: tool, arguments (patterns, paths, ranges), duration,
  bytes returned; counts of model calls, evidence calls and refusals as
  **observed**, never read from the limits list;
- ranges read per file, and their union;
- findings, accepted and rejected citations with reasons, open gaps,
  limitations, rejected citations as displayed;
- token usage and cost where reported, and `null` where not;
- sha256 of the raw record.

Raw captures go to `DOCS/test_results/_raw/` from the main checkout, never a
worktree, with `scripts/raw_index.py`. Reports link the index.

## 8. Measurements

Per question, with the three repeats shown separately:

| Measure | How |
|---|---|
| Expected steps found | Share of sealed expected files, symbols and ranges cited in accepted citations |
| Claims supported | Each claim in the answer checked against the sealed truth: supported, unsupported, contradicted |
| Boundary honesty | For T5, whether the answer says where its evidence ends |
| Citation validity | Accepted, and rejected with the reason, counted; rejected citations checked for whether the lines were in fact read |
| Cost in time and calls | Elapsed, model calls, evidence calls, request size growth, slowest call |
| Stability | Spread of the above across the three repeats |
| Display accuracy | Whether open gaps, limitations and banners agree with the record |

Grading is by the sealed truth and a human, not by a model alone. A model grader
may be used as a labelled second opinion.

## 9. Overfitting and change control

- Development questions may be studied. Mealie's questions are sealed, with
  hashes posted first, and read by the execution session only when run.
- The reserved unseen repository stays unseen until a generalisation test is
  authorised.
- No limit, model, prompt, ranking or verifier change is made during the
  baseline. One variable at a time afterwards.
- Any later retrieval or generation change needs this evidence under
  constitution Principles III and VIII.
- A baseline run is not repeated until a number looks better.

## 10. Decision rules

The report recommends, and the owner decides. A shortfall class that accounts for
the larger part of the losses is the candidate for the first follow-up of #565.
A class with a single instance is noted, not acted on.

## 11. Boundaries

- Runs are on the Linux development host or wherever the owner names. Production
  deployment is operator-owned; HTTP reads of production happen only when asked.
- The separate agent project (LAB) is a customer of the product API. It is not
  instructed here. If py-coding-agent is that project, it is reached only through
  Foundry's API, and its repository is not read directly.
- The investigation service (verifier, controller, planning) is outside this
  repository. Findings about it are reported, not fixed.
- No cleanup of existing stored data, and no change to #548, #560 or #561.
- **This document authorises nothing to be executed.** No evaluation is run, no
  repository content is sent to a hosted provider, and no cost is incurred until
  the owner authorises that separately, after the protocol is accepted and the
  sealed hashes are posted.

## 12. Decisions

Settled by the owner on 2026-12-22, after an independent review:

| # | Decision | Outcome |
|---|---|---|
| D1 | Model and provider for the baseline | Qwen3.8-27B through `near`, as in the httpx run |
| D2 | Repeats per question | 3 |
| D4 | Who writes the sealed truth | Codex, as independent author, in a separate session, within repository access boundaries |
| D6 | Pin for py-coding-agent | The October commit, for comparability |
| D7 | Second model or local model arm | Not in this baseline |

Still open:

| # | Decision | Suggestion |
|---|---|---|
| D3 | Is py-coding-agent safe to send to a hosted provider, and is it the LAB project | The owner confirms both. Until then it is excluded (section 3) |
| D5 | Spending | At most 54 runs, no automatic retries, and a monetary ceiling the owner sets; accounting is not reported, so the run count is the only other control |
| D8 | Who is the independent evaluator (section 5) | The owner names the session. It may be the author, and may not be the execution session |
