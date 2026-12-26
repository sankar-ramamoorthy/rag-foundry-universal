# Linux walkthrough (Phase 0 release gate)

The commit being accepted and released is `1085e97ca68f64c2921d2fe2a0bdf63faad5f47f`.
Deploy it first, then run this against your own running Foundry. On 2026-12-26 the
install command below passed the model-free walkthrough 25 of 25 against isolated
services built from the same commit.

Steps 5, 7, 8, 9, 10 and 13 use a client session that drives a model, so what it
reads leaves this machine. Use public repositories, not private code.

You need two repositories ingested and ready, called A and B below.

1. If the pilot is still registered for your Foundry checkout folder only, remove
   it. There it wins over the user-wide registration:
   `cd <your checkout> && claude mcp remove foundry --scope local`.
   The pilot's approval record is not touched.
2. Install, from any folder:

   ```
   uv tool install --with-requirements https://raw.githubusercontent.com/sankar-ramamoorthy/rag-foundry-universal/1085e97ca68f64c2921d2fe2a0bdf63faad5f47f/mcp_server/requirements.lock.txt \
     "foundry-mcp @ git+https://github.com/sankar-ramamoorthy/rag-foundry-universal@1085e97ca68f64c2921d2fe2a0bdf63faad5f47f#subdirectory=mcp_server"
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

## Accept and tag

After this walkthrough and the [Windows walkthrough](windows-walkthrough.md) pass,
tag the commit you installed, not the head of `main`:

```
git tag -a foundry-mcp-v0.2.0 1085e97ca68f64c2921d2fe2a0bdf63faad5f47f -m "foundry-mcp 0.2.0"
git push origin foundry-mcp-v0.2.0
```

If either exposes a defect, the fix makes a new commit. That commit becomes the one
accepted and tagged, and the affected steps are run again from it.
