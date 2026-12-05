---
title: "Agent-consumer evaluation: locating main() in openworker via the product API"
date: 2026-12-05
type: investigation
status: complete
summary: "One question, one evaluator, one run. Source retrieval worked; ask and symbol lookup did not. Evidence only."
tags: [evaluation, product-api, agents, phase-6, rust, openworker]
related:
  - "[Agent execution boundaries and verification](/DOCS/deployment/agent-execution-and-verification.md)"
  - "[Documentation standard](/DOCS/standards/okf-documentation.md)"
---

# Agent-consumer evaluation: locating `main()` in openworker via the product API

Evidence only. This note decides nothing; the recommendations at the end are
proposals that need an issue before any work.

Context: ADR-059 (the product API as the supported interface for external
agents) is on the unmerged PR #482 branch at the time of writing, so it is
named here rather than linked.

## Purpose and protocol

Repeat the earlier external-agent exercise now that Phase 6 is mostly deployed
on the dev Linux host (reached over Tailscale; no addresses recorded here). An
evaluator that treats Foundry as a black box was asked to answer one question
using only repository evidence obtained through Foundry's deployed HTTP APIs:

> Locate the main() function in harness/server-reference/src/main.rs and
> explain its responsibilities. Cite the relevant source lines.

Rules given to the evaluator: no local checkout, no clone of the target, no
GitHub, no LAB agent, no modification of Foundry. It chose its own tools and
strategy. API discovery was done from `/openapi.json`, not from Foundry's
source or docs. The evaluator was Claude Code (Sonnet 5.5), which also had
this repository's docs available; it was told to treat Foundry as a black box
and the call log shows it used only HTTP discovery, but this is not a
clean-room agent with no prior knowledge of Foundry.

All calls were GETs except one `POST .../ask`. No ingest, delete or
deployment call was made.

## Four SHAs and generation

| Item | Value |
|---|---|
| Deployed runtime (`/version`, both services) | `5892da25bf55e4fd5eec4218349a55278db7aee6`, release `prod-2026-12-04-2031pm-front`, built 2026-12-05T03:34:36Z |
| Ingested source commit | `74e59b3c620e4fb75ed4e78b90211abd641473e3` |
| Repo | `andrewyng/openworker`, `repo_id` `540f2ca8-8695-5f24-97a4-60095e65d45f` |
| Generation | `18390736-551d-4750-9bf7-1c0a6ab70794`, `is_incremental: false`, ingested 2026-11-30 |
| Local working tree / `main` HEAD | not recorded (not relevant to HTTP-only evaluation) |

The generation was ingested four days before the deployed release was built.
That is the leading hypothesis for the declaration-inventory gap below, but it
was not verified.

## Outcome

The question was answered with line citations, but only by reading the whole
file through `source`. The `ask` endpoint failed on the same question, and no
endpoint returned `main`'s line span.

`main()` is `#[tokio::main] async fn main() -> Result<()>` at lines 118-169 of
`harness/server-reference/src/main.rs` (800-line file, read in two ranges,
1-400 and 401-800, line numbering checked across the join). It is a thin
bootstrap for a multi-role binary:

1. Parses the CLI (`Args`, `Command`, lines 7-117) and reads the config bundle
   with a 64,000-byte limit (120-124).
2. Short-circuits `Command::EvalWorker` straight to `run()` with default
   telemetry; this role starts no recorder, opens no artifact store and loads
   no model credentials (125-129).
3. Classifies the role: `Api` is `"api"`, `Worker`/`ServiceWorker` are
   `"worker"`, everything else is `"admin"` (130-134).
4. Decides whether to record: off for `Migrate`/`RecordingMigrate` and when
   `config.recovery_read_only` is set (135-137).
5. Starts recording and telemetry on `spawn_blocking` via `recording::start`
   and stores the returned statistics in `config.recording_stats` (138-142).
6. Calls `run(args, config, started.telemetry)` (143). `run` begins at line
   170; the evaluator read it to about line 260 only.
7. Shuts telemetry down with a 5-second flush and warns on stderr if anything
   was dropped or failed to export (144-157).
8. Drains the recorder afterwards, per the comment at line 158 (drain the
   upstream dispatcher before closing the independent recording queue), with a
   5-second flush and a stderr report of dropped, failed, conflicted,
   rejected or abandoned writes (158-167).
9. Returns `run`'s result, so a failure is not lost by shutdown (168).

## Tool-call sequence

