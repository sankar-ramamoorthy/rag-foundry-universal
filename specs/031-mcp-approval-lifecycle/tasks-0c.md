# Tasks: MCP approval lifecycle, Phase 0c (#604)

**Scope**: versioned release, `install`, client and destination defaults, serving
the store by default, Windows CI, migration notes, README.
**Requirements**: FR-044, FR-053, FR-070, FR-071, FR-080 to FR-083; User Story
1.1; SC-U1, SC-U2, SC-U4, SC-U7 to SC-U9.

**Owner rulings, 2026-12-26**: remember the last disclosure destination and offer
it as the default; show the effective destination and client binding before
confirmation; never silently expand an existing approval; discover installed
clients and remove unnecessary mandatory arguments; real Foundry verification is
mandatory before the complete Phase 0 release is accepted.

- **May change**: `mcp_server/`, `specs/031-*`, the `mcp-server-windows` CI job,
  and user documentation.
- **Must not change**: any Foundry service or the product API. No release tag is
  created and no client configuration of the user is changed.

## Tasks

- [X] T001 Verify the names Claude Code and Codex report, without a model call
- [X] T002 `clients.py`: discover, register through each client's own command,
      record registrations; never replace a registration unasked (FR-071)
- [X] T003 `install` command, with `--client`, `--alias`, `--replace`
- [X] T004 `approve`: default clients from `install` (new and revoked entries
      only), default destination from the last approval, both named as defaults
      in the summary (FR-044)
- [X] T005 `approve`: ask at a terminal for what is missing (name, origin,
      destination) in place of mandatory options; unchanged without a terminal
- [X] T006 Serve the default store when no legacy record is given; start with no
      approvals and deny (User Story 1.1)
- [X] T007 `doctor`: client registrations, and approvals a registered client
      cannot use (FR-053)
- [X] T008 Version 0.2.0, pinned runtime requirements, install from a release
      with no checkout (FR-080); upgrade and return keep grants (SC-U9)
- [X] T009 The whole adapter test suite on Windows in CI (FR-082)
- [X] T010 README and migration notes from the pilot
- [X] T011 Walkthrough against a real, isolated Foundry with a synthetic
      repository (SC-U1, U2, U4)
- [X] T012 Lint, private-address check, CI on Linux and Windows; record results

## Not decided by this phase

- `doctor` cannot learn the served product API version: no route serves it.
  Adding one is a Foundry change.
- No loopback origin is suggested: ADR-061 says the origin has no default in
  code. It is asked for once.

## Implementation record (2026-12-26)

- **Client names** (no model call, throwaway client configuration): Claude Code
  2.1.358 reports `claude-code`; Codex 0.180.0 reports `codex-mcp-client`.
- **Release install** from GitHub at a commit, with no checkout: 0.2.0 with the
  pinned versions.
- **Real clients**: `install` registered both in one command and did nothing the
  second time; Claude Code showed the server connected, Codex listed nine tools.
- **Real Foundry** (T011): vector store, ingestion and orchestrator from this
  branch with a disposable database and a stand-in embedder; three synthetic
  repositories ingested over HTTP; the released install at `646e511`; commands in
  a real pseudo-terminal; no model call. 25 of 25 checks passed: SC-U1 to U5,
  SC-U8, SC-U9, the eight evidence tools, client binding, renewal, revocation
  with the server running, and the audit history.
- Command run time was about 1 s for a first approval, an addition and a renewal.
  The user's own time (SC-U2, under 30 s) was not measured: the walkthrough
  typed the answers.
- **Found by the real Foundry**: a git repository is listed as `owner/name`,
  which had become the approval name. Fixed, with tests; the fake now has
  separate name and display name.
- A repository ingested from a `file://` address or a bare path has no name in
  Foundry (`repo-xxxxxxxx`) and is approved under that placeholder.

- **CI** at `f7ff9cf`: all eight jobs passed. Linux 1,019 passed, 12 skipped;
  Windows Server 2025 1,010 passed, 21 skipped. The first Windows run of the
  whole suite failed one test that started the program without `SystemRoot`.

## Still needed to accept the Phase 0 release (owner)

- A walkthrough against your own Foundry, timing SC-U2 and SC-U4.
- The [Windows walkthrough](windows-walkthrough.md).
- The `foundry-mcp-v0.2.0` tag.

## Acceptance preparation (2026-12-26, at the merged commit `256f363`)

- The released install from GitHub at that commit passed the model-free
  walkthrough 25 of 25 against real isolated services built from it, and again
  against services built from `77ab11c` (the production checkout's commit), so
  acceptance needs no deployment.
- Real Claude Code 2.1.358 and Codex 0.180.0, in throwaway configuration
  directories, with a project-local `foundry` registration like the pilot's.
  Defect: `install` advised `--replace`, which changes user-wide registrations
  only. It now says to remove the registration with the client's own command and
  changes nothing. The [Linux walkthrough](linux-walkthrough.md) removes the
  pilot first, so it works at `256f363` without this fix.
- The [Windows walkthrough](windows-walkthrough.md) is pinned to that commit; its
  stand-in steps were run through on Linux.

## Re-pinned to the release commit (2026-12-26, at `1085e97`)

- Both walkthroughs now install `1085e97`, the commit to be deployed, accepted and
  tagged. Its adapter differs from `256f363` by the `install` advice fix above.
- The released install from GitHub at `1085e97` passed the model-free walkthrough
  25 of 25 against isolated services built from `1085e97`.
- The owner's walkthroughs, the timings and the tag are still outstanding.

