---
title: "Secret screening rerun after closing the assessed gaps (#548)"
type: evaluation
status: proposed
date: 2026-12-26
tags: [evaluation, security, screening, issue-548, mealie]
related:
  - "[Policy 3 rerun](/DOCS/test_results/2026-12-26-548-screening-rerun-policy3.md)"
  - "[Gap assessment](/DOCS/test_results/2026-12-26-548-detection-gap-assessment.md)"
  - "[Frozen protocol](/DOCS/evaluations/2026-12-25-548-screening-protocol.md)"
---

# Secret screening rerun, policy version 4

**Development-informed regression evidence, not independent validation.** The
earlier reports are unchanged. Same pinned commits, frozen questions, judge and
method. Per-file classes are in
[the data file](/DOCS/test_results/2026-12-26-548-screening-rerun-policy4.json).

## Incremental loss against policy 3

| | Mealie: policy 3 / 4 | This repository: policy 3 / 4 |
| --- | --- | --- |
| Files withheld | 36 / 36 | 56 / **58** |
| Code files withheld | 29 / 29 of 1,049 (2.8%) | 51 / **53** of 728 (7.0% / 7.3%) |
| Questions reachable, partial, lost | 8-0-1 / 8-0-1 | 3-5-0 / 3-5-0 |
| Call relationships lost | 2,406 / 2,406 (10%) | 5,859 / **6,115** of 33,543 (17.5% / 18.2%) |
| Definitions lost | 499 / 499 | 1,446 / **1,492** |
| Import relationships lost | 307 / 307 | 530 / **554** |

The two newly withheld files are `llm_service/tests/gateway/test_cancellation.py`
and `test_initialization.py`, each holding a made-up bearer token. No file was
released. No text or vector from a withheld file is stored. With screening off,
stored counts equal the first run's.

## One correction during this run

The first run of policy 4 also withheld two earlier evaluation reports: the new
bare-`pass` name matched phrases such as "one pass: ..." in prose. The rule was
narrowed (research R13) and the run repeated. The figures above are the second
run.

## Configuration files

The new names and the address-token form are in the rules spec 025 also applies
to configuration files, which run **whether or not screening is on**. Old and new
rules were compared on the configuration files of both pinned trees and of
`main`: no file changes outcome.

## Not covered

- The six gaps are checked by paired look-alikes with made-up values
  (`ingestion_service/tests/screening/test_detection_gaps.py`). These two
  repositories exercise few of the new forms, so their false-positive rate on
  other code is unknown.
- Screening the current repository would also withhold the new test file, which
  the pinned commit predates.
- This repository remains above the 5% owner-review trigger (SC-004).
