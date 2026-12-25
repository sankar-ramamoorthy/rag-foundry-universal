# Feature Specification: MCP Approval Lifecycle

**Feature Branch**: `docs/604-mcp-approval-lifecycle`

**Created**: 2026-12-25

**Status**: Accepted by the owner 2026-12-25. Nothing is implemented or
activated, and no deployment is authorised.

**Tracking Issue**: #604 (parent #570; feasibility spike #605)

**Roadmap Context**: Phase 6 A, coding-agent integration

**Input**: Owner rulings of 2026-12-25 (D1 to D5, OD1 to OD4 and the review of
specs 027, 028 and 031): friction reduction is a first-class product
requirement; redesign the MCP approval lifecycle without weakening its controls.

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
Phase 0 adds no authentication.

## Terms

- **Repository authorization**: the permission an active store entry gives for
  one repository: its destination, capabilities and allowed clients.
- **Snapshot identity**: a repository and a generation. It never changes meaning.
- **Approved snapshot**: the one generation an authorization currently permits
  (per-generation approval, an interim policy: ADR-063).
- **Effective scope**: the active entries, narrowed by the registration's alias
  restriction and by client binding.
- **Evidence reference**: a repository, generation and path with lines, a
  canonical id or a cursor.

## User Scenarios & Testing

### User Story 1 - Configure once, approve by name (P1)

1. **Given** an installed adapter and no approvals, **When** a client starts it,
   **Then** it starts, offers its tools and denies every evidence call with the
   command that creates an approval.
2. **Given** a ready repository, **When** the user runs the approve command with
   its name and confirms, **Then** the running adapter serves it on the next
   call, and the user typed no identifier and edited no file.

### User Story 2 - Switch without restarting (P1)

1. **Given** three approved repositories A, B and C, **When** one session opens
   and reads A, B, C and then A, **Then** every call succeeds and each result
   carries the pin of its own repository.
2. **Given** approved repositories, **When** the agent asks which are available,
   **Then** only those in this registration's effective scope are named.

### User Story 3 - Renew after re-ingestion (P1)

1. **Given** an approved repository that was re-ingested, **When** it is opened,
   **Then** the result is `still_current: false`, names the renewal command, and
   returns and identifies nothing from the new generation.
2. **Given** the user renews during a session, **Then** calls with the old pair
   are refused as superseded and are never answered from the new generation, and
   opening the repository says its approved generation changed since this session
   first opened it.

### User Story 4 - Revoke and diagnose (P2)

1. **Given** a running adapter, **When** the user revokes a repository, **Then**
   calls are refused as described in FR-025.
2. **Given** a damaged store, **Then** every evidence call is denied and the
   diagnostic command says what is wrong.

## Requirements

### Grant authority

- **FR-001**: No MCP tool, prompt, resource or sequence of calls may create,
  widen or renew an approval.
- **FR-002**: In the supported approval workflows, granting, widening and
  renewing MUST require a confirmation typed at an interactive terminal after a
  summary is shown. No flag, environment variable, configuration setting or piped
  input may supply it. Widening includes a new capability, a changed destination,
  an added client or a removed client binding, and importing a legacy file.
- **FR-003**: Narrowing and revoking need no confirmation.
- **FR-004**: FR-001 and FR-002 protect the MCP interface and the supported
  workflows. They do not authenticate that a person is present: a process with
  the user's unrestricted operating-system rights can drive a terminal or write
  the store. Documentation MUST say so. Phase 0 requires no operating-system
  authentication (ruling OD1).

### Approval store

- **FR-010**: Approvals MUST live in a per-user store outside any repository,
  located by platform convention on Linux and Windows, overridable by argument.
- **FR-011**: The store has a schema version, a revision, the identifier of its
  last change (FR-061), one Foundry origin and at most one entry per repository.
  Each entry records alias, repository, generation, source commit when known,
  disclosure destination, capabilities (`content`, optionally `structure`), bound
  clients when any, approval time and state (`active` or `revoked`, with time).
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
  deny every evidence call. Reading the local store file may be retried a bounded
  number of times, then denies. This concerns that file only: spec 027 FR-027 is
  unchanged and no upstream request is retried automatically.
- **FR-018**: An alias, once used for a repository in a store, MUST NOT be given
  to another repository, including after revocation, so that a registration
  restricted by alias cannot come to mean a different repository.

### Enforcement, snapshot identity and revocation

- **FR-020**: Every call MUST be authorised against one snapshot of the store read
  for that call, before any request to Foundry.
