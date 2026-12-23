---
title: "T040 Codex discovery evidence: how to read and re-check it"
date: 2026-12-23
type: test_result
status: current
tags: [mcp, t040, evidence]
related:
  - "[T040 report](/DOCS/test_results/2026-12-23-571-t040-discovery.md)"
---

# T040 evidence files

Context and conclusions are in the [T040 report](/DOCS/test_results/2026-12-23-571-t040-discovery.md).
These files are the recorded Codex 0.179.0 run, copied with paths replaced by `$HOME`, `$WORK`
(the verifier's private temporary directory) and `$FOUNDRY_CHECKOUT`. `run.sh`, `capture.sh` and
`commands.txt` are kept **as they were run** and are a record, not ready-to-run scripts.

## Re-check the recorded evidence (no Codex, no Foundry, no model)

```
cp -r DOCS/test_results/2026-12-23-571-t040-evidence /tmp/t040-check   # any scratch directory
cd /tmp/t040-check
mv verify.py.txt verify.py
python3 -I verify.py
```

Expected last line: `Exact match`. It compares `home.jsonl` (Codex app-server inventory),
`wire.jsonl` (the same with the wire captured), and `requests.jsonl` / `responses.jsonl` (the MCP
exchange: exactly `server/discover` then `tools/list`, no `tools/call`). It rewrites
`inventory.json` in the scratch copy. Run it on a copy, not in the repository.

## Name mapping

| In the repository | Original name | Purpose |
|---|---|---|
| `verify.py.txt` | `verify.py` | equality and shape checks over the files above |
| `inventory.py.txt` | `inventory.py` | the driver that spoke to `codex app-server --stdio` |

Renamed only so the repository's linter does not process them. Contents are unchanged.

## Re-running the capture (needs Codex 0.179.0 and the adapter)

Not required to review the result. If wanted: rename `inventory.py.txt` to `inventory.py`, set
`WORK` to a new private directory holding the files, set `CODEX_HOME=$WORK/home` and register the
adapter as in `commands.txt`, then adapt `run.sh` (its `cd $WORK` is a placeholder from
sanitizing, and it expects `home/` and `wire/` Codex homes to exist). `capture.sh` is a pass-through
`tee` placed around the adapter in the `wire` registration. Use a synthetic approval record only.

## Files

`commands.txt` the recorded sequence; `list.txt`, `list.trace` the `codex mcp list` output and its
strace (one `execve`, no adapter launch, no `connect`); `home.jsonl`, `wire.jsonl` app-server
responses; `requests.jsonl`, `responses.jsonl` the final clean MCP capture; `inventory.json` the
inventory written by `verify.py`; `home.stderr` a Codex warning; `mixed-attempts.jsonl` requests
appended by earlier attempts (see the report).
