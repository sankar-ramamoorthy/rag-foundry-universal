---
title: "Gateway slice 6 (cancellation, capture, privacy): verification"
date: 2026-12-11
type: test-result
status: current
summary: "After the owner's source review, three corrections (stalled-writer exit, external-cancellation finalization, quota race): see the corrections section, whose figures supersede these. At the reviewed head 4d3232d, offline: 114 new tests (1,952 gateway tests collected; full llm_service 2,161 passed, 22 skipped by design, only the two known baseline failures); ruff clean; scoped Pyright 0, whole-project llm_service Pyright unchanged; 8 deliberate breaks all caught (two only after tests were strengthened); the same disconnect tests fail on main. Production diff: 5 files, +475/-11. Caller disconnect cancels the exchange; capture is bounded, diagnostic and never a dependency. No live inference, no provider spending, no deployment. Accepted at 43c7c6a and merged with PR #533 (98bf6eb)."
tags: [llm-service, gateway, cancellation, capture, privacy, phase-6]
related:
  - "[Slice 6 specification](/specs/022-tool-capable-gateway/slice-6-cancellation-capture-privacy.md)"
  - "[Operator guidance](/DOCS/deployment/gateway-cancellation-and-capture.md)"
  - "[Slice 5 verification](/DOCS/test_results/2026-12-11-516-slice-5-verification.md)"
---

# Gateway slice 6: verification

