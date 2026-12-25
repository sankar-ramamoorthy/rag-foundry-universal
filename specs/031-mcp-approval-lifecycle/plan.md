# Implementation Plan: MCP Approval Lifecycle

**Spec**: [spec.md](spec.md) | **Issue**: #604 | **Status**: accepted
2026-12-25. Phase 0a tasks: [tasks.md](tasks.md); store schema:
[data-model.md](data-model.md).

## Phases and gates

| Phase | Delivers | Entry gate | Exit evidence |
|---|---|---|---|
| Review | spec 031, ADR-063 | done | accepted 2026-12-25 |
| 0a | store, strict schema, locking, live enforcement, effective scope, classification, new codes; legacy mode unchanged | review | SC-U3, U6, SC-S1 to S5, S7 tests |
| 0b | command line, confirmation, audit, `doctor` | 0a | SC-U5, SC-S6, SC-S8 |
| 0c | versioned release, `install`, client binding defaults, Windows CI, migration notes, README | 0b | SC-U1, U2, U4, U7 to U9 |
| 1 | approval inside the session | #605 GO, own spec | human-answer evidence per client |
| 2 | approval management in the Foundry UI | own spec and ADR; authentication for approval writes (#208) | own criteria |
| 3 | follow new generations, opt-in | spec 026 released and verified, and a separate ADR | own criteria |

Until 0c the store is used only when `--store` is passed, so that merging 0a or
0b changes nothing for the pilot, which runs from a source checkout.

0a, 0b and 0c are separate pull requests. **Nothing is released until all three
are done and the whole Phase 0 experience is verified.** Phase 0 does not depend
on spec 026, and spec 026 does not depend on Phase 0.

## Release gate

One Phase 0 release, when:

- every SC in the spec passes on Linux, including a recorded walkthrough against a
  real Foundry (timed for SC-U2 and SC-U4);
- the adapter's tests pass in CI on Linux and Windows;
- a recorded walkthrough on a Windows machine covers install, registration,
  approve, switch, revoke and upgrade against a **synthetic** Foundry stand-in
  running on that machine (from the existing `tests/fake_foundry.py`), so the
  gate does not depend on how Windows reaches a real Foundry.

## Design notes for planning

- Code stays in `mcp_server/`. New modules: store, platform (paths, lock,
  permissions), audit, command line, capability registry. `tools/common.authorize`
  becomes the single scope-and-snapshot check, used by every tool.
- Tests precede each slice: table-driven invalid stores, two-writer and
  kill-during-write tests, fault injection at each audit step, a registry test
  that enumerates the server's tools, and a test that runs every tool and asserts
  the store and log are untouched.
- Tool count (FR-033): update `tests/integration/test_stdio.py` (asserts eight),
  the tool lists in `test_tools_navigation.py` and `test_authorization.py`, and
  the README (which says six and lists eight). Recorded pilot reports stay as
  they are.
- Release: a tag per adapter version, installed with `uv tool install` from the
  repository subdirectory.
- To verify before 0a: that the MCP library exposes the client's reported name to
  a tool call (`client_params` on the connection), and which names Claude Code and
  Codex report.
- To verify before 0c: lockfile handling for tool installs; Windows console entry
  points over stdio; how `doctor` learns the served product API version. A new
  Foundry route for that would be a Foundry change, raised first.
- Rollback: reinstall the previous version; the legacy file is never modified.

## Windows connectivity (assessed separately; not part of Phase 0)

The product API listens on loopback and MUST NOT be exposed to the network
(ruling OD2). An SSH local forward is a candidate interim mechanism: forward a
loopback port on the Windows machine to the product API's loopback port on the
Foundry host, and use the local address as the store's origin.

- **Keeps:** no new Foundry listener; transport encrypted; SSH authenticates who
  may connect to the host.
- **Does not give:** caller authentication for the API. While the tunnel is up,
  any process on the Windows machine can use the whole orchestrator API, including
  every repository's source and the routes that spend model time.
- **Needs:** an SSH server on the Foundry host (a host change, operator only) and
  a client on the Windows machine. Availability of both is unverified.
- **If used:** a dedicated account limited to forwarding that one port, bound to
  loopback on both ends, never a gateway forward.
- **To test:** that the host's loopback publication of the port is reachable
  through the forward, and the adapter's behaviour when the tunnel drops.

This is an assessment, not an approval to set it up.

## Constitution check

- II, VII: no database or service change; ADRs referenced, not restated.
- III: not applicable. VIII: tests first.
- VI: issue #604.

## Risks

| Risk | Handling |
|---|---|
| A process with the user's shell grants itself access | stated limit (FR-004); audit record |
| Text in one approved repository steers reading of another | alias restriction (FR-041); destination per entry |
| Client binding is mistaken for authentication | FR-044 wording; never "verified" |
| Windows rename fails while a reader holds the file | bounded retry of the local file, Windows CI |
| Confirmation fatigue after ingestion | show what changed; Phase 3 |
