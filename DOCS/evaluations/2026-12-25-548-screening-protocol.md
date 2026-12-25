---
title: "Secret screening evaluation protocol (#548, stage 0)"
date: 2026-12-25
type: evaluation
status: draft
tags: [evaluation, security, screening, issue-548, mealie]
related:
  - "[Secret screening specification](/specs/026-secret-screening/spec.md)"
  - "[Implementation plan](/specs/026-secret-screening/plan.md)"
  - "[ADR-054: evaluation dataset isolation](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)"
---

# Secret screening evaluation protocol

**Status: for the owner's approval.** Implementation of spec 026 does not start
until the owner approves this question set, judging rule and pinned commits
(plan stage 0). Nothing is screened yet.

## Question

What evidence does withholding whole files remove from repository intelligence?

## Frozen inputs

- Questions and expected evidence: [questions.json](/DOCS/evaluations/548-screening/questions.json),
  nine for Mealie and eight for this repository.
- Pinned commits: Mealie `1624c22bf70988c7fe404ad586e2f9689f77748d`, this
  repository `643d9c183ff2a948b9e394a2f7bb2d1a16c9d8da`.
- Judge: [judge.py](/DOCS/evaluations/548-screening/judge.py).

After approval, a change to any of these is a dated amendment made before the
screened arm is run.

## Judging rule

An evidence item is a symbol or a call relationship. It is reachable in an arm
when the graph built in that arm holds it; a withheld file contributes no
symbols and no relationships. A question is **reachable** (all items),
**partial** (some) or **lost** (none). No model answers are compared: that needs
separate authorisation.

Arm A is current ingestion. Arm B is the implemented screening, with the judge
given the files listed in the generation's gap report. There is no pass
threshold for questions: the owner judges the losses. The spec's own criteria
(planted credentials, SC-003, SC-004, SC-008) are unchanged.

## Baseline (arm A), measured

All 17 questions are reachable.

| | Mealie | This repository |
| --- | --- | --- |
| Code files | 1,287 | 728 |
| Call relationships | 23,438 | 33,543 |

The graph was built offline with the ingestion graph builder. No database,
embedding or model was used, so persistence and retrieval are not measured.

## Prediction for arm B, not a result

A rough stand-in for the planned source-code profile (literal values only) was
used to choose questions. It is not the implementation.

| | Mealie | This repository |
| --- | --- | --- |
| Code files withheld | 40 (3.1%) | 41 (5.6%) |
| Of those, not tests | 15 | 9 |
| Markdown files withheld | 5 of 50 | 12 of 575 |
| Call relationships, net change | -9% | -13% |
| Questions reachable / partial / lost | 2 / 5 / 2 | 2 / 5 / 1 |

What this suggests, to be checked in stage 6:

- **This repository would pass the 5% owner-review trigger** of SC-004.
- **Some ordinary code is withheld.** In Mealie, `PK_TOKEN = "token"`, a column
  name, withholds `repository_factory.py`, the factory for every repository
  class. Some other matches are URL paths held in names such as `shareToken`.
  Others, including some in the login and PostgreSQL configuration files, look
  like default or marker passwords, which the spec treats as credentials by
  design.
- Most lost call relationships start inside withheld tests and test helpers.

The rules must not be tuned to these questions (ADR-054). The questions were
chosen knowing the predicted files, because the spec requires some whose evidence
lies in withheld files.

## Decision for the owner

1. Approve the frozen questions, judging rule and commits.
2. Separately, say whether the source-code profile should also ignore two narrow
   cases: a literal that only repeats a credential word, such as `"token"`, and
   a literal that is a URL path. Either would change FR-004, so it should be
   decided before implementation and not from these questions' results. The
   first would miss a real password that is one of those words.
