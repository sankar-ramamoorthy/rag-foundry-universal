---
title: "Enforcing that raw runtime artifacts are not committed"
type: proposal
status: proposed
date: 2026-12-08
tags: [security, git, capture, logging, issue-514]
related:
  - "[LLM Provider-Request Capture and Replay](/DOCS/deployment/llm-provider-request-capture.md)"
  - "[Credentials in older model-service logs](/DOCS/deployment/llm-credential-log-exposure.md)"
---

# Enforcing that raw runtime artifacts are not committed

Not binding and not implemented (#514).

## The rule

Raw provider captures, replay records, raw investigation records and runtime
logs never enter Git. Evidence goes in as a separate sanitized derivative.

`.gitignore` now covers the usual locations. It does not stop `git add -f`, or
a record copied under another name, and CI never sees local ignore state.

## What is already tracked (reviewed 2026-12-08)

The review looked at names, sizes, field names and patterns, not at meaning.

| Finding | Count |
|---|---|
| Provider capture or replay records | none |
| Log files or `.env` files, tracked now or ever added under those names | none |
| Strings shaped like provider or GitHub keys, in tracked JSON under `DOCS/` | none |
| Evaluation JSON under `DOCS/` with long answer, context or chunk text | 35 of 108 |
| Of the tracked JSON, files holding addresses in the Tailscale range | 22 |

The 35 are older evaluation outputs that predate this rule. Whether any holds
material that should not be public needs a human reading them. Nothing was
removed and history was not changed.

## Proposed check

One script, `scripts/check_raw_artifacts.py`, in the style of
`check_private_addresses.py`, run by pre-commit and by the CI `lint` job. It
fails when a tracked file:

1. lies in an ignored raw location (this catches `git add -f`);
2. is JSON carrying an `llm_provider_capture` or `llm_provider_replay` schema
   value, wherever it is and whatever it is called;
3. ends in `.log`, `.har` or `.jsonl` and is not on the allow list;
4. is JSON under `DOCS/` with long `context`, `chunk_text` or `messages`
   fields and is not on the allow list.

The allow list starts as the files tracked today, each with its hash, so an
edit to one is reviewed again. A sanitized derivative is added to the list in
the pull request that introduces it, which makes the review visible.

Also enable GitHub secret scanning with push protection for the repository.
That is a repository setting, so it is the owner's action.

## Limits

A pre-commit hook can be skipped, and the CI step runs after the push: in a
public repository the content is already visible by then. Only keeping raw
artifacts outside the working tree prevents that.
