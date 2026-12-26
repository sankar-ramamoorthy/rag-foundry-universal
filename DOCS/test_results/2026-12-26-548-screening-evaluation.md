---
title: "Secret screening evaluation (#548, stage 6)"
type: evaluation
status: proposed
date: 2026-12-26
tags: [evaluation, security, screening, issue-548, mealie]
related:
  - "[Frozen protocol](/DOCS/evaluations/2026-12-25-548-screening-protocol.md)"
  - "[Secret screening specification](/specs/026-secret-screening/spec.md)"
  - "[Screening, operator view](/DOCS/deployment/secret-screening.md)"
---

# Secret screening evaluation

**Screening is not ready to release.** This repository crosses the 5% owner
review trigger (SC-004), and the rules withhold some files that hold no
credential, against the owner's ruling on context (FR-025). The owner's
judgement is pending.

This is a **targeted development regression evaluation**, not held-out
validation. The rules were frozen at commit `0f431ac` (recorded on #548) before
they ran on either repository. The questions, judge and pinned commits are the
frozen ones. Per-file classes and all counts are in
[the data file](/DOCS/test_results/2026-12-26-548-screening-evaluation.json).

## How it was run

Each pinned commit was ingested twice through the real ingestion and vector
services, with screening off (A) and on (B): services as local processes, a
throwaway Postgres container, a stand-in embedder, no model calls.

## Files withheld

| | Mealie | This repository |
| --- | --- | --- |
| Indexed code files | 1,049 | 728 |
| Code files withheld | 37 (3.5%) | **55 (7.6%)** |
| Of those, tests | 28 | 46 |
| Markdown files withheld | 4 | 9 |
| Files withheld for a finding | 44 | 67 |
| of those, already withheld before #548 (spec 025) | 3 | 3 |

The protocol's Mealie figure of 1,287 code files counts `.vue` files, which
Foundry does not index.

| Class | Mealie | This repository |
| --- | --- | --- |
| Real credential | none seen | none seen |
| Test fixture | 26 | 45 |
| Default or example that would work as written | 9 | 10 |
| Generic placeholder form | 1 | 5 |
| False positive | 8 | 7 |
| Withheld for its name | 1 | 0 |

Classes come from the matched lines. Long mixed strings were masked while
reading, and for test files only the first matches of each file were read.

## Questions

| | Mealie (9) | This repository (8) |
| --- | --- | --- |
| A, screening off: reachable | 9 | 8 |
| B, screening on: reachable / partial / lost | 6 / 1 / 2 | 2 / 5 / 1 |
| Counterfactual without the false positives | 8 / 0 / 1 | 3 / 5 / 0 |

The counterfactual reruns the frozen judge with the false positives removed from
the withheld list. It measures what a fix could recover; no rule was changed.

- Mealie loses the LDAP, OpenID Connect and PostgreSQL connection questions. The
  first two depend on files withheld for a sign-in marker value; the third on
  files holding default database passwords, which the specification withholds.
- This repository's lost question, the investigation preflight, is one false
  positive: an error message stored under a key that names a token. Its partial
  questions depend on tests that hold made-up credentials.

## Graph loss

From the frozen script (graph built in memory):

| | Mealie | This repository |
| --- | --- | --- |
| Entities | 20,934 to 19,820 | 25,792 to 22,856 |
| Call relationships lost | 3,068 (13%) | 6,461 (19%) |
| of those, made by files still stored | 1,013 | 39 |
| Net change in call relationships | -9% | -19% |

From the two ingested generations:

| Relationship | Mealie A to B | This repository A to B |
| --- | --- | --- |
| Endpoint exposed by a service | **30 to 0** | 68 to 61 |
| Service declarations | none | **7 to 0** |
| Calls between services | none | 35 to 33 |
| Imports | 5,682 to 5,405 | 4,432 to 3,870 |

**Not predicted:** a compose file with a default database password is now
withheld whole, so its services and the links derived from them disappear.
Before #548 only its text was withheld. This follows FR-007, which forbids
structural facts from a withheld file.

## Safety checks on the stored data (B)

- No text, symbol or vector from any withheld file, in either repository.
- No new external-module placeholder: imports of withheld modules still resolve
  inside the repository (spec 028 FR-050).
- 1,013 (Mealie) and 19 (this repository) calls carry `target_withheld`. A
  further 18 calls in this repository had only been matched by name; they are
  now unresolved, with no note of why.

## Time and space

| | Mealie | This repository |
| --- | --- | --- |
| Ingestion, A / B | 94 s / 82 s | 195 s / 179 s |
| Screening itself | 1.2 s | 1.7 s |
| Screened copy (checkout) | 4.7 MB (54 MB) | 9.6 MB (31 MB) |

B has less to embed, and the stand-in embedder makes these
times no guide to a real deployment. A Git ingestion also holds the clone until
the copy exists.

## Where the rules disagree with the owner's ruling

1. **Route paths** are exempt under token names but not under password or secret
   names.
2. **Prose** after a word such as credential or token, and a sentence stored
   under such a key, are read as values.
3. **Generic address forms** that show where a user name and password go are
   withheld, although an explicit placeholder should not trigger on its own.

## Decisions for the owner

- Fix the three disagreements and the other false positives, then rerun? The
  rerun would be informed by these results and reported as such.
- Are fixed marker values for externally authenticated users credentials? They
  cost two Mealie questions.
- Should service facts still be derived from a withheld compose file, as spec
  025 did? This would amend FR-007.
- Is losing 7.6% of this repository's code files, mostly tests, acceptable?
