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

- [ ] T001 Verify the names Claude Code and Codex report, without a model call
- [ ] T002 `clients.py`: discover, register through each client's own command,
      record registrations; never replace a registration unasked (FR-071)
- [ ] T003 `install` command, with `--client`, `--alias`, `--replace`
- [ ] T004 `approve`: default clients from `install` (new and revoked entries
      only), default destination from the last approval, both named as defaults
      in the summary (FR-044)
- [ ] T005 `approve`: ask at a terminal for what is missing (name, origin,
      destination) in place of mandatory options; unchanged without a terminal
- [ ] T006 Serve the default store when no legacy record is given; start with no
      approvals and deny (User Story 1.1)
- [ ] T007 `doctor`: client registrations, and approvals a registered client
      cannot use (FR-053)
- [ ] T008 Version 0.2.0, pinned runtime requirements, install from a release
      with no checkout (FR-080); upgrade and return keep grants (SC-U9)
- [ ] T009 The whole adapter test suite on Windows in CI (FR-082)
- [ ] T010 README and migration notes from the pilot
- [ ] T011 Walkthrough against a real, isolated Foundry with a synthetic
      repository (SC-U1, U2, U4)
- [ ] T012 Lint, private-address check, CI on Linux and Windows; record results

## Not decided by this phase

- `doctor` cannot learn the served product API version: no route serves it.
  Adding one is a Foundry change.
- No loopback origin is suggested: ADR-061 says the origin has no default in
  code. It is asked for once.
