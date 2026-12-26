---
title: "Secret screening evaluation rerun after the detector rulings (#548)"
type: evaluation
status: proposed
date: 2026-12-26
tags: [evaluation, security, screening, issue-548, mealie]
related:
  - "[First run](/DOCS/test_results/2026-12-26-548-screening-evaluation.md)"
  - "[Frozen protocol](/DOCS/evaluations/2026-12-25-548-screening-protocol.md)"
  - "[Secret screening specification](/specs/026-secret-screening/spec.md)"
---

# Secret screening rerun

**This is development-informed regression evidence, not independent
validation.** The rules were changed after the first run's results on these two
repositories were seen (owner rulings D1 and D2). The
[first run](/DOCS/test_results/2026-12-26-548-screening-evaluation.md) is
unchanged and remains the only run made with rules that had not seen them.

Same pinned commits, frozen questions, judge and method, with policy version 2.
Per-file classes and counts are in
[the data file](/DOCS/test_results/2026-12-26-548-screening-rerun.json).

## Result

| | Mealie, first run | Mealie, rerun | This repository, first | This repository, rerun |
| --- | --- | --- | --- | --- |
| Code files withheld | 37 of 1,049 (3.5%) | 31 (3.0%) | 55 of 728 (7.6%) | **52 (7.1%)** |
| Files withheld for a finding | 44 | 37 | 67 | 57 |
| Questions reachable / partial / lost | 6 / 1 / 2 | 8 / 0 / 1 | 2 / 5 / 1 | 3 / 5 / 0 |
| Call relationships lost | 13% | 10% | 19% | 18% |
| of those, from files still stored | 1,013 | 512 | 39 | 39 |

With screening off, all 9 and 8 questions are reachable and the stored counts
equal the first run's. This repository still crosses the 5% review trigger
(SC-004).

No newly withheld file appeared. One test file is released besides the false
positives and address forms: it holds a made-up password on a reserved example
domain, which D1 counts as illustrative.

## What is withheld now

| Class | Mealie | This repository |
| --- | --- | --- |
| Real credential | none seen | none seen |
| Test fixture | 26 | 44 |
| Default or example that would work as written | 9 | 11 |
| Address form with a real host | 0 | 1 |
| False positive | 2 | 1 |
| Withheld for its name | 1 | 0 |

The remaining false positives are outside the three rulings:

- a field-type table where the key and value are both `password`;
- a template expression containing quotes, interpolated into a query string;
- a value built by joining a literal to another name.

One correction to the first run: the file it described as prose after the word
credential in fact quotes a literal password assignment. Withholding it is
correct.

## Remaining degradation (D4)

- **Mealie, database connection question:** lost because two settings files hold
  default database passwords. The specification withholds these.
- **This repository, five partial questions:** each is missing exactly one item,
  a test function that tests how credentials are handled, in a test file with
  made-up credentials. All other evidence is reachable.
- **Services (D3):** Mealie still loses all 30 endpoint-exposure links. This
  repository loses all 7 service declarations, 7 of 68 endpoint exposures and 2
  of 35 service calls.

Keeping such test files means storing them with the values removed. The
specification lists redaction as a later issue.

## Safety checks

No text, symbol or vector from a withheld file is stored, and no new
external-module placeholder appears, in either repository. Screening itself took
1.2 s and 1.7 s.

## Still open before release

- Table and CSV credentials are not detected (#629).
- The owner's judgement on the degradation and on SC-004.
