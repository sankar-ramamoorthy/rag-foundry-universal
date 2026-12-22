---
title: "Investigate run on encode/httpx (Qwen3.8-27B): log analysis"
date: 2026-12-22
created: 2026-12-22
type: note
status: proposed
summary: "Gate, llm-service, ingestion logs and the stored run record for one partial Investigate run. Latency was all model inference; the file search pattern hid the transport module; one citation spanning two read pages was dropped. The page shows limits as if they were usage. No issues filed yet."
tags: [investigate, httpx, citations, latency, source-read, evaluation-baseline]
source: "Foundry container logs (investigation-gate, llm-service, ingestion-service, rag-orchestrator) for 2026-12-22 04:43-04:48 UTC, the owner's pasted run output, and an owner-pasted ChatGPT assessment."
related:
  - "[#557 planning context default](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/557)"
  - "[#558 timeout shown as unavailable](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/558)"
  - "[#561 unranged source read](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/561)"
  - "[Triage, priorities and verifier test matrix](/DOCS/notes/2026-12-22-httpx-investigate-triage-and-test-plan.md)"
---

# Investigate run on encode/httpx: log analysis

**Status: working note. The owner asked that no issues be created yet.**
Candidate issues are listed at the end for the owner to decide on.

## The run

- Repo `encode/httpx`, id `193d9d2e-fea4-5e09-a427-13800bd6d373`, generation
  `f4b5b99f`, commit `e347fb5e93b9`.
- Question: "Trace what happens when a user calls httpx.get()".
- Model: NEAR `openai/Qwen/Qwen3.8-27B`, planning context 65536, call timeout 240 s,
  run time limit 300 s.
- Result: partial. Eight findings, each with at least one accepted citation (23
  accepted); one citation (lines 494-571) was dropped. Elapsed 255.3 s (85% of the
  run limit). Verified against the stored run record (see "Verified").
- Gate run id `0a187775-43bb-4839-a645-b8c237c9e63b`, started 04:43:35 UTC.
  An earlier run on the same repo started 04:40:28 and stopped after six model
  calls (last at 04:42:02). It is not the one analysed here.
- The repo id is the same as before the owner deleted and re-ingested it, so the
  policy entry added earlier still applies. Re-ingest does not need a policy edit.

## What the logs show

### 1. Latency is model inference, almost entirely

Gateway completions for the run (gate `request_time` against llm-service
`request_bytes`):

| # | Time (s) | Request bytes | Response bytes |
| --- | --- | --- | --- |
| 1 | 28.6 | 7,751 | 1,076 |
| 2 | 13.7 | 9,077 | 1,201 |
| 3 | 16.6 | 25,430 | 2,826 |
| 4 | 40.6 | 50,020 | 3,202 |
| 5 | 153.3 | 72,389 | 6,123 |

- Model time totals 252.8 s of the 254 s elapsed.
- All Foundry evidence calls together took under 1 s (largest: locate 0.5 s).
  Foundry reads, serialization and verification are not the bottleneck.
- Call time grows faster than request size: 72 KB took 153 s, four times the
  time of 50 KB for 1.4 times the bytes. The runtime re-sends the whole evidence
  ledger on each call (known behaviour), so the final answer call carries
  everything read. The final call used 64% of the 240 s call timeout and about
  60% of the remaining run budget. A slightly larger trace would hit the call
  timeout (as in the earlier README run) or the 300 s limit.
- Per-call timing exists today in the gate log. The run page does not show it.

### 2. The transport module was hidden by the file search

- The model's file search used the pattern `httpx/*.py`. It matched 17 files, all
  directly in `httpx/`. `httpx/_transports/default.py` was not among them.
- The files exist in this generation and read fine: `pattern=**/_transports/*.py`
  returns six files, including `default.py`.
- So the missing step (`HTTPTransport.handle_request()` and the httpcore
  boundary) is at least partly a discovery failure, not a lack of evidence and not
  a limit. I did not see the model's reasoning, so I can't say it would have
  followed the path if it had listed it.
- I don't know whether the glob `*` is meant to match across `/`. If a user would
  expect `httpx/*.py` to include subfolders, that is a documentation gap in the
  tool description. Needs checking against the spec, not assumed.

### 3. The dropped citation probably spans two read pages

- The run read `httpx/_client.py` in three pages: lines 1-500, 501-1000 and
  1001-1100 (ingestion log, matching the gate's 17,402 / 18,413 / 4,041 byte
  reads).
- The dropped citation, 494-571, crosses the boundary at 500. The reason given
  is "end after the last line read (500)", which is only true if it was checked
  against the first page alone. Lines 501-1000 were read in the same run.
- Foundry serves 494-571 in a single read without trouble (checked), so the
  limit is not in Foundry's source read.
- None of the 23 accepted citations crosses a page boundary (checked in the run
  record). That fits the hypothesis (a citation across two reads is judged against
  each read separately) but does not prove it. The verifier is not in Foundry, so
  I haven't read it. Test: cite a range across two contiguous reads and see
  whether it is accepted.
- The same redirect finding is still on the page with three accepted citations
  (950-988, 475-492, 501-581). Only its fourth citation was dropped. The page's
  "Rejected citations ... so the statements are not supported" banner therefore
  overstates: the statement still has support, but it is listed as unsupported.
