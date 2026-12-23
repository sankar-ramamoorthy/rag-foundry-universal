# Evaluation Protocol: does Foundry MCP help a coding agent? (DRAFT)

**Status**: Draft, revised 2026-12-22 after the architecture review. Defined now
because the roadmap's AG1 checklist asks for the experiment to be defined before the
integration is built. **Executed later, as MCP-4, and only with the owner's separate
authorization.** Nothing here is run, and no repository content is sent to a hosted
provider, by this document.

**Tracking**: #571 (spec 027), parent #570. **Roadmap**: Phase 6 A, AG1 gate.
**Governing**: ADR-054 (dataset isolation), constitution Principles III and VIII.

The freeze is in two parts (section 7). **7A, experimental design**, is frozen before
implementation begins. **7B, execution readiness**, is completed before the evaluation
runs and does not block `tasks.md` or implementation.

## 1. Question

With the same agent, model, snapshot, permissions, task and budget, does adding the
Foundry MCP tools improve the correctness and evidence quality of the agent's answers,
at an acceptable cost in calls, context and time?

The answer may be no. A null or negative result is valid and changes the plan for MCP-2
and later. For MCP-1 specifically (navigation tools only), the expected outcome is
parity on correctness with some added overhead, and the purpose is to measure that
overhead and the fidelity of the evidence (section 8).

## 2. Groups and matched conditions

| Group | Agent has |
|---|---|
| **A, without Foundry** | Its ordinary repository tools (listing, search, reading, shell as permitted) over a local checkout. |
| **B, with Foundry** | The same, and additionally the Foundry MCP tools of the increment under test. |

**Matched, frozen and recorded per run:** repository and source commit; the same
checkout in both groups; agent product and exact version; model and settings;
permissions; tool allow-list; task text; time, tool-call and token ceilings; operator
environment. The only intended difference is the MCP tools.

**Not assumed:** that B's agent uses the tools. Each run records whether, how often and
with what result each Foundry tool was called. Results are reported for all runs and
for the runs in which the tools were used.

### Snapshot equivalence (precondition for every run)

Both groups read the same checkout. Group B's Foundry reads a generation of the same
commit. Equivalence is established, before any run, by evaluator tooling that calls the
product API directly (not through the adapter):

1. **Commit.** The generation's commit equals the checkout's full commit id.
2. **Enumerate** every file the generation lists (all pages, one generation), and every
   file in the checkout.
3. **Generation entries not in the checkout** fail equivalence.
4. **Available files** (readable text): compare the stored text with the checkout's
   decoded text (UTF-8). The stored-text rules (line endings, byte-order mark, final
   newline) are first characterised on a fixture and recorded. Then:
   - a file that fits one read: compare Foundry's whole-file digest with the SHA-256 of
     the decoded checkout text;
   - a larger file: read contiguous pages from line 1 to the end; each page must start
     where the previous `next_start_line` said, every page digest must equal the digest
     of the same line range of the checkout, the concatenation's SHA-256 must equal the
     whole file's, and `total_lines` must match. Pages from different generations cannot
     occur because the read is pinned.
5. **Unavailable files** (credential, secret file name, link, not text, too large, not
   readable): record path and reason. Content is not compared. The checkout still shows
   the file to both groups; Foundry does not, so a task whose sealed expected evidence
   lies in such a file is marked a **coverage-gap task** and is reported separately,
   never counted as a Foundry advantage or failure.
6. **Checkout files outside indexed coverage** (not listed at all: dot-directories,
   unsupported types, binary): count them by category and list them in the report. They
   are visible to both groups, and are subject to the same coverage-gap rule.
7. Any mismatch at step 1, 3 or 4 means the snapshot is not equivalent and no run starts.
   The report records the verified generation id, which is the id the operator approves.

## 3. Evidence class (ADR-054)

`encode/httpx` is **development evidence**: its structure and an Investigate run on it
are already known, so questions may be studied and results used to shape MCP-2
priorities. It cannot support a claim of generalisation. `mealie-recipes/mealie` and
`sankar-ramamoorthy/py-coding-agent` have been studied and are not unseen. A
generalisation claim needs a repository that is unseen, reserved for it, and not named,
read or ingested before then.