- **FR-021**: An evidence call MUST name a repository in effective scope and its
  approved generation. Anything else is denied before any request.
- **FR-022**: Cursors stay bound to repository, generation and filters (spec 027
  FR-015). The adapter MUST NOT advance a generation by itself.
- **FR-023**: Every result MUST carry its pin.
- **FR-024**: Renewal changes which snapshot is authorised, never what an
  existing evidence reference means. A reference to an earlier generation MUST be
  refused, never redirected, rewritten or answered from another generation. Use
  of the new generation begins only with a pin the client obtains by opening the
  repository.
- **FR-025 (in-flight boundary)**: A revocation, narrowing or renewal takes effect
  when the store replacement completes, and the command returns after that. After
  Foundry answers, and immediately before handing the result to the client, the
  adapter MUST re-read the store; if the entry's state, generation or
  capabilities changed, or it left effective scope, the result is discarded and
  the call refused. A result that has passed this check may be delivered even if
  a change completes while it is in transit. The command neither waits for nor
  cancels calls in flight.
- **FR-026**: Evidence already delivered keeps its pin and cannot be recalled from
  a client, a model or their records. Documentation and the revoke command's
  output MUST say so.

### Capability classification

- **FR-030**: Every tool MUST have exactly one declared class. A tool without one
  MUST be refused at a single dispatch point, and CI MUST fail.
- **FR-031**: Classes and their tools:

  | Class | Discloses | Tools | Needs grant |
  |---|---|---|---|
  | `approval_status` | facts about entries in effective scope | `open_repository`, `list_approved_repositories` | an entry in scope to be named |
  | `content` | what is reached from a path the caller names or matches: orientation, paths, **one file's declarations** (names, owners, line numbers) and source text | `orient_repository`, `find_files`, `list_declarations`, `read_source` | `content` |
  | `structure` | **repository-wide** navigation of the recorded graph: lookup of a name across files, typed edges between entities, traces | `find_symbols`, `get_relationships`, `trace_symbol` | `structure` |

  `list_declarations` is file-scoped declaration navigation and stays in
  `content`: spec 028 FR-080 keeps all five MCP-1 tools usable without
  structural approval. So approving `content` without `structure` does disclose
  symbol names, file by file. It does not disclose repository-wide symbol lookup
  or relationships.
- **FR-032**: A tool that discloses a kind of data its class does not describe
  needs a new class. An existing entry never gains a new class without FR-002.
- **FR-033**: The adapter offers exactly nine tools: the five of spec 027, the
  three of spec 028 and `list_approved_repositories`. The counts in earlier specs
  and their recorded verification results describe their own releases and are not
  rewritten.

### Discovery and effective scope (amends spec 027 FR-018)

- **FR-040**: `list_approved_repositories` returns alias, repository, approved
  generation, commit and capabilities of the entries in effective scope, and
  nothing else. It makes no upstream request. No tool, error or diagnostic may
  reveal the existence or name of a repository that is not in an active entry in
  effective scope, except as FR-052 allows.
- **FR-041**: A server registration MAY be restricted to named aliases. The
  restriction applies identically to discovery, `open_repository`, content tools,
  structure tools and every tool diagnostic: an entry outside it is answered
  exactly as one that was never approved.
- **FR-042**: A restriction naming an unknown alias serves nothing for that name.
  An empty restriction is a startup error.
- **FR-043**: `open_repository` without an alias opens the only entry in scope, as
  today. With several it returns `invalid_request` pointing to the listing.
- **FR-044 (client binding, ruling OD4)**: An entry may name the clients allowed
  to use it. A connection whose reported name is not listed, or that reports
  none, sees the entry as outside scope. The name is **reported by the client**:
  binding prevents accidental reuse only. It is not authentication, and it says
  nothing about the model or destination. No output may call a client, model or
  destination verified. By default `approve` binds to the clients registered by
  `install`, shows them, and accepts `--client` or `--any-client`. Re-approving
  or renewing an active entry MUST keep its binding unless one of those options
  is given; newly registered clients are not added.