- Related: the boundary comes from the 500-line read cap
  ([#561](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/561)).
  Smaller default reads would create more boundaries, so merging matters more if
  #561 is done.

### 4. "Model calls 10 / Tool calls 10 / Refusals 2" are limits, not usage

An earlier draft of this note (and the ChatGPT assessment) read these as counts
and found a mismatch. The run record's `execution.effective.limits` shows
`model_calls: 10`, `tool_calls: 10`, `max_refusals: 2`. They are the allowances.
Actual use, from the logs: 5 model calls (of 10) and 8 evidence calls (of 10;
7 if the orient call is not counted). Nothing in Foundry's logs shows a refusal
(every call returned 200). The page labels limits and usage the same way, which
invites exactly this misreading. `token_usage` and `cost` are null in the record,
so token use is not available.

### 5. "Open gaps: None reported" and stale "file continues" limitations

- The record confirms `open_gaps` is empty while `rejected_citations` has one
  entry. Separate fields, one displayed as "none".
- The limitations "file continues at line 501" and "file continues at line 1001"
  are stale: both pages were read later in the run. Only "continues at 1101" is
  true. A reader is told about unread lines that were read.
- The two limitation lines about rejected citations ("rejected because they did
  not point to lines the run actually read" and "rejected during verification and
  are not shown") appear to describe the same single entry; the record has one.

## Verified

Checked against the stored run record (served by the orchestrator at the product
route, not the gate, which needs a token I did not look for), the three service
logs and the source API:

- Confirmed: model time 252.8 s of 254 s; the `httpx/*.py` search returned 17
  files without `_transports/`; `_transports/default.py` exists and reads; reads
  were 1-500, 501-1000, 1001-1100; one rejected citation.
- Corrected: finding count (8, not 7); the redirect finding was not lost; call and
  refusal numbers are limits.
- Not verified: the verifier's rule (outside Foundry); why the model chose
  `httpx/*.py`; the refusal count (no evidence of any).

## Comparison with the ChatGPT assessment

Agreed: partial pass; the answer is good for the client layer; the transport
implementation is missing; citation enforcement works; completeness reporting is
confusing; the run should be kept as a baseline.

Settled by the logs:

- "We cannot attribute latency": it is the model calls, 99.6% of elapsed time.
- "Missing transport: capability gap or planning failure?": neither exactly. The
  model's own search pattern excluded the folder; the evidence was available.
- "Evidence-gap recovery needs investigation": for this run the rejected range
  had already been read, so a recovery read would not have helped. The fix is in
  the verifier, if the hypothesis in section 3 holds.
- Its "10 model calls, 10 tool calls" reading: those are limits (section 4).

Not settled (needs runtime-side data): token accounting, whether the controller
can re-read after a rejection, and the verifier's exact rule.

Do not take from ChatGPT's text: it saw only the pasted result and says so; its
"44.7 seconds remaining" and "85.1%" are arithmetic from the page values
(255.3 of 300), which match.

## Candidate issues (not filed)

1. Verifier: a citation spanning contiguous reads appears to be rejected against
   one read only. Verify first, then fix. (Likely a bug.)
2. Run page: show model-declared gaps separately from mechanically detected ones
   (dropped citations, unread continuations); do not print "None reported" when
   the second kind is non-empty; drop "file continues at N" for pages that were
   read; reword "so the statements are not supported" when the statement keeps
   other accepted citations. Could be added to #561 instead.
3. Run page: label limits as limits ("up to 10 model calls") and show actual
   usage (calls made, time per call, request size). Related to #558.
4. File search: document whether `*` crosses `/`, and say in the tool description
   that `**/` is needed for subfolders. Related to #559.

## Baseline to keep

Run `0a187775-43bb-4839-a645-b8c237c9e63b`, generation `f4b5b99f`, Qwen3.8-27B,
planning context 65536. Re-run the same question after any change to the
verifier, the read cap or the file-search tool description, and compare the
rejected-citation count, model time and the files read.

## Summary

**Overall result: partial pass.** Foundry provided the available source evidence,
but the agent did not complete the execution trace.

### Key findings

| Area | Finding |
| --- | --- |
| Foundry performance | All evidence calls combined took less than 1 second. |
| Model performance | Model calls took 252.8 seconds, about 99.6% of logged execution time. |
| Agent navigation | A nonrecursive file search excluded the transport implementation, although it was indexed and accessible. |
| Citation verification | Suspected bug when citations span multiple contiguous source reads. |
| Result integrity | Misleading unsupported-statement warning and stale limitations. |
| Observability | Execution limits are presented as usage. Token consumption and cost are unavailable. |

Actual usage was 5 model calls and 8 evidence calls, not the 10 each read from the
page earlier. Refusal usage is unverified.

### Recommended work

| Priority | Issue | Action |
| --- | --- | --- |
| P1 | Citation verification | Verify and fix contiguous read coverage in PeriAgent. |
| P2 | Result integrity | Reconcile reported gaps, rejected citations and stale limitations. |
| P3 | Observability | Separate configured limits from actual execution metrics. |
| P4 | Agent navigation | Verify glob semantics and improve source discovery guidance. |
| Separate investigation | Inference latency | Investigate context amplification, token consumption and caching before making architectural changes. |

### Next steps

- Commit the corrected diagnostic note.
- File the four issues under appropriate milestones, checking existing issue scopes first.
- Use deterministic tests wherever possible.
- Preserve this run as the regression baseline.
- Repeat the investigation after each significant change.

**Architectural conclusion:** this run does not show a fundamental problem with
Foundry's ingestion or source retrieval. The deficiencies are in agent navigation,
suspected evidence-verification behavior, inference performance and product
reporting.

**Do not change the model, raise execution limits or redesign context management
yet.** Establish the root causes first.

No issues have been filed. The verifier defect remains a hypothesis requiring
confirmation.

Triage detail, proposed issue scopes and the verifier test matrix:
[httpx Investigate run: triage, priorities and verifier test matrix](/DOCS/notes/2026-12-22-httpx-investigate-triage-and-test-plan.md).
