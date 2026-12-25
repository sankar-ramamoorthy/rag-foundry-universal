# Feature Specification: MCP Approval Lifecycle

**Feature Branch**: `docs/604-mcp-approval-lifecycle`

**Created**: 2026-12-25

**Status**: Draft, awaiting owner review. No implementation is authorised.

**Tracking Issue**: #604 (parent #570; feasibility spike #605)

**Roadmap Context**: Phase 6 A, coding-agent integration

**Input**: Owner rulings D1 to D5 of 2026-12-25 (recorded in #604): friction
reduction is a first-class product requirement; redesign the MCP approval
lifecycle without weakening its controls.

## Problem

One approval file covers one repository at one generation and is read once, at
start (spec 027). Adding, switching or re-approving a repository means finding
identifiers, editing JSON and restarting. The adapter runs from a source
checkout, so deploying Foundry can change the adapter.

## Scope

This spec covers Phase 0 (store, command line, enforcement, installation) as
required behaviour. Phases 1 to 3 are described in [plan.md](plan.md) and need
their own specifications.

**Not access control.** These controls limit what the MCP tools return and record
consent to a destination. They do not control access to Foundry: the product API
has no caller authentication (access review of #438), so any local process can
read any indexed repository. Authentication remains #208. Documentation, command
output and diagnostics MUST NOT describe an approval as protecting a repository.

## User Scenarios & Testing

### User Story 1 - Configure once, approve by name (P1)

1. **Given** an installed adapter and no approvals, **When** a client starts it,
   **Then** it starts, offers its tools and denies every evidence call with the
   command that creates an approval.
2. **Given** a ready repository, **When** the user runs the approve command with
   its name and confirms, **Then** the running adapter serves it on the next
   call, and the user typed no identifier and edited no file.

### User Story 2 - Switch without restarting (P1)

1. **Given** two approved repositories, **When** the agent opens one and then the
   other, **Then** both work in one session and each result carries its own pin.
2. **Given** approved repositories, **When** the agent asks which are available,
   **Then** only approved ones are named.

### User Story 3 - Renew after re-ingestion (P1)

1. **Given** an approved repository that was re-ingested, **When** it is opened,
   **Then** the result says it was superseded and names the renewal command, and
   nothing from the new generation is returned or identified.
2. **Given** the user renews during a session, **Then** calls with the old pair
   are refused as superseded, and opening the repository says its generation
   changed since this session first opened it.

### User Story 4 - Revoke and diagnose (P2)

1. **Given** a running adapter, **When** the user revokes a repository, **Then**
   the next call for it is refused as revoked.
2. **Given** a damaged store, **Then** every evidence call is denied and the
   diagnostic command says what is wrong.

## Requirements

### Grant authority

- **FR-001**: No MCP tool, prompt, resource or sequence of calls may create,
  widen or renew an approval.
- **FR-002**: Granting, widening and renewing MUST require a confirmation typed
  at an interactive terminal after a summary is shown. No flag, environment
  variable, configuration setting or piped input may supply it. Widening includes
  a new capability, a changed destination and importing a legacy file.
- **FR-003**: Narrowing and revoking need no confirmation.
- **FR-004**: Documentation MUST state the limit of FR-002: a process with the
  user's operating-system rights can drive a terminal or write the store. See
  open decision OD1.

### Approval store

- **FR-010**: Approvals MUST live in a per-user store outside any repository,
  located by platform convention on Linux and Windows, overridable by argument.
- **FR-011**: The store has a schema version, a revision, one Foundry origin and
  at most one entry per repository. Each entry records alias (unique),
  repository, generation, source commit when known, disclosure destination,
  capabilities, approval time and state (`active` or `revoked`, with time).
- **FR-012 (strict schema)**: An unknown field, a missing field, a wrong type, a
  duplicate alias or repository, or an unsupported schema version MUST make the
  whole store invalid. Nothing is repaired or partly accepted.
- **FR-013 (atomic updates)**: A writer MUST write a complete new file beside the
  store, flush it, and replace the store in one rename. A reader MUST see the old
  or the new content, never a mixture, on Linux and Windows.
- **FR-014 (concurrency)**: Writers MUST hold an exclusive lock and re-read before
  applying a change. If the affected entry, or the repository's ready generation,
  changed between the summary and the write, the change MUST be abandoned. A lock
  that cannot be obtained in a bounded time MUST fail the command.
- **FR-015**: Changing the Foundry origin MUST revoke every entry.
- **FR-016**: The store MUST be writable by its owner only. A store that others
  can write MUST be refused where the platform can show it; the documentation
  states what is checked on each platform.
- **FR-017 (fail closed)**: A missing, unreadable, invalid or unsafe store MUST
  deny every evidence call. A transient read failure may be retried a bounded
  number of times, then denies.

### Enforcement

- **FR-020**: Every call MUST be authorised against one snapshot of the store read
  for that call. Before returning evidence the adapter MUST check that the entry
  is unchanged, and discard the result otherwise.
- **FR-021**: An evidence call MUST name a repository and generation that match an
  active entry. Anything else is denied before any request to Foundry.
- **FR-022**: Cursors stay bound to repository, generation and filters (spec 027
  FR-015). The adapter MUST NOT advance a generation by itself.
- **FR-023**: Every result MUST carry its pin. The documentation states that
  content already returned to a client cannot be recalled by renewal or
  revocation.

### Capability classification

- **FR-030**: Every tool MUST have exactly one declared class. A tool without one
  MUST be refused at a single dispatch point, and CI MUST fail.
- **FR-031**: Classes and their tools:

  | Class | Discloses | Tools | Needs grant |
  |---|---|---|---|
  | `approval_status` | facts about approved entries only | `open_repository`, `list_approved_repositories` | an active entry to be named |
  | `content` | orientation, paths, declarations, source text | `orient_repository`, `find_files`, `list_declarations`, `read_source` | `content` |
  | `structure` | symbol names, relationships, traces | `find_symbols`, `get_relationships`, `trace_symbol` | `structure` |

- **FR-032**: A tool that discloses a kind of data its class does not describe
  needs a new class. An existing entry never gains a new class without FR-002.

### Discovery (amends spec 027 FR-018)

- **FR-040**: `list_approved_repositories` returns alias, repository, approved
  generation, commit and capabilities of active entries. It makes no upstream
  request. No tool, error or diagnostic may reveal the existence or name of a
  repository that has no active entry, except as FR-051 allows.
- **FR-041**: A server registration MAY be restricted to named aliases.

### Diagnostics

- **FR-050**: Each refusal MUST have a stable code, a cause and a next step:

  | Code | When | Next step |
  |---|---|---|
  | `denied` | no approval matches | approve |
  | `capability_not_approved` | entry lacks the class | widen |
  | `approval_revoked` | the entry was revoked | approve again |
  | `approval_superseded` | approved generation replaced | renew |
  | `repository_unavailable` | Foundry has no ready generation (deleted, or ingesting) | wait, or revoke |
  | `foundry_unreachable` | no answer from the origin | check the service |
  | `approvals_invalid` | FR-017 | run the diagnostic command |

- **FR-051**: `approval_revoked` is given only to a caller that presents the
  revoked entry's identifiers, or names an alias this adapter process already
  served. Otherwise the answer is `denied`.
- **FR-052**: A superseded or unavailable approval MUST be reported when the
  repository is opened, not first at a read.
- **FR-053**: A diagnostic command MUST check the store, the origin, each entry's
  generation, the adapter version, its compatibility with the product API and the
  client registration, without a model call.

### Audit

- **FR-060**: Every grant, widening, renewal, narrowing, revocation and import
  MUST append a record: time, action, alias, repository, old and new generation,
  destination, capabilities, store revision and adapter version. No source text,
  path, cursor or secret.
- **FR-061**: For a change that increases disclosure the record MUST be written
  before the store; if it cannot be, nothing changes. A revocation or narrowing
  MUST proceed and report that the record failed.
- **FR-062**: The documentation states that the log is not tamper-evident against
  the same user. It is kept until the user removes it.

### Command line

- **FR-070**: Commands: `install`, `approve`, `list`, `revoke`, `import`,
  `doctor`, `history`. `approve` resolves a name through the product API, refuses
  an ambiguous name, and shows source name, branch, commit, ingestion time, file
  count, withheld-file count, what changed since the previous approval,
  destination and capabilities before FR-002.

### Installation, upgrades and platforms

- **FR-080**: The adapter MUST be installable and upgradable from a versioned
  release, without a Foundry source checkout. Deploying Foundry MUST NOT change
  the installed adapter.
- **FR-081**: An adapter that cannot read a newer store MUST deny (FR-012). A
  Foundry answer outside the adapter's contract stays `invalid_upstream`.
- **FR-082**: No platform-specific behaviour outside one module for paths, locking
  and permissions. CI runs the adapter's tests on Linux and on Windows.

### Compatibility and migration

- **FR-090**: `--approval FILE` and `FOUNDRY_MCP_APPROVAL` keep today's behaviour:
  same parsing, one entry, `structural_metadata_approved` meaning `structure`.
  Capability classification applies to it too.
- **FR-091**: `import FILE` creates a store entry after FR-002 and leaves the file
  unchanged. Supplying both a legacy file and a store is an error.
- **FR-092**: Removing legacy support needs a later decision.

## Success Criteria

Baseline for adding one repository on 2026-12-25: two configuration files, eight
record fields, three identifiers, one new client session.

| # | Criterion |
|---|---|
| SC-U1 | Installed adapter to first source read: at most 2 commands, 0 identifiers typed or pasted, 0 files edited |
| SC-U2 | Adding a repository: 1 command and 1 confirmation, under 30 seconds of user time, 0 restarts |
| SC-U3 | Switching approved repositories: 0 user actions |
| SC-U4 | Renewal after re-ingestion: 1 command and 1 confirmation showing old and new commit, 0 restarts |
| SC-U5 | Revocation refuses the next call with the server running |
| SC-U6 | Every code in FR-050 is reachable in a test and names its next step |
| SC-S1 | No tool call changes the store or the audit log |
| SC-S2 | No output names an unapproved repository, beyond FR-051 |
| SC-S3 | No test obtains evidence from an unapproved generation, including during a concurrent renewal or revocation |
| SC-S4 | Every invalid-store case denies all |
| SC-S5 | The existing spec 027 and 028 tests pass unchanged in legacy mode |
| SC-S6 | Killing a writer at any step leaves a valid store, old or new |

SC-U2 and SC-U4 are measured by a timed walkthrough on Linux and on Windows,
recorded under `DOCS/test_results/`.

## Evaluation Evidence

**Evaluation Required**: No. No retrieval, ranking or generation behaviour
changes (Constitution III). Principle VIII applies in full.

## Open decisions for the owner

- **OD1**: D4 and the command line. FR-002 stops MCP calls and ordinary
  automation, not an agent with a shell. Closing that needs a factor the agent
  cannot supply (an operating-system password or presence check, or a store owned
  by another account). Options: (a) accept FR-004's stated limit for Phase 0,
  with client rules denying the command (recommended: no weaker than today);
  (b) require such a factor, which adds friction and platform coupling.
- **OD2**: Windows reachability. The product API listens on loopback by default.
  Using it from another machine is audience B of the access review, with no
  authentication. Phase 0 makes the adapter run on Windows; how a laptop reaches
  Foundry needs its own decision.
- **OD3**: Legacy files ignore unknown fields. FR-090 keeps that. Make `doctor`
  warn (recommended), or reject them?
- **OD4**: Bind an entry to the client name sent at connection? It catches
  accidental reuse, can be spoofed and verifies no model or provider.

## Governing References

- ADR-061 and its proposed successor on approvals, ADR-063; ADR-059.
- Specs 027 (FR-013, FR-016, FR-018) and 028 (FR-080), amended by this spec when
  Phase 0 ships.
- Access review: `DOCS/notes/20261124-product-api-access-enforcement-review.md`.
- Rationale and alternatives:
  `DOCS/proposals/2026-12-25-mcp-approval-lifecycle.md`.

**Known conflicts**: spec 027 FR-016 requires the adapter to refuse to start
without a complete record; User Story 1 here starts and denies. Spec 027 FR-018
forbids enumeration; FR-040 permits it for approved entries (owner ruling D2).

## Assumptions

- One local user. Shared or remote operation needs a separate decision (ADR-061).
- The product API's repository list and readiness routes give what `approve`
  shows, except the withheld-file count, which comes from orientation gaps. No
  Foundry change is expected in Phase 0; planning verifies this.
