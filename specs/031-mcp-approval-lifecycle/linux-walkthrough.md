# Linux walkthrough (Phase 0 release gate)

Run against your own running Foundry, at commit `256f363e33124253688470f66cec50067140638c`.
No deployment is needed: the model-free walkthrough passed 25 of 25 against services
built from that commit and from `77ab11c` (2026-12-26).

Steps 5, 7, 8, 9, 10 and 13 use a client session that drives a model, so what it
reads leaves this machine. Use public repositories, not private code.

You need two repositories ingested and ready, called A and B below.

1. If the pilot is still registered for your Foundry checkout folder only, remove
   it. There it wins over the user-wide registration:
   `cd <your checkout> && claude mcp remove foundry --scope local`.
   The pilot's approval record is not touched.
2. Install, from any folder:

   ```
   uv tool install --with-requirements https://raw.githubusercontent.com/sankar-ramamoorthy/rag-foundry-universal/256f363e33124253688470f66cec50067140638c/mcp_server/requirements.lock.txt \
     "foundry-mcp @ git+https://github.com/sankar-ramamoorthy/rag-foundry-universal@256f363e33124253688470f66cec50067140638c#subdirectory=mcp_server"
   ```

   If `foundry-mcp` is not found afterwards: `uv tool update-shell`, then a new
   terminal.
3. `foundry-mcp install`
4. `time foundry-mcp approve`. Answer: the orchestrator's address
   (`http://127.0.0.1:8004` with the default compose ports), A, where the content
   will go, then A's name to confirm.
5. In a new client session: ask it to open A and read a file (SC-U1).
6. `time foundry-mcp approve B` (SC-U2: under 30 seconds). Your last destination
   should be offered.
7. In the same session: open B, read a file, then A again (SC-U3).
8. `foundry-mcp approve A --structure`, then ask the same session what calls one of
   A's functions.
9. Ingest A again in the usual way. Ask the session to open A: it should say the
   approved generation is no longer current. Then `time foundry-mcp approve A`
   (SC-U4): old and new commit, one confirmation. The same session reads A again.
10. `foundry-mcp revoke B`, then ask the session for B. It should be refused
    (SC-U5).
11. Run the step 2 command again with `--force`: `foundry-mcp list` should be
    unchanged (SC-U9).
12. `foundry-mcp doctor` should report no PROBLEM.
13. With Codex installed: repeat step 5 in a new Codex session (SC-U7).

Record for each step: what happened, how long it took you, and anything you had to
work out for yourself.

At your next release, run `foundry-mcp doctor` and read a file again with nothing
else changed (SC-U8).
