---
title: "MCP-1 pilot (#571): T041 Claude Code run on httpx (Timeout question)"
date: 2026-12-23
type: test_result
status: current
summary: "One authorized Claude Code investigation of httpx through the five Foundry tools: correct, cited answer; four tool-contract observations; Codex half run separately by the owner"
tags: [mcp, ag1, verification, t041, httpx]
related:
  - "[Spec 027](/specs/027-mcp-pilot-tools/spec.md)"
  - "[T040 report](/DOCS/test_results/2026-12-23-571-t040-discovery.md)"
  - "[Run evidence](/DOCS/test_results/2026-12-23-571-t041-claude-code-evidence/)"
---

# T041, Claude Code half: httpx `Timeout` question

Issue #571. One run, owner-authorized, on **development evidence** (ADR-054): it shows an agent can
use the tools and what felt awkward. It is **not** a comparison with a no-Foundry baseline and shows
no benefit to an agent. The Codex half of T041 is not covered here; Codex stays untested (SC-007) until its own evidence exists.

## Setup

| Item | Value |
|---|---|
| Client / model | Claude Code 2.1.357, `claude-sonnet-5-6`, Anthropic hosted inference (the approved destination) |
| Repository | `encode/httpx` at `e347fb5e93b91f7cf63a575f595f33db8d90fe20`, generation `f4b5b99f-5e9b-47ba-a35f-efddaba65e73`, still current |
| Credential review | Exact commit, 125 tracked files: no key, token or private-key patterns; only documentation and test dummies (`password="secret"`, `example-password` in two `.netrc` fixtures) |
| Agent access | Foundry tools only: no built-in tools, a strict MCP config naming one server, an empty working directory |
| Limits | $1 budget, 12 turns. Used 8 turns, 25 s, $0.1155 |
| Approval record | outside the repository, mode 0600, destination and time recorded |

Task (task 2 of the protocol's httpx set, a navigation task): where is `Timeout` defined and what
fields does it have; open, orient, find, list declarations, read exact lines; cite path and range;
report anything that did not behave as described.

## What happened

Seven calls, none failed: `open_repository`, `orient_repository`, `find_files` (glob `httpx/**/*.py`,
limit 50), `list_declarations` (`httpx/_config.py`), `read_source` of `_config.py` 1-158, of
`_types.py` 1-114 and of `_config.py` 244-248. Largest result 6.6 KB, so no size limit was
approached.

## Answer quality (checked against the pinned checkout, no model)

- `Timeout` at `httpx/_config.py:72-156`; fields `connect`, `read`, `write`, `pool` at 101-104;
  constructor branches 95-130; `as_dict`, `__eq__`, `__repr__`, `DEFAULT_TIMEOUT_CONFIG` at 246 and
  `TimeoutTypes` at `_types.py:54-58`: every range checked matches.
- It said the field meanings were its own reading of the names and noted that `TimeoutTypes` lists
  only a 4-tuple while the constructor also accepts 2 or 3 elements (true).
- The text of the 1-158 read is byte-identical to the checkout's lines 1-158, and every
  `returned_text_sha256` equals the SHA-256 recomputed from the returned text.

## Observations (no implementation change made; none filed as issues)

1. **`total_lines` is null on a partial read** (lines 1-158) although `find_files` reported 248
   for the same file; the 244-248 read returned it.
2. **`envelope.coverage: complete` with `complete_file: false`** on the 244-248 read. It appears to
   mean nothing follows the range, which a reader can mistake for whole-file completeness.
3. **`list_declarations` lists classes, functions and methods but not attributes**, and is marked
   `partial` ("completeness within the declared extraction scope has not been independently
   established"). The four fields had to come from reading source. This is a navigation-only limit.
4. **`text_sha256` is null on partial reads** (present on a whole-file read). `returned_text_sha256`
   is always present.
5. No refusal, stale generation, budget error or cursor continuation occurred, so those paths were
   not exercised through a real client.

## Evidence

[`2026-12-23-571-t041-claude-code-evidence/`](/DOCS/test_results/2026-12-23-571-t041-claude-code-evidence/):
`calls-and-results.json` (every call, its arguments and the full Foundry result, which includes
public httpx source text), `answer.md` (the agent's answer), `prompt.txt`, `command.txt`. The raw
stream was reduced to these: session id, local paths, the slash-command list and thinking-token
events were dropped. The result texts are verbatim.

**License.** The result texts contain excerpts of httpx source (BSD-3-Clause, Copyright 2019
Encode OSS Ltd). The license's copyright notice, conditions and disclaimer are kept with them in
[`NOTICE-httpx-BSD-3-Clause.md`](/DOCS/test_results/2026-12-23-571-t041-claude-code-evidence/NOTICE-httpx-BSD-3-Clause.md),
copied verbatim from the project's `LICENSE.md` at the pinned commit. Only the files named in the
notice are excerpted, and the project's name is not used to endorse anything.

## Remaining for T041

The equivalent Codex run is being conducted separately by the owner and is not part of this report;
until its evidence exists Codex stays untested (SC-007). T042 remains deferred.