Part of #516, Phase 6 workstream A. The owner approved the specification on 2026-12-11
(decisions D1 to D10, requirements C1 to C4) and it merged with PR #532 (`a7f1c6a`).
The implementation is PR #533, accepted by the owner at `43c7c6a` and
merged on 2026-12-12 ([closure](#closure)). Offline only: the loopback mock provider, a per-test network guard that
fails any other connection, and one real `uvicorn` socket on the loopback interface.
No deployment, container recreation, live inference or provider spending.

The sections from here to the corrections describe the reviewed head `4d3232d`. Where they
differ from [Corrections after the owner's source review](#corrections-after-the-owners-source-review),
the corrections are current.

## Commits

| Task | Commit |
| --- | --- |
| Specification, decisions and requirements (documentation only) | add367a, merged with PR #532 as a7f1c6a |
| S6-1 disconnect cancels the exchange | d1c81bd |
| S6-2 bounded capture | fc46adb, 4f4d7cc (Pyright annotation) |
| S6-3 disclosure boundaries and Ask isolation | 4ecf99b, 304d892 (two weak checks found by breaks), 523dc60 |
| S6-4 PA-05b handoff test and operator guidance | 24ed725, 43cbde6 |

## Results

| Check | Result |
| --- | --- |
| New tests | 114: `test_cancellation.py` 15, `test_capture.py` 79, `test_capture_privacy.py` 8, `test_pa05b_handoff.py` 12 |
| Gateway suite | 1,952 collected (1,818 before this slice); none failed |
| Full `llm_service` (native Windows, root venv) | **2,161 passed, 22 skipped, 2 failed**: the two known baseline failures `test_models_endpoint_universal_without_remote_env` and `test_no_params_uses_local_ollama_default`, which fail on untouched `main` |
| Skipped by design | includes `test_a_record_file_is_owner_only_on_posix` (POSIX modes; runs on Linux CI) |
| Ruff | clean over the repository |
| Pyright, scoped (every changed or new Python file) | 0 errors with the project interpreter |
| Pyright, whole project, same interpreter, a clean `main` worktree against this branch's final head | `llm_service` unchanged at 35, with no differing error (the one error my first draft added in a test helper was fixed, `4f4d7cc`). The checkout total is 637, the recorded baseline and unchanged; a clean worktree totals 612 because this checkout holds untracked local files that it does not |
| Hosted CI on the PR head | lint, unit-tests, integration-tests, bounded-memory, frontend-contract: see PR #533 |
| Pre-commit | ruff, tailnet check, whitespace and end-of-file hooks ran on every commit. Pyright was skipped with `SKIP=pyright` (the scoped #516 exception, never `--no-verify`) after the scoped and whole-project runs above |

**Order of the Pyright gate.** The first two commits used the exception before the
whole-project comparison was run; the comparison was then run on the branch and on a
clean `main` worktree and is recorded above. The gate's outcome is unchanged.

## What the tests establish

| Requirement | Evidence |
| --- | --- |
| D1, FR-010: a disconnect cancels | barriers before the send, after the provider received the request, after its status, and racing completion at five offsets: zero or one provider request, the provider sees the connection close, one finalization log line, no task survives. The same behavior through a real `uvicorn` socket |
| The same tests on `main` | fail: a disconnect before the send still sends, and a disconnect during the call is never noticed (run against `a7f1c6a`) |
| C1 dispatch authorization | a test makes the authorization schedule a callback; the exchange starts before that callback can run, so nothing else ran between them. A cancellation that is not the watcher's, or the watcher's beside another, is not swallowed |
| Deadline | a hung provider and a trickling reply still end at the call's own deadline (504), with no disconnect |
| D4, D5, D6, FR-058: who may capture | an 18-row precedence table: global directory with every header form, per-request switch off (`0`, `false`, `no`, `off`), one `true` in three spellings, and `false`, `1`, `yes`, empty, comma-joined, repeated and conflicting values; every row returns 200; the header never reaches the provider; refused and unauthenticated calls capture nothing and create nothing; four concurrent calls with different headers write one record |
| D7, D8, D9: six routes | `openai`, `nvidia_nim`, `groq`, `openrouter`, `anthropic` and native `ollama` each against success, 429, 500, redirect, timeout, hang-up, refused connection and cancellation, with capture off and on: caller status and body, provider request count (at most 1), the exact request bytes and path are identical, and the record's attempt classification equals the caller's |
| C2 isolation | a stalled writer: the reply, a 1-second deadline and a cancellation all stay timely; 16 repeated calls leave at most 4 outstanding, drop the rest, add no more than the pool's threads, and everything drains to zero; a byte bound is enforced; unwritable storage, a full store, an over-size record (bodies dropped, `omitted` said, hashes kept), retention pruning on write and zero days, and a failing builder or serializer all leave the call untouched |
| C3 authentication material | across the slice 2 privacy scenarios with capture on, no caller token, admin secret, pin, signing or fingerprint key, endpoint key, custom-header secret, URL credential, `Authorization`/`Bearer`/`x-api-key`, provider address or `api_base` appears in any record, path, log or error; a provider echoing credentials is scrubbed to `<redacted>`; the observation type has no field that could hold any of them |
| FR-021, FR-022 | logs and errors with capture on are as clean as with it off |
| FR-024 Ask | `/generate` sends an identical provider request before and after captured gateway calls; Ask's capture context is unchanged |
| PA-05b | `test_pa05b_handoff.py`: a reference decision model (not PeriAgent's code): `not_sent` releases; no reply, a provider error and native Ollama unknown usage retain; authoritative usage reconciles; cancellation stops the next turn and late tool execution; capture off, broken or failing never changes a decision |

## Deliberate breaks

Each break was applied to the committed code and the named test run; all eight were caught.

| Break | Caught by |
| --- | --- |
| Header accepts any value | precedence table |
| A false header vetoes operator-wide capture | precedence table |
| Write inline instead of on the pool | stalled-writer test (a 30-second stall) |
| Remove the outstanding bound | accumulation test |
| Add the provider address to the record | privacy test (**missed at first**: it looked for host and port; now looks for the host and `api_base`) |
| A suspension between the authorization and the send | authorization-order test |
| The watcher claims every cancellation | unit test (**missed at first**: no test combined two cancellations; added) |
| Ignore a disconnect before the send | pre-send test |

## Production diff

Five files, +475 / -11: `gateway/disconnect.py` (new, 86), `gateway/capture.py` (new,
232), `gateway/completions.py` (+111/-1), `gateway/transport.py` (+30/-1: an
`AttemptCancelled` subclass of `CancelledError` carrying how far the attempt got) and
`core/provider_capture.py` (+27, additive: an optional directory argument to
`_write_record`, and the omission of the gateway records' bodies). Test support:
`tests/gateway/mock_provider.py` now notices a client hang-up while trickling.

## Deviations from the specification as written

- **Records for calls that never reached dispatch are not written**, including a disconnect before the send (`not_sent`): the spec says a record for an attempt; nothing was attempted. A connection refused after dispatch is recorded.
- **A departed caller still gets a response object** (a 502 `provider_unreachable` with the true attempt classification) that the server discards; the evidence is the log line and, when capture is on, the record. No new code was added.
- **The `X-LLM-Capture` parser is stricter than `/generate`'s** (exactly one `true`, case-insensitive, spaces ignored). `1`, `yes` and `on` do not capture. This is D6 as approved.

## Unresolved limitations

- A stuck capture write cannot be cancelled. (At `4d3232d` it could also block interpreter exit; corrected, see F1 below.)
- A dropped, failed or unwritten record is indistinguishable from capture being off (by design; no receipt or readback).
- Capture records hold message content, tool arguments and results, reasoning and continuation as exchanged. Scrubbing is the #511 mechanism and does not claim arbitrary content is secret-free. POSIX modes are asserted by a test that is skipped on native Windows.
- Native Ollama usage stays `unknown`; the Slice 4 live-validation items are still outstanding. No live provider, no billing behavior and no provider-side stop were exercised or claimed.
- The Windows loopback privacy-fixture timeout recorded earlier was not investigated.

## PA-05b implications

None of the wire changed. A caller disconnect now releases the gateway's provider
connection promptly; before PR #533 the call ran until the provider answered or its
deadline. Accounting is the same either way: the runtime treats a call it abandoned as
`possibly_sent` and keeps its reservation.
Ordinary requests omit `X-LLM-Capture`; capture never decides accounting; the default
packaged deployment must not enable operator-wide capture (PA-06/PA-07, requirement C4).

## Corrections after the owner's source review

The owner reviewed the source at `4d3232d`, accepted the architecture, cancellation
ownership, dispatch authorization, bounded admission, structural credential exclusion and
wire contract, and raised three findings. Each was reproduced by a failing test before the
production change. Same limits as above: offline, no deployment, live inference or spending.

| Finding | Reproduced at `4d3232d` as | Correction | Commit |
| --- | --- | --- | --- |
| F1: a stalled write holds the process open | a child process with a permanently stalled writer had not exited after 15 s | daemon writer in place of `ThreadPoolExecutor`; one second of grace at exit for healthy writes | face906 |
| F2: external cancellation is not finalized | no log or record for a dispatched call cancelled by something else, alone or with a disconnect; also none for a successful call cancelled while the handler was finishing | finalize once, then re-raise; success is finalized before the watcher is awaited | 1c81e0f |
| F3: concurrent writes pass one quota check | two records written into room for one | one writer thread | 57c4cae |

**Total storage limit (F3).** It is a best-effort threshold, not a hard bound, for the
store as a whole. Gateway writes in one process can no longer race each other. `/generate`
captures, which write from concurrent threads, and other processes check independently and
can overshoot by about one record per other write in flight. An exact installation-wide
quota would need coordination across every writer, including Ask, and is not introduced. No
lock is shared with Ask; a test stalls the gateway's check and shows an Ask write completes.

**Byte bound.** The 64,000,000 bytes bound the request and reply bodies of pending
records only, not process memory and not serialization copies.

**Trade-offs introduced.**

- One writer: while a write is stuck, gateway capture stops (before, a second thread could
  still write). Three more records wait; the rest drop.
- A process exit can discard outstanding records and can leave an incomplete, unparseable
  JSON file, which still counts toward the total. An exit by signal or kill may skip the
  one-second grace.
- A filesystem call in uninterruptible kernel I/O can still delay reaping of the process.
  The test uses a synthetic stalled writer, not a stalled filesystem.
- Nothing is finalized after `SIGKILL` or process failure, and a second external
  cancellation can interrupt the transport's cleanup sooner; neither is claimed otherwise.
- `/generate`'s own background capture still writes through the event loop's default
  executor, which is joined at loop shutdown. That is unchanged Ask behavior.

**Results at the corrected head.**

| Check | Result |
| --- | --- |
| New tests | 17 (2 shutdown in real subprocesses, 13 cancellation finalization, 2 quota); 131 for the slice |
| Gateway suite | 1,969 collected |
| Full `llm_service` (native Windows, root venv) | 2,178 passed, 22 skipped, 2 failed: the same two baseline failures |
| Ruff | clean over the repository |
| Pyright | scoped, every Python file changed against `main`: 0. Whole project against a clean `main` export, same interpreter: `llm_service` 35 and 35 with no differing error; checkout total 637, the recorded baseline |
| Deliberate breaks, isolated copies | 7 of 7 caught: non-daemon writer, no exit grace, two writers, a lock shared with Ask's writes, no finalization on external cancellation, external cancellation swallowed, watcher awaited before the success log |
| Production diff against `4d3232d` | 3 files, +82 / -27 (`capture.py`, `completions.py`, a docstring in `provider_capture.py`) |
| Production diff against `main` | 5 files, +534 / -15 |

## Closure

| Item | Value |
| --- | --- |
| Accepted head | `43c7c6a`, by the owner, including findings F1 to F3, the single-writer design and the limitations above |
| Before merge | head unchanged, five required checks green, clean tree, `main` still at `a7f1c6a` |
| Merge | PR #533, merge commit `98bf6eb8f448e8baa10c7dc5c89f82c0cb835406`, 2026-12-12 |
| Checks on merged `main` | lint, unit-tests, integration-tests, bounded-memory and frontend-contract all passed on `98bf6eb` ([run](https://github.com/sankar-ramamoorthy/rag-foundry-universal/actions/runs/49061169278)) |
| Issue | #516 closed as completed offline; outstanding verification tracked in #535 |

This closes slice 6, the last of the six gateway implementation slices. It is an offline
result, not production readiness. Live compatibility, packaging, deployment and runtime
integration are listed as
[not verified](/specs/022-tool-capable-gateway/plan.md#after-the-six-slices-not-verified).
