---
title: "Secret screening rerun with table rules and the last false-positive fixes (#548)"
type: evaluation
status: proposed
date: 2026-12-26
tags: [evaluation, security, screening, issue-548, issue-629, mealie]
related:
  - "[First run](/DOCS/test_results/2026-12-26-548-screening-evaluation.md)"
  - "[Rerun after the rulings](/DOCS/test_results/2026-12-26-548-screening-rerun.md)"
  - "[Frozen protocol](/DOCS/evaluations/2026-12-25-548-screening-protocol.md)"
---

# Secret screening rerun, policy version 3

**Development-informed regression evidence, not independent validation.** The
rules were changed after results on these two repositories were seen. The two
earlier reports are unchanged.

Same pinned commits, frozen questions, judge and method. Per-file classes are in
[the data file](/DOCS/test_results/2026-12-26-548-screening-rerun-policy3.json).

| | Mealie: first / second / now | This repository: first / second / now |
| --- | --- | --- |
| Code files withheld | 37 / 31 / **29** of 1,049 (2.8%) | 55 / 52 / **51** of 728 (7.0%) |
| Questions reachable, partial, lost | 6-1-2 / 8-0-1 / **8-0-1** | 2-5-1 / 3-5-0 / **3-5-0** |
| Call relationships lost | 13% / 10% / **10%** | 19% / 18% / **17%** |
| False positives among withheld files | 8 / 2 / **0** | 6 / 1 / **0** |

With screening off, all questions are reachable and stored counts equal the first
run's. No newly withheld file appeared, and no text or vector from a withheld
file is stored.

## What remains withheld

| Class | Mealie | This repository |
| --- | --- | --- |
| Real credential | none seen | none seen |
| Test fixture with a made-up value | 26 | 44 |
| Default or example that would work as written | 9 | 11 |
| Address form with a real host | 0 | 1 |
| Withheld for its name | 1 | 0 |

This repository remains above the 5% owner-review trigger (SC-004).

## Remaining losses

- **Mealie, database connection question:** needs two settings files, each
  withheld for one working default password. Correct under the specification.
- **This repository, five partial questions:** one test function each, in files
  with made-up credentials. Accepted by the owner on 2026-12-26 as a limitation
  of whole-file withholding.

## Tables (#629)

These two repositories hold little tabular data, so this run shows only that the
table rule withholds nothing new on them. Detection was checked separately:
14 made-up CSV (comma and semicolon), XLSX, DOCX and HTML files converted with
docling 2.77.0 are all refused. Planted pairs cover both sides of each form. No
evaluation on real tabular data has been made, so the false-positive rate on
spreadsheets is unknown. What tables still miss is listed in the deployment
guide.
