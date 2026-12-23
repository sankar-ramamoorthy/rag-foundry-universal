# Evaluation Protocol: does Foundry MCP help a coding agent? (DRAFT)

**Status**: Draft. Defined now because the roadmap's AG1 checklist asks for the
experiment to be defined before the integration is built. **Executed later, as
MCP-4, and only with the owner's separate authorization.** Nothing here is run,
and no repository content is sent to a hosted provider, by this document.

**Tracking**: #571 (spec 027), parent #570. **Roadmap**: Phase 6 A, AG1 gate.
**Governing**: ADR-054 (dataset isolation), constitution Principles III and VIII.

## 1. Question

With the same agent, model, snapshot, permissions, task and budget, does adding
the Foundry MCP tools improve the correctness and evidence quality of the
agent's answers, at an acceptable cost in calls, context and time?

The answer may be no. A null or negative result is a valid, recordable outcome and
changes the plan for MCP-2 and later.

## 2. Groups

| Group | Agent has |
|---|---|
| **A, without Foundry** | Its ordinary repository tools (file listing, search, reading, shell as permitted) over a local checkout. |
| **B, with Foundry** | The same, and additionally the Foundry MCP tools of the increment under test. |

**Matched conditions, all frozen and recorded per run:** repository and source
commit; the same checkout in both groups (B's approved generation is verified to
hold the same files, by comparing the checkout's file digests with the digests
the generation returns); agent product and exact version; model and its settings;
permissions; tool allow-list; task text; time, tool-call and token ceilings;
operator environment. The only intended difference is the MCP tools.

**Not assumed:** that B's agent uses the tools. Each run records whether, how often
and with what result each Foundry tool was called, and results are reported both
for all runs and for the runs in which the tools were used.

## 3. Evidence class (ADR-054)

`encode/httpx` is **development evidence**: its structure and an Investigate run on
it are already known, so questions may be studied and results used to shape MCP-2
priorities. It cannot support a claim of generalisation. `mealie-recipes/mealie`
and `sankar-ramamoorthy/py-coding-agent` have been studied and are not unseen. A
generalisation claim needs a repository that is unseen, reserved for it, and not
named, read or ingested before then.

## 4. Task types

At least one task per type, each answerable from the repository at the pinned
commit, written as a developer would ask:

1. Trace an execution path.
2. Locate an implementation.
3. Identify affected callers of a function.
4. Investigate a defect from a symptom.
5. Plan a refactoring.
6. Explain a subsystem.
7. Identify the relevant tests.
8. Assess an architectural dependency.

MCP-1's tools are navigation only (open, orient, find files, declarations, read
source). Types 3, 4 and 8 lean on relationships that arrive in MCP-2, so an MCP-1
comparison is a baseline for navigation and a measurement of overhead and
fidelity, not of structural intelligence. The task set is therefore frozen per
increment, and results of one increment are never pooled with another.

## 5. Measurements

| Measure | How |
|---|---|
| Task correctness | Graded against sealed expected files, symbols, ranges and claims |
| Evidence quality | Whether each claim carries a citation that, re-read at the pinned commit, supports it |
| Unsupported claims | Count of claims with no or contradicted evidence |
| Investigation completeness | Share of sealed expected items found |
| Tool calls | By tool, by group, observed (never read from limits) |
| Context consumption | Input and output tokens where the product reports them, otherwise bytes |
| Elapsed time | Wall clock per run |
| Cost | Where the product reports it, otherwise recorded as unknown |
| Stability | Spread over repeats |
| Tool use | For B: share of runs that used each Foundry tool |

Grading is blind to group where possible: answers are extracted and presented
without tool traces.

## 6. Roles

An **independent author** writes the tasks and the sealed ground truth from source
at the pinned commit, without Foundry output. An **execution session** runs the
agents and never sees the sealed truth. An **independent evaluator**, who is not the
execution session, grades. Sealed files are hashed and the hashes posted before any
run.

## 7. Freeze checklist (all required before MCP-1 implementation tasks begin)

| Item | Frozen? | Owner |
|---|---|---|
| Question types and the task set, per increment | No | Independent author |
| Sealed ground truth and posted hashes | No | Independent author |
| Grading rubric | No | Independent evaluator, reviewed by the owner |
| Repetitions per task per group | No | Owner (proposal: 3) |
| Success and decision thresholds | No | Owner |
| Agent products, exact versions, models, settings | No | Owner |
| Permissions, tool allow-lists, budgets and ceilings | No | Owner |
| Order, interleaving and stopping rules | No | Protocol author |
| Disclosure approval and destination for the real-agent stage | No | Owner |

Until every row is frozen, this document is a draft. After the freeze it is not
edited; a change is a new, dated version.

## 8. Decision rules (to be set at the freeze)

The report recommends and the owner decides. The thresholds, set before running,
say what size of difference in correctness, unsupported claims and cost justifies
continuing to MCP-2 priorities, changing them, or stopping. A result is not rerun
until it looks better.

## 9. Authorization and boundaries

- **No run is authorized by this document.** Real coding agents send repository
  text and prompts to a hosted model. Each run stage needs the owner's explicit
  authorization of repository, generation, agent, model destination and spending
  ceiling, after a credential review of the exact checkout (code is not yet
  screened, #548).
- A cheaper **exploratory comparison** after MCP-1, separately authorized, may be
  used to inform MCP-2 priorities. It is labelled exploratory and is not the
  value gate.
- The Investigate baseline (#565, `DOCS/evaluations/2026-12-22-investigate-multi-repo-baseline-protocol.md`)
  is separate and is not disturbed. This protocol measures a coding agent with and
  without Foundry tools, not Foundry's own agent.
- Raw captures go to `DOCS/test_results/_raw/` from the main checkout, never a
  worktree, indexed by `scripts/raw_index.py`.
