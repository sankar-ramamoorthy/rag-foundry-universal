---
title: "T041 Codex investigation of HTTPX Timeout through Foundry MCP"
date: 2026-12-23
type: test_result
status: current
summary: "Codex used each Foundry tool once and correctly cited all four Timeout fields."
tags: [mcp, ag1, verification, t041, httpx]
related:
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[Claude Code run](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/576)"
---

# T041 Codex investigation of HTTPX Timeout

Codex found `Timeout` in `httpx/_config.py:72–156`. Its four fields are
`connect`, `read`, `write` and `pool` at lines 101–104, respectively. Each accepts
a float or None. Lines 132–138 confirm the same keys in `as_dict()`.
Lines 121–130 show how a default timeout fills unspecified fields.

## Setup and authorization

The owner approved one run of Codex CLI 0.180.0 with OpenAI-hosted
`gpt-6.3-astra` at medium effort via ChatGPT Plus. The client used ChatGPT
authentication only. Before and after the run the account showed remaining
subscription allowance and no credits. No additional spending was authorized.

The prompt and credential review came from [PR #576](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/576).
The separate mode 0600 approval outside the checkout pinned `encode/httpx`
at `e347fb5e93b91f7cf63a575f595f33db8d90fe20`, generation
`f4b5b99f-5e9b-47ba-a35f-efddaba65e73`. A model-free MCP open confirmed
currency before the run. All five model calls returned that same pin.

The adapter ran from Foundry checkout `dec99eae8bbe27f3ef10373b44ce28993e091fd1`.
Codex app-server discovery found only the five Foundry tools. The ephemeral
session used an empty working directory and isolated configuration with shell,
web search and apps disabled. Codex warned that host skill suppression was
experimental and helper aliases were unavailable under the temporary home.
Its event stream includes generic `exec` wrappers without arguments. All
recorded evidence calls went to Foundry. No shell command or web access
appeared in the trace.

## Calls and practical observations

One turn took about 26 seconds. Each tool succeeded on its first call.

1. `open_repository` confirmed the current generation.
2. `orient_repository` reported 114 files, including 60 Python files.
3. `find_files` matched only `httpx/_config.py` with `httpx/**/*config*.py`.
4. `list_declarations` gave the exact class range. It reported partial coverage
   and listed methods without instance fields.
5. `read_source` retrieved just lines 72–156. The 85 lines supported all
   field citations. The file search reported 248 lines, while the range read
   returned null for both `total_lines` and `text_sha256`. The SHA-256
   recomputed from the returned text matched `returned_text_sha256`.

The declaration range let Codex limit disclosure to the class itself.
Both clients observed partial declaration coverage and missing file metadata
on a range read. Neither needed another source of evidence. Codex made one
source read and Claude Code made three. These individual runs establish
interoperability only. They do not measure comparative efficiency or benefit.

## Citation check after the run

A model-free check used a clean HTTPX checkout at the full commit above.
The working file matched the Git blob. All 3,306 bytes of lines 72–156
matched the archived source, including line endings. The SHA-256 was
`800161e809bfedbf6f9cbbe1667b6a7aa8126a1c8adc19183b97fda81b06ad2f`.

| Citation in `httpx/_config.py` | Verified against the checkout |
|---|---|
| 72–156, 86–130 | Class and constructor boundaries match the parsed Python definitions. |
| 101, 102, 103, 104 | Assignments to `connect`, `read`, `write`, `pool` each carry an `Optional[float]` type comment. |
| 132–138 | `as_dict()` returns exactly those four keys. |
| 86–94, 121–130 | The signature accepts `timeout` and the fallback branch uses it for omitted values. The class never assigns `self.timeout`. |

This check covers the cited excerpt only. T042 remains deferred.

## Evidence

[Prompt](2026-12-23-571-t041-codex-evidence/prompt.txt) ·
[Command and configuration](2026-12-23-571-t041-codex-evidence/command.txt) ·
[Calls and full results](2026-12-23-571-t041-codex-evidence/calls-and-results.json) ·
[Answer](2026-12-23-571-t041-codex-evidence/answer.md) ·
[HTTPX license](2026-12-23-571-t041-codex-evidence/NOTICE-httpx-BSD-3-Clause.md)

Codex reported 63,955 input tokens including 59,095 cached, and 642 output
tokens. The evidence omits session identifiers, private paths and unrelated events.
