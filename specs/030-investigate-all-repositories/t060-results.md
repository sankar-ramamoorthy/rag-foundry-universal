# T060 results: isolated integration run

Spec: [spec.md](spec.md). Tasks: [tasks.md](tasks.md). Scripts and how to run
them: [scripts/t060/README.md](/scripts/t060/README.md).

**Run of record**: 2026-12-24, Linux, Docker Engine 29.10.2, Compose 5.8.1.
**129 checks passed, 0 failed.**

| Part | Version |
| --- | --- |
| Foundry under test | `fa8fdb8` |
| Investigation runtime | `b0a1c4a` (contract 0.13.0-draft) |
| Previous runtime | the deployed image `9ac3f16a0828` (contract 0.12.0-draft) |
| Previous Foundry orchestrator | `1c02f64` |
| Model and embedder | a mock; no live model was called |

Both sides ran in separate Compose projects with their own networks and volumes,
every network internal and no port published. The running deployment and its
state volume were not used.

## Results

| Phase | Checks | What was shown |
| --- | --- | --- |
| Previous runtime, new Foundry, list | 8 | Investigation works; an unlisted repository is refused before the runtime; preflight passes |
| New pair, list | 14 | Works from the API and the page; unlisted refused by page, API, gate (nothing delivered) and runtime; the earlier run stays readable; preflight passes |
| New pair, no list | 75 | See below |
| No model | 2 | The run ends `model_unavailable`; after a model refresh the submission is refused naming the model |
| Expiry | 4 | A finished run's pass is refused on all four reads after 360 s |
| New gate, previous orchestrator, no list | 2 | Every evidence read fails; submissions are refused |
| Rollback with the list restored | 11 | Works with the new and then the previous runtime on the same state volume |
| Confidentiality | 13 | See below |

**No list.** Repositories never listed, and ingested after every service
started, are investigated, one of them from the page with nothing restarted.
All four reads of each run carry that run's pass and reach the pass-enforcing
routes. Missing and forged passes, another repository's pass and another
generation are refused. Unknown, building, failed and deleted repositories are
refused at submission. After re-ingestion or deletion a held pass is refused,
and a run in progress stops at its next read. Runs still work after restarting
the gate, orchestrator and runtime, and finished runs stay readable. A stopped
runtime is reported as the service being unavailable. Preflight passes with an
empty list and with no policy file.

**Confidentiality.** The passes that reached an evidence read (14, each whole,
payload and MAC) were not found in service logs, product responses, the requests
the model received, the runtime's state volume or a Foundry database dump. While
a run was held, the pass was in no process's arguments or environment in the
runtime container. Controls confirmed that the search finds a pass where one is
and that the logs and records searched held the run.

## Acceptance criteria

| Criteria | Status |
| --- | --- |
| AC-01 to AC-10, AC-12, AC-14, AC-15 | Shown by this run |
| AC-11 | Partly here (gate modes, unchanged behaviour with a list). The route, method, variant, peer, listener, network and log tests are the CI gate tests, not rerun by these scripts |
| AC-13 | The passing states here (list, empty list, no file). `*` and the mixed states that must fail are unit tests, not run here |

## Not covered

- A live model, a hosted model route, or native tool calling: runs used the
  JSON action mode. A live run needs separate authorisation.
- Cancelling a run, a pass expiring while its run is still going, and concurrent
  runs.
- Repositories ingested from Git URLs: fixtures were local folders.
- Passes issued but never used in a read (the previous runtime, refused
  submissions) were not in the search, which takes its values from reads.
- The runtime's own test suite, and hosts other than this one.
- The operator deployment (T070).

## Found

After a repository is deleted, asking for one of its runs answers "Repository is
not ready; retry"
([#601](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/601)).
Not fixed here. The run's pass is refused, so it is not an access problem.