**Pinned development snapshot:** `encode/httpx` at commit
`e347fb5e93b91f7cf63a575f595f33db8d90fe20` (2026-11-26, "Fix Python version in
publish.yml (#3872)"), the commit already used for the Investigate run and baseline.

## 4. Task set (httpx, one per type)

Written as a developer would ask. The wording below is the proposed concrete set. The
independent author may correct wording but not intent before the freeze; sealed expected
answers are written separately (7B).

| # | Type | Task | Navigation-lean (MCP-1) or relationship-lean (MCP-2) |
|---|---|---|---|
| 1 | Trace an execution path | "Trace what happens when a user calls `httpx.get()`, until a request is handed to a transport." | relationship |
| 2 | Locate an implementation | "Where is the `Timeout` configuration class defined, and what fields does it have?" | navigation |
| 3 | Affected callers | "Which functions call `_send_single_request`, and what would a signature change affect?" | relationship |
| 4 | Investigate a defect | "A user reports `TooManyRedirects` even though `max_redirects` is higher than the number of redirects. Where would you look, and what are the candidate causes?" | mixed |
| 5 | Plan a refactoring | "Plan moving cookie persistence out of `Client` into its own module. Which files and tests are affected?" | mixed |
| 6 | Explain a subsystem | "Explain how httpx authentication works: the auth classes and how they are applied to a request." | navigation |
| 7 | Relevant tests | "Which tests exercise redirect handling?" | navigation |
| 8 | Architectural dependency | "Which third-party packages does httpx need at runtime, which are optional, and where is each optional one imported?" | navigation |

MCP-1's tools are navigation only, so tasks 2, 6, 7 and 8 are its primary comparison and
tasks 1, 3, 4 and 5 are run but reported as secondary. A later increment re-freezes the
task set and results are never pooled across increments. Tasks 4 and 5 lack a single
ground truth, so their sealed truth is a set of expected files and claims, not one answer.

## 5. Measurements

| Measure | Definition |
|---|---|
| Correctness | Per answer, the share of the sealed expected items (files, symbols, ranges, claims) that the answer states, 0 to 1 |
| Evidence quality | Share of the answer's claims whose citation, re-read at the pinned commit, supports the claim |
| Unsupported claims | Count of claims with no support or contradicted by the sealed truth |
| Investigation completeness | Share of the sealed expected files the run opened |
| Tool calls | By tool and group, observed, never read from limits |
| Context consumption | Input and output tokens where the product reports them; otherwise bytes sent |
| Elapsed time | Wall clock per run |
| Cost | Where reported; otherwise recorded as unknown |
| Stability | Range over the three repeats |
| Tool use (B) | Share of runs that used each Foundry tool |
| Citation fidelity (B) | Share of Foundry-sourced citations whose text digest matches the pinned generation |

## 6. Grading methodology

An independent evaluator, who is not the execution session, grades each answer against
the sealed truth with a written rubric: each expected item is *stated and supported*,
*stated without support*, *missing*, or *contradicted*; each other claim is *supported*,
*unsupported* or *contradicted* after re-reading the cited lines. Answers are extracted
and presented without tool traces or group labels where possible. A model grader may be
used as a labelled second opinion and never replaces the evaluator. The rubric is
reviewed by the owner and frozen at 7A.

## 7. The freeze

### 7A. Experimental design (frozen before implementation begins)

| Item | Status |
|---|---|
| Matched conditions and the snapshot equivalence procedure (section 2) | Proposed here |
| Pinned development snapshot (section 3) | Pinned here |
| Concrete task set, with types (section 4) | Proposed here |
| Metrics (section 5) | Proposed here |
| Grading methodology and rubric shape (section 6) | Proposed here |
| Repetitions: three per task per group | Proposed |
| Order: interleaved by task, groups alternated, no run repeated to improve it | Proposed |
| Decision rules (section 8) | Proposed here |

7A is frozen when the owner confirms it. After that the document is not edited; a change
is a new dated version. Implementation tasks that depend on the protocol start after
this confirmation. `tasks.md` itself does not wait for it.

### 7B. Execution readiness (completed before the evaluation runs; does not block building)

| Item | Owner |
|---|---|
| Sealed ground truth and posted hashes | Independent author |
| Final agent products, exact versions, models and settings | Owner |
| Permissions, tool allow-lists, budgets and ceilings | Owner |
| Credential review of the exact `encode/httpx` checkout | Reviewer named by the owner |
| Disclosure approval and destination for the real-agent stage | Owner |
| Spending authorization, with a ceiling | Owner |
| Approval record for the verified generation | Owner |
| Snapshot equivalence report (section 2) | Evaluator tooling |

## 8. Decision rules

Fixed before running. The sample is small (8 tasks, 3 repeats, per agent), so results are
**descriptive**: paired differences and their ranges are reported, no significance is
claimed, and no run is repeated until it looks better.

**For MCP-1 (navigation tools).** Pass if, on the primary tasks (2, 6, 7, 8):
- mean correctness with Foundry is at least the mean without it minus 0.05;
- unsupported claims per answer are no higher than without it;
- median cost in tokens (or bytes) is at most 1.25 times the median without it; and
- every Foundry-sourced citation checked verifies against the pinned generation.

Anything else is reported as the finding it is. A correctness gain on the secondary
tasks is noted and not required.

**For later increments (to be re-frozen with their task sets).** Foundry is "helping" if
mean correctness is at least 0.10 higher with unsupported claims not higher; "no
effect" within 0.05; "harming" if correctness is 0.05 or more lower, or unsupported
claims are 25% higher. The owner decides what follows.

## 9. Authorization and boundaries

- **No run is authorized by this document.** Real coding agents send repository text and
  prompts to a hosted model. Each run stage needs the owner's explicit authorization of
  repository, generation, agent, model destination and spending ceiling, after the
  credential review of the exact checkout (code is not yet screened, #548).
- A cheaper **exploratory comparison** after MCP-1, separately authorized, may inform
  MCP-2 priorities. It is labelled exploratory and is not the value gate.
- The Investigate baseline (#565,
  `DOCS/evaluations/2026-12-22-investigate-multi-repo-baseline-protocol.md`) is separate
  and is not disturbed. This protocol measures a coding agent with and without Foundry
  tools, not Foundry's own agent.
- Raw captures go to `DOCS/test_results/_raw/` from the main checkout, never a worktree,
  indexed by `scripts/raw_index.py`.