- **FR-046 (expanding an entry's clients)**: When `--any-client` would remove the
  binding of an existing active entry, the command MUST require an explicit
  confirmation of that expansion under FR-002. It names the repository and the
  clients bound now, and states that any client, including one that reports no
  name, could then receive the entry's content. Confirming a renewal or other
  change does not confirm it. Declining leaves the entry unchanged.
- **FR-045**: The listing is paged (default 20, maximum 50) under the same result
  budgets as other listings (spec 027 FR-024, FR-025). Its cursor is bound to the
  store revision and the effective scope.

### Diagnostics

- **FR-050**: Existing failure codes keep their meaning; two are added. Each
  refusal MUST have a cause and a next step.

  | When | Code | New | Next step |
  |---|---|---|---|
  | no approval in scope matches | `denied` | no | approve |
  | entry lacks `structure` | `denied`, with today's structural message | no | widen |
  | the entry was revoked (FR-052) | `approval_revoked` | yes | approve again |
  | repository in scope, generation not the approved one | `approval_superseded` | no | open the repository; renew if `still_current` is false |
  | no ready generation (deleted, or ingesting) | `upstream`, `upstream_code` `unavailable` | no | wait, or revoke |
  | no answer from the origin | `transport_error` or `timeout` | no | check the service |
  | FR-017 | `approvals_invalid` | yes | run the diagnostic command |

- **FR-051**: A superseded or unavailable approval MUST be reported when the
  repository is opened, not first at a read.
- **FR-052**: `approval_revoked` is given only to a caller that presents the
  revoked entry's identifiers, or names an alias this adapter process already
  served, and only within its registration restriction and client binding.
  Otherwise the answer is `denied`.
- **FR-053**: A diagnostic command MUST check the store, the audit log, the
  origin, each entry's generation, the adapter version, its compatibility with the
  product API and the client registrations, without a model call. It runs with
  the user's authority and shows the whole store; given a registration's alias
  restriction and client it shows what that registration sees. It prints no
  unapproved generation identifier or commit. In a legacy approval file it MUST
  warn about unknown fields (ruling OD3).
- **FR-054**: Spec 027 FR-029 is unchanged: tool failures are built from permitted
  fields only and carry no unapproved generation identifier, commit or repository
  information. A command named in a recovery text contains only an alias in scope
  or already served. What changed since a previous approval is shown only by the
  command line, as part of a grant summary.

### Audit

- **FR-060**: Every grant, widening, renewal, narrowing, revocation and import
  MUST be recorded: change identifier, time, action, outcome, alias, repository,
  old and new generation, destination, capabilities, clients, store revision and
  adapter version. No source text, path, cursor or secret.
- **FR-061 (order)**: Under the writer lock: (1) settle any earlier record with no
  outcome; (2) append an `intent` record with a new change identifier; (3) replace
  the store, which carries that identifier; (4) append the outcome, `applied`.
- **FR-062 (partial failure)**: If step 3 fails, append `not_applied`; the command
  fails and says nothing changed. If the process dies or step 4 fails, the next
  writer or the diagnostic command compares the intent with the store's last
  change identifier and records `applied` or `not_applied`, or `unknown` when it
  cannot be shown. An `intent` without an outcome is never presented as a grant.
  A truncated final line is tolerated and reported.
- **FR-063**: If the `intent` cannot be appended, a change that increases
  disclosure MUST NOT be made. A revocation or narrowing MUST proceed and report
  that it is unrecorded.
- **FR-064**: The documentation states that the log is not tamper-evident against
  the same user. It is kept until the user removes it.

### Command line

- **FR-070**: Commands: `install`, `approve`, `list`, `revoke`, `import`,
  `doctor`, `history`. `approve` resolves a name through the product API, refuses
  an ambiguous name, and shows source name, branch, commit, ingestion time, file
  count, withheld-file count, what changed since the previous approval,
  destination, capabilities and clients before FR-002.
- **FR-071**: `install` registers the adapter with Claude Code or Codex through
  that client's own configuration command, optionally restricted to aliases. The
  user edits no file.

### Installation, upgrades and platforms

- **FR-080**: The adapter MUST be installable and upgradable from a versioned
  release, without a Foundry source checkout. Deploying Foundry MUST NOT change
  the installed adapter.
- **FR-081**: An adapter that cannot read a newer store MUST deny (FR-012). A
  Foundry answer outside the adapter's contract stays `invalid_upstream`.
- **FR-082**: No platform-specific behaviour outside one module for paths, locking
  and permissions. CI runs the adapter's tests on Linux and on Windows.
- **FR-083**: An upgrade never widens an approval. A release that changes the
  store schema MUST convert it explicitly, preserving every grant exactly,
  atomically and with an audit record, and keep the previous file.

### Compatibility, preservation and migration

- **FR-090**: `--approval FILE` and `FOUNDRY_MCP_APPROVAL` keep today's behaviour:
  same parsing (unknown fields ignored), one entry read at start, the same codes,
  revocation by restart, and `structural_metadata_approved` meaning `structure`.
  Classification applies to it too.
- **FR-091**: `import FILE` creates a store entry after FR-002 and leaves the file
  unchanged. Supplying both a legacy file and a store is an error.
- **FR-092**: Removing legacy support needs a later decision.
- **FR-093**: Unchanged by this spec: evidence contracts and envelopes,
  generation checks, cursor bindings, provenance, graph limitations, resource
  budgets, input validation, the one trusted origin, and denial before any
  request (specs 027 and 028).

### Activation

Acceptance of this spec and of ADR-063 records the decision. The amendments to
specs 027 and 028 and to ADR-061's behaviour take effect only when the complete
Phase 0 release ships. Until then the pilot behaves and is documented as today.

## Success Criteria

Baseline for adding one repository on 2026-12-25: two configuration files, eight
record fields, three identifiers, one new client session.

| # | Criterion |
|---|---|
| SC-U1 | Installed adapter to first source read: at most 2 commands, 0 identifiers typed or pasted, 0 files edited |
| SC-U2 | Adding a repository: 1 command and 1 confirmation, under 30 seconds of user time, 0 restarts |
| SC-U3 | One session reads three approved repositories in the order A, B, C, A: 0 user actions, 0 restarts, 0 results with another repository's pin |
| SC-U4 | Renewal after re-ingestion: 1 command and 1 confirmation showing old and new commit, 0 restarts |
| SC-U5 | A call whose final check (FR-025) follows the return of `revoke` is refused, with the server running |
| SC-U6 | Every row of FR-050 is reachable in a test and names its next step |
| SC-U7 | Configuring Claude Code and Codex: 1 command each, 0 files edited by hand; each lists nine tools, shown without a model call |
| SC-U8 | A compatible Foundry redeployment (same origin, no re-ingestion, adapter contract tests pass against its product API): 0 user actions, every approval still works, installed adapter unchanged |
| SC-U9 | An adapter upgrade, and a return to the previous version: 1 command each, 0 re-approvals, grants unchanged; a release adding a capability class refuses only that class until granted |
| SC-S1 | No tool call changes the store or the audit log |
| SC-S2 | No tool output names a repository outside effective scope, beyond FR-052 |
| SC-S3 | No test obtains evidence from an unapproved generation, including during a concurrent renewal or revocation |
| SC-S4 | Every invalid-store case denies all |
| SC-S5 | The existing spec 027 and 028 tests pass in legacy mode, changed only where they assert the tool list or count, or (at 0c) the refusal to start with no approval at all, which User Story 1 replaces |
| SC-S6 | Killing a writer at any step leaves a valid store, old or new, and an audit log that does not present an unapplied change as a grant |
| SC-S7 | With a registration restricted to one of two approved aliases, every tool treats the other as never approved |
| SC-S8 | No existing entry's client binding widens without its FR-046 confirmation or an explicit `--client`; a renewal after a second client is installed leaves the binding unchanged |

## Evaluation Evidence

**Evaluation Required**: No. No retrieval, ranking or generation behaviour
changes (Constitution III). Principle VIII applies in full.

## Rulings applied

| Ruling | Effect |
|---|---|
| OD1 interactive confirmation; no operating-system authentication | FR-002, FR-004 |
| OD2 no network exposure; SSH tunnel assessed separately | [plan.md](plan.md), Windows connectivity |
| OD3 legacy compatibility; warn on unknown fields; strict new store | FR-012, FR-053, FR-090 |
| OD4 client binding, never presented as authentication | FR-044, FR-046 |

## Governing References

- ADR-061 and ADR-063; ADR-059.
- Specs 027 (FR-013, FR-016, FR-018, FR-026, FR-027, FR-029) and 028 (FR-080).
- Access review: `DOCS/notes/20261124-product-api-access-enforcement-review.md`.
- Rationale and alternatives:
  `DOCS/proposals/2026-12-25-mcp-approval-lifecycle.md`.

**Known conflicts**: spec 027 FR-016 requires the adapter to refuse to start
without a complete record; User Story 1 here starts and denies (legacy mode keeps
FR-016). Spec 027 FR-018 forbids enumeration; FR-040 permits it for entries in
effective scope (ruling D2). Both take effect only at activation.

## Assumptions

- One local user. Shared or remote operation needs a separate decision (ADR-061).
- The product API's repository list and readiness routes give what `approve`
  shows, except the withheld-file count, which comes from orientation gaps. No
  Foundry change is expected in Phase 0; planning verifies this.
