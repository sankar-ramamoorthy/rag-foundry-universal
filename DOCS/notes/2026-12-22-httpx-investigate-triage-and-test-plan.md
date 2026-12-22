---
title: "httpx Investigate run: triage, priorities and verifier test matrix"
date: 2026-12-22
created: 2026-12-22
type: note
status: proposed
summary: "Owner-pasted ChatGPT triage of the corrected httpx run analysis: five finding classes, proposed issue scopes and priorities, a deterministic test matrix for read-coverage verification, and a latency investigation to keep separate. Recommendations are provisional; no issues filed."
tags: [investigate, httpx, triage, citations, verifier, observability, evaluation-baseline]
source: "Owner-pasted ChatGPT assessment written after the corrected run analysis. It did not inspect the verifier, issues #558, #559 or #561, or the raw run, so scope and merge suggestions are provisional."
related:
  - "[Run analysis (logs and run record)](/DOCS/notes/2026-12-22-httpx-investigate-run-analysis.md)"
  - "[#558 timeout shown as unavailable](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/558)"
  - "[#559 case-sensitive file search](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/559)"
  - "[#561 unranged source read](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/561)"
---

# httpx Investigate run: triage, priorities and verifier test matrix

**Provisional. No issues have been filed.** This records an outside assessment of
the facts in the [run analysis](/DOCS/notes/2026-12-22-httpx-investigate-run-analysis.md).
The verifier hypothesis there is not confirmed. Where this note says "should", it
is the assessor's proposal, not a decision.

## 1. Classification of the findings

| Finding | Classification | Severity | Confidence |
| --- | --- | --- | --- |
| Citation spanning contiguous reads rejected | Evidence verification correctness | High | Strong hypothesis |
| Transport implementation missed | Agent discovery and navigation | High | Observed failure; root cause partly established |
| 252.8 s spent on model calls | Inference performance and context efficiency | High | Latency attribution confirmed |
| Stale limitations and misleading unsupported-statement banner | Result integrity and completeness reporting | Medium to high | Confirmed |
| Limits presented as actual usage | Observability and UX | Medium | Confirmed |

None of these shows a deficiency in Foundry's source retrieval for this run. The
missing transport file was indexed, discoverable and readable, and all evidence
calls together took under one second. One investigation is not enough to
generalize.

## 2. Proposed issues

### P1: citation verification across contiguous source reads

File first as a diagnostic issue on the PeriAgent side. Proposed invariant:

> A citation is valid with respect to read coverage when its entire line range is
> covered by the union of verified source reads for the same repository,
> generation and file.

Deterministic regression tests, no LLM call:

| Source ranges read | Citation | Expected |
| --- | --- | --- |
| 1-500, 501-1000 | 494-571 | Accept |
| 1-500 | 494-571 | Reject |
| 1-500, 502-1000 | 494-571 | Reject |
| 1-500, 490-1000 | 494-571 | Accept |
| Contiguous ranges from different files | Combined range | Reject |
| Contiguous ranges from different generations | Combined range | Reject |
| 1-500, 501-1000, 1001-1100 | 490-1050 | Accept |

The behavior is consistent with the verifier checking single read intervals rather
than their union, but its code has not been examined, so no fix is prescribed.
Read-coverage verification and semantic claim verification stay separate: an
accepted citation shows the material was read, not that it supports every
assertion.

### P2: investigation result integrity

File separately rather than adding to #561: it concerns the final report, not the
read page size.

| Information | Authority |
| --- | --- |
| Model-declared gaps | Model |
| Source ranges actually read | Runtime evidence ledger |
| Rejected citations | Deterministic verifier |
| Remaining unread ranges | Derived from accumulated source reads |
| Semantic completeness | Separate assessment |

The report should reconcile these before showing a result. In this run: eight
findings, all keeping accepted citations, one rejected citation, no model-declared
gaps, and two already-read continuation ranges described as outstanding. "No gaps
reported by the model" must not read as "no gaps detected by the system".

### P3: execution observability

File, or extend #558 if its scope allows. Show configured limits beside observed
usage:

| Metric | Configured limit | Observed usage |
| --- | ---: | ---: |
| Model calls | 10 | 5 |
| Evidence calls | 10 | 8 (orient-call convention to be set) |
| Refusals | 2 | Unverified |
| Run duration | 300 s | 255.3 s |
| Model call timeout | 240 s | 153.3 s maximum observed |
| Token consumption | none | Unavailable |
| Cost | none | Unavailable |

The run record should be the authoritative source, so basic metrics do not need
container-log analysis.

### P4: file discovery contract and agent navigation

Look under #559 if its scope covers file discovery. Do not change glob semantics
because the model chose a nonrecursive pattern. Conventionally `httpx/*.py` means
files directly in `httpx/`, and `httpx/**/*.py` means recursive, if the tool
implements globstar. First check that the tool implements and documents the
intended contract.

The larger question is recovery: after reading `_send_single_request()` and seeing
`transport.handle_request()`, can the agent find the implementation without the
first file listing? That matters more than the glob wording.

## 3. A fifth item: context amplification and latency

Keep as a separate performance investigation, not an implementation issue yet.

| Model call | Request size | Duration |
| --- | ---: | ---: |
| 1 | 7.8 KB | 28.6 s |
| 2 | 9.1 KB | 13.7 s |
| 3 | 25.4 KB | 16.6 s |
| 4 | 50.0 KB | 40.6 s |
| 5 | 72.4 KB | 153.3 s |

The last call took about 60.6% of total model-call time. The runtime re-sends the
accumulated evidence on each call. Context growth causing the slowdown is not yet
shown. Other candidates: input token growth and prefill, hidden reasoning tokens,
output length, provider queuing, prefix-caching availability, and repeated
processing of accumulated evidence. No compression, summarization or eviction
should be added until this is understood.

## 4. Layer assessment from this run

| Layer | Assessment |
| --- | --- |
| Repository ingestion | Required transport evidence was available |
| Source discovery | Functional, insufficiently exercised |
| Source reading | Functional and fast |
| Agent planning | Incomplete navigation |
| Evidence verification | Suspected interval-coverage defect |
| Model gateway | Functional but slow |
| Context management | Needs a performance investigation |
| Product reporting | Correctness deficiencies confirmed |

Not every unsuccessful investigation is a retrieval-quality problem: here the
infrastructure made the evidence available and the agent did not fully use it.

## 5. Proposed order of work

1. Commit the corrected diagnostic notes through the normal process.
2. Establish the verifier's behavior with deterministic tests.
3. Correct result integrity and completeness reporting.
4. Add authoritative usage reporting.
5. Verify the file-discovery contract and investigate agent navigation.
6. Repeat the httpx investigation under controlled conditions.
7. Investigate latency and context amplification on their own.

Keep the model, generation, question and limits unchanged for the first
regression comparison, and change one variable at a time.

## 6. Assessment and open blockers

Partial pass, with a more favorable view of Foundry than the first reading.
Outstanding: the unexamined PeriAgent verifier, unavailable token accounting,
unverified refusal usage, and no controlled performance comparison. Recommendations
about combining issue scopes are provisional because #558, #559 and #561 were not
inspected by the assessor.