| # | Call | Purpose | Verdict |
|---|---|---|---|
| 1 | `GET /version`, `/health` on orchestrator (:8004) and ingestion (:8001) | Confirm stack up; record runtime SHA | Useful |
| 2 | `GET :8004/openapi.json` | Discover API surface | Useful |
| 3 | `GET :8001/openapi.json` | See ingestion API | Unnecessary |
| 4 | `GET /v1/product/capabilities` | Learn product capabilities | Low value; returns `{ask, investigate}` booleans only |
| 5 | `GET /v1/product/repos` | Find `repo_id` | Useful |
| 6 | `GET .../readiness` | Get `generation_id` and `commit_sha` | Useful; required by every later call |
| 7 | `GET /openapi.json` again | Read `files`/`locate`/`declarations`/`source` parameters | Useful, repeat fetch |
| 8 | `GET .../files?pattern=server-reference/src/main.rs` | Find the file | Empty: glob is root-anchored |
| 9 | `GET .../locate?query=main` | Find `main` | Empty: `locate` matches paths only (query became `**/main`) |
| 10 | `GET .../files?pattern=**/server-reference/src/main.rs` | Find the file | Success: 800 lines, `source_status: available` |
| 11 | `GET .../files?pattern=harness/server-reference/src/*` | See sibling files | Unnecessary |
| 12 | `GET .../declarations?limit=100` | Get `main`'s line range | HTTP 400: page size must be 1-64 |
| 13 | `GET .../declarations?limit=64` (twice, second to view raw body) | Same | `coverage: unavailable`, `reason_code: inventory_not_available` |
| 14 | `GET .../source` without a range | Read the file | HTTP 413: at most 500 lines per read |
| 15 | `GET .../source` lines 1-400, then 401-800 | Read the evidence | Success |
| 16 | `GET .../locate?query=fn main in harness server-reference&include_definitions=true` | Try a definition search | Empty; limitations repeated "paths only" |
| 17 | `GET /openapi.json` again | Read the `ask` request schema | Useful, repeat fetch |
| 18 | `POST .../ask` (`top_k=8`, default model) | Test the natural-language path | 200 in 138 s, `ollama/Qwen3:4b`, did not find the target |

Not exercised: `orient`, `/investigations`, `/v1/rag`, and the non-product
`/v1/repos/...` routes. Nothing here assesses them.

## Findings

**F1. `ask` ignored an explicit path.** It retrieved four other `main`
functions (`harness/examples/quickstart/rust/src/main.rs#main`,
`harness/harness-sdk/src/main.rs#main`, `deploy/service/up/package.py#main`,
`harness/runtime/examples/openshell_probe.rs#main`) and cited none from the
named file. The answer said the context did not contain it, which was correct
and honest. The envelope reported `coverage: partial` with "ranked, bounded
retrieval: evidence is a subset of the repository" but did not say that the
path in the question was never matched.

**F2. No indexed `main` symbol for the target file.** The other `main`
functions were retrievable as `<path>#main` nodes. The target file appeared
only as a whole-file document (`canonical_id` equal to its path), and
`declarations` reported no inventory. From outside, the cause is not
distinguishable between an extraction gap for this Rust file and a generation
that predates the declaration inventory. No API call yielded `main`'s span.

**F3. `locate` is path-only.** It says so in its limitations text, but the
endpoint name and the `include_definitions` parameter suggest more. Two calls
(9, 16) were spent on this.

**F4. Limits and glob semantics are discoverable only by failing.** The
64-declaration page cap and the 500-line read cap appeared as 400/413 errors,
not in the OpenAPI schema. The `files` glob is root-anchored, and an
unanchored partial path returned `files: []` with `coverage: complete`.

**F5. Partial reads carry no integrity anchor.** `total_lines` and
`text_sha256` were `null` on both partial reads (only `returned_text_sha256`
was set), so the merged file could not be checked against a whole-file hash.
Line numbering was validated by the evaluator by counting.

**F6. Latency.** The single `ask` call took 138 s.

## Assessment

What worked: generation pinning, an `envelope` on every response with
coverage and limitations, honest refusal in place of a guess, and
`files` + `source` returning exact, hash-tagged bytes with line numbers. That
was sufficient to answer fully with citations.

What did not: discovery and understanding. The only successful path required
knowing the file path in advance, so it was deterministic file access rather
than code intelligence. The semantic path failed on the easiest form of the
question.

Roughly 11 of the 18 calls were avoidable with better affordances (calls 3, 7,
8, 9, 11, 12, 14, 16, 17, plus the repeated declarations call and the
two-part read).

## Recommendations (proposals; none authorized)

1. Honour explicit paths in `ask`: pin first-stage retrieval to a named,
   existing path, and say in the envelope whether it matched.
2. Make symbol lookup first-class: definition-name search (or a symbols
   endpoint) returning path, symbol and start/end lines.
3. Explain missing declaration inventories: older generation, unsupported
   language, or extraction failure, plus a generation-level feature manifest.
4. Make failures actionable and limits visible: put the allowed range in
   400/413 bodies and the caps in the OpenAPI schema; return `total_lines`
   and a whole-file hash on partial reads.
5. Fix glob ergonomics: hint on empty results ("did you mean `**/...`"), a
   suffix or contains mode, and documented anchoring.
6. Add a bundled "symbol with context" call (text, line range, hash).
7. Reduce `ask` latency or offer an async form; report model and retrieval
   timings.
8. Expand `/v1/product/capabilities` into a machine-readable usage guide:
   endpoints, limits, glob semantics, recommended call order.

## Limits of this evidence

- One question, one repo, one language, one evaluator, one `ask` call with the
  default small local model. Do not generalize F1 to other models or `top_k`.
- The cause of F2 is unverified; confirming it needs the operator to check the
  generation's ingest record or re-ingest, which the evaluator did not do.
- `investigations` and `orient` were not tried and may close some of these
  gaps.
- Raw responses were kept only in the evaluator's session scratch space and
  are not archived; the figures above are from the session transcript.
