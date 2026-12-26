# Windows walkthrough (Phase 0 release gate)

Run on a Windows machine with `uv`, `git`, and Claude Code or Codex installed. It
uses a made-up Foundry on the same machine, so nothing real is disclosed. Calls
through a client drive its model; everything here before step 6 does not.

The commit being accepted is `1085e97ca68f64c2921d2fe2a0bdf63faad5f47f`.
If `foundry-mcp` is not found after step 2: `uv tool update-shell`, then a new
terminal.

1. Start the stand-in, in its own terminal, from a checkout at `1085e97ca68f64c2921d2fe2a0bdf63faad5f47f`:
   `cd mcp_server; uv run python tests/stand_in.py`. Note the address it prints.
2. In another terminal, install without the checkout:
   `uv tool install --with-requirements https://raw.githubusercontent.com/sankar-ramamoorthy/rag-foundry-universal/1085e97ca68f64c2921d2fe2a0bdf63faad5f47f/mcp_server/requirements.lock.txt "foundry-mcp @ git+https://github.com/sankar-ramamoorthy/rag-foundry-universal@1085e97ca68f64c2921d2fe2a0bdf63faad5f47f#subdirectory=mcp_server"`
3. `foundry-mcp install` registers with each client found. If a server called
   `foundry` is already registered it is left alone and you are told.
4. `foundry-mcp approve`, and answer: the stand-in's address, `httpx`, a
   destination, then `httpx` to confirm.
5. `foundry-mcp approve second`, then type `second`. The destination should be
   offered as your last one.
6. In a new client session: ask it to open `httpx`, read a file, then `second`.
7. `foundry-mcp revoke second`; in the same session, ask for `second` again. It
   should be refused.
8. Press Enter in the stand-in's terminal, then `foundry-mcp approve httpx`. It
   should show the old and new generation and ask once.
9. Run the step 2 command again with `--force`: `foundry-mcp list` should be
   unchanged.
10. `foundry-mcp doctor` should report no PROBLEM except anything you changed on
    purpose.

Record for each step: what happened, how long it took you, and anything you had
to work out for yourself. Afterwards: `foundry-mcp revoke httpx`, remove the
registration with `claude mcp remove foundry --scope user` or
`codex mcp remove foundry`, and `uv tool uninstall foundry-mcp`.
