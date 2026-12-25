# Feature Specification: Read-only MCP Pilot (MCP-1)

**Feature Branch**: `spec/571-mcp-pilot-tools`

**Created**: 2026-12-22

**Status**: Accepted by the owner on 2026-12-23 (revised 2026-12-22 for the architecture review)

**Tracking Issue**: #571 (parent tracking issue #570)

**Roadmap Context**: Phase 6 A (coding-agent integration), item AG1

**Input**: User description: "A single-user stdio MCP pilot exposing five read-only tools over the supported product API: open a repository, orient, find files, list a file's declarations, and read source lines. The first increment proves interoperability and faithful evidence delivery. No new Foundry endpoint, no model call, no Ask, no Investigate."

## Problem

External coding agents such as Claude Code and Codex cannot use Foundry's
repository intelligence today. Foundry's supported interface for them is the
product API (ADR-059), but nothing speaks the Model Context Protocol (MCP) over
it.

Three independent architecture assessments (the Windows Claude Code and the
Codex assessments of commit `0e86ce2`, and the Linux Claude Code assessment of
`bd069d0`, which differs from it only in evaluation documentation) agreed that a
first adapter should ship before the API is perfected, so that real use shapes
the later increments. This pilot is that first increment. It is deliberately
small: its purpose is to show that an agent can discover Foundry's tools, call
them, and receive evidence that is exactly what Foundry holds, tied to one
generation, with every limit stated and nothing quietly cut.

It is an interoperability and evidence-delivery pilot. It is not the AG1 value
gate: whether Foundry improves a coding agent is measured later (see Known
conflicts).

## Scenarios & Testing

### User Story 1 - An agent explores a repository and reads exact source (Priority: P1)

A coding agent, started by the operator in a local session, opens the configured
repository, orients itself, finds files with a glob, lists a file's
declarations, and reads exact lines, then cites a range.

**Why this priority**: it is the pilot's whole purpose. Without it nothing else
is observable.

**Independent Test**: against a synthetic repository fixture and a fake Foundry,
call the five tools in order from a test client and compare every returned field
and the text, line bounds and digest with the fixture.

**Acceptance Scenarios**:

1. **Given** an approved repository and approved generation, **When** the agent
   opens it, **Then** it receives the repository id, the approved generation id,
   a commit that may be absent, and whether that generation is still the one
   Foundry serves, and nothing about other repositories or generations.
2. **Given** an opened repository, **When** the agent orients, **Then** it
   receives counts, language and service hints, manifests, gaps and the list of
   fields that are heuristic, with the evidence limits Foundry reported.
3. **Given** nested sources such as `pkg/_transports/default.py`, **When** the
   agent finds files with a recursive glob, **Then** the nested files are listed
   with their original-case paths, whether each is readable, any reason it is
   not, and line counts.
4. **Given** a file path, **When** the agent lists its declarations, **Then** it
   receives each occurrence with its owner reference, nullable line numbers, and
   the coverage state and reason, so a partial or unavailable inventory is never
   read as an empty one.
5. **Given** a path and a range, **When** the agent reads source, **Then** it
   receives the exact unmodified text, the bounds actually returned, the source
   kind, the digests, the file's total lines when known, whether the file is
   complete and where to continue.
6. **Given** a read that stops at a page boundary, **When** the agent reads the
   next page and cites a range that spans both, **Then** both reads belong to one
   generation, and a direct re-read of the cited range (for example lines 494 to
   571) returns exactly those lines.

---

### User Story 2 - A change of generation stops the work (Priority: P1)

The repository is re-ingested while an agent is working, so the approved
generation is no longer the one Foundry serves.

**Why this priority**: a citation set mixing generations is wrong evidence that
looks right.

**Independent Test**: with a fake that turns the generation over between two
calls, check that the second call stops and that no result from the new
generation appears under the old pin.

**Acceptance Scenarios**:

1. **Given** an opened repository, **When** Foundry reports that the approved
   generation is no longer current, **Then** the call stops with a stale outcome,
   and no data is returned. The outcome does not name a generation the operator
   has not approved.
2. **Given** a stale outcome, **When** the agent continues, **Then** it cannot:
   the adapter never switches to a newer generation. Use of a new generation
   needs the operator to review it and renew the approval, then open again.
3. **Given** a page continuation, **When** it is used with a different
   repository, generation, glob or path, **Then** it is refused.

---

### User Story 3 - Only the approved repository, and nothing else, is reachable (Priority: P1)

The operator approves one repository at one generation, and the destination its
text may be sent to. Nothing else is reachable.

**Why this priority**: source text goes to whichever model provider the client
uses. The owner's rule is that secrets must not be stored or read, and code is
not yet screened for them (#548).

**Independent Test**: call every tool with an unapproved repository id, an
unapproved generation, a URL, a local path and a header; check refusal, that the
refusal does not reveal whether the target exists, and that the fake received no
request.

**Acceptance Scenarios**:

1. **Given** an approval record that lacks any required field, **When** the
   adapter starts, **Then** it refuses to serve and says what is missing.
2. **Given** a repository or a generation that is not approved, **When** any tool
   names it, **Then** it is denied before any evidence request is made, without
   saying whether it exists.
3. **Given** a file Foundry withholds (a credential, a secret file name or a
   symbolic link), **When** it is read, **Then** it stays withheld, with the
   reason Foundry gave, and nothing is read around it.
4. **Given** any request, **When** it carries a URL, a header, a file path or a
   redirect, **Then** none of them can redirect the adapter to another origin or
   to the local disk.

---

### User Story 4 - Results are bounded, never clipped (Priority: P2)

A result that is too large is refused with the limit, not shortened.

**Why this priority**: a silently shortened read looks like the whole file, which
is the failure the earlier Investigate run met with read boundaries.

**Independent Test**: serve a single very long line, a range whose text exceeds
the evidence budget, escaped Unicode, and a full page of rows, and check that
every case is returned whole or refused with the numbers.

**Acceptance Scenarios**:

1. **Given** a result that exceeds the evidence or total size budget, **When**
   it would be returned, **Then** the call returns the limit that applies and how
   to ask for less, and no part of the source and no row is dropped.
2. **Given** text with characters that need escaping, **When** it is returned,
   **Then** decoding it gives back the exact original text and the digest still
   matches.
3. **Given** an explicit read of an empty file, **When** Foundry reports an
   invalid range, **Then** that is reported as it is.

---

### User Story 5 - Failures are reported faithfully and safely (Priority: P2)

When Foundry or the client misbehaves, the agent is told the truth.

**Why this priority**: a wrong error teaches an agent the wrong recovery, and
withheld content can look like an outage.

**Independent Test**: drive each upstream error code, malformed bodies, wrong
digests and a slow upstream through the fake, and cancel a call.

**Acceptance Scenarios**:

1. **Given** a product error, **When** it is returned, **Then** its code and the
   safe recovery hint are kept, and framework validation and transport errors
   are told apart from it.
2. **Given** a malformed upstream body, an identifier or path that does not match
   the request, or text whose digest does not match, **When** it arrives,
   **Then** it is rejected as invalid upstream data, not passed on.
3. **Given** a slow upstream or a cancelled call, **When** the limit is reached
   or the client cancels, **Then** the call ends and nothing is retried.
4. **Given** any call, **When** the process logs, **Then** no path, source text,
   secret or cursor appears, and the protocol channel carries only protocol
   messages.

---

### User Story 6 - The pilot proves it works with both target clients (Priority: P2)

The operator can see that Claude Code and Codex each discovered the tools and
called them.

**Why this priority**: interoperability is the pilot's claim.

**Independent Test**: for each client, record the exact version, the setup
steps, the tool discovery output and one call to each tool.

**Acceptance Scenarios**:

1. **Given** a client that was exercised, **When** the completion report is
   written, **Then** it states the client, its version, what was called and the
   outcome.
2. **Given** a client that could not be exercised, **When** the report is written,
   **Then** it says so plainly and does not claim compatibility.

## Edge Cases

- A file whose name differs only by case from another; both are listed and each
  is read by its exact stored path.
- Two files with the same name in different folders.
- A declaration whose owner is on another page.
- A file with no declaration inventory, or in an unsupported language.
- A repository that has no ready generation.
- A cursor from a previous session.
- A range that begins inside one read page and ends in the next, compared with
  a range that skips a line between pages.
- A path that is absolute, contains a drive, a dot segment, a backslash or a
  NUL character.
- An upstream that returns more than the adapter asked for.

## Non-Goals

- Symbol discovery, direct relationship navigation, trace and impact (MCP-2),
  and evidence retrieval and text search (MCP-3). The names under discussion
  (`find_symbols`, `get_relationships`, `trace_symbol`, `assess_impact`,
  `retrieve_evidence`, `search_text`) are proposals pending contract design and
  are not part of this spec.
- Ask, Investigate, model and settings routes, ingestion, deletion, gateway
  controls, repository enumeration, raw HTTP and local file access.
- Any new Foundry endpoint or contract change.
- Remote, shared or multi-user deployment, and any authentication scheme.
- Running the Investigate baseline, running any matched with/without comparison
  (the protocol is defined here; execution is MCP-4), any hosted-provider
  transmission or any cost. Each needs separate authorization.
- Screening of code for secrets (#548).

## Governing References

- Constitution: `.specify/memory/constitution.md` (Principles VI, VII, VIII).
- ADRs: ADR-059 (the product API is the supported interface), ADR-055 supplement
  and the source navigation contract (reads, limits and error vocabulary),
  ADR-054 (evaluation isolation), ADR-053 (source authority and provenance), and
  the draft ADR-061 (MCP adapter architecture and evidence boundary), which
  holds the durable decisions this spec relies on.
- Contract: `frontend/openapi/product.openapi.json`, product API 0.11.0.
- Roadmap: `DOCS/audit/07-Roadmap.md`, Phase 6 A, AG1.
- Notes: `DOCS/notes/2026-12-12-mcp-strategic-discussion.md`; the access review
  `DOCS/notes/20261124-product-api-access-enforcement-review.md`.
- Design input: the Codex MCP pilot design handoff and the three architecture
  assessments summarised in `DOCS/proposals/2026-12-22-mcp-architecture-assessments.md`
  (both proposals), and the Codex architecture review of this spec of 2026-12-22.
- Evaluation: `specs/027-mcp-pilot-tools/evaluation-protocol.md`.
- Tracking issues: #571, #570.

**Known conflicts**:

1. **Roadmap AG1 checklist.** It says the agent A/B experiment must be defined
   before the AG1 integration is built. It is defined before implementation, in
   `evaluation-protocol.md`. Its experimental design (section 7A) is frozen before
   implementation begins; its execution readiness (section 7B: sealed truth, final
   client versions, disclosure approval, spending) is completed before the
   evaluation runs and does not block building. It is executed later, as MCP-4,
   with the owner's separate approval. This pilot claims no benefit to an agent.
2. **Roadmap AG1 tool names.** The roadmap lists illustrative names such as a
   symbol finder, an execution tracer and an impact analyser and says they are not
   promised APIs. This is not a conflict: they are planned for MCP-2, after the
   pilot.
3. **ADR-059 and access.** The product API has no caller authentication and the
   access review accepted a single local user. A local process for one operator is
   within that decision; this spec does not extend it.

## Requirements

### Functional Requirements

**Tools and contracts**

- **FR-001**: The pilot MUST offer exactly five tools: open a repository,
  orient, find files, list declarations, and read source.
- **FR-002**: Every tool MUST read through the supported product API only, and
  every upstream call MUST be a read.
- **FR-003**: Opening MUST take an optional configured alias and no other input.
  It MUST return the approved repository id, the approved generation id, the
  commit (which may be absent) and whether the approved generation is still the
  one Foundry serves. It MAY ask Foundry for readiness to establish that.
- **FR-004**: Every other tool MUST require the repository id and the generation
  id explicitly, and MUST read at that generation only.
- **FR-005**: Orient MUST return counts, language and service hints, manifests,
  gaps and the list of heuristic fields, with Foundry's evidence limits.
- **FR-006**: Find files MUST take an explicit glob, a limit that defaults to 20
  and never exceeds 50, and an opaque cursor. Its results MUST keep each path's
  original case and MUST show availability, any reason a file is unavailable,
  line counts when known, and the next cursor.
- **FR-007**: The description of find files MUST state that `*` matches within
  one path component and that `**` is recursive only as a complete component,
  and MUST state that it finds files, not symbols.
- **FR-008**: List declarations MUST take an exact path, a limit that defaults
  to 20 and never exceeds 64, and a cursor. Its results MUST keep occurrences,
  owner references, nullable line numbers, coverage, reason, scope and the next
  cursor, and MUST NOT present partial or unavailable coverage as verified empty.
- **FR-009**: Read source MUST take an exact path, a one-based start that
  defaults to 1 and an inclusive end that defaults to the start plus 79 and
  never exceeds 200 lines from the start. Both bounds MUST be sent explicitly.
- **FR-010**: Read source MUST return the exact unmodified text, the bounds
  actually returned, the representation, the source kind, both digests when
  present, the total lines when known, whether the file is complete and where to
  continue.
- **FR-011**: Every result MUST keep Foundry's evidence envelope wherever the
  upstream result carries one, and every nullable field as Foundry returned it.
  The readiness result carries no envelope, and the adapter MUST NOT invent one.
  Every result MUST distinguish source text, declared
  configuration and documentation by the source kind, and MUST make no claim of
  its own.
- **FR-012**: Results MUST be structured and also carry a text form that a client
  without structured support can read.

**Generation and continuation**

- **FR-013**: The adapter MUST NOT move to a newer generation by itself. A stale
  outcome MUST stop the call and MUST require the operator to renew the approval
  before a new open. It MAY report the current generation only when it is
  available and authorized for disclosure, and MUST NOT expose an unapproved
  generation identifier, including either of the two ways Foundry's own errors
  carry one (the current generation, and the generation a mismatch was found at).
- **FR-014**: A result set used for citation MUST NOT mix generations.
- **FR-015**: A continuation MUST be bound to the repository, generation and
  filters it was issued for, and MUST be refused for any other.

**Scope, approval and disclosure**

- **FR-016**: The operator MUST record an approval, outside the repository, with
  the repository alias, the repository identifier, the generation identifier, the
  source commit when available, the approved disclosure destination, the time of
  approval and the trusted Foundry origin. The adapter MUST refuse to serve
  without every required field. A new ingestion needs a renewed approval even if
  its source commit is unchanged, because ingestion and screening behaviour can
  change.
- **FR-017**: The adapter MUST contact one fixed, trusted origin, MUST NOT follow
  redirects, and MUST NOT accept a client-supplied URL, header or origin.
- **FR-018**: An unapproved repository or generation MUST be denied before any
  evidence request is made, without revealing whether it exists. No tool MAY
  enumerate repositories.
- **FR-019**: Content Foundry withholds MUST remain withheld, with the reason it
  gave, and the adapter MUST NOT read around it.
- **FR-020**: The adapter MUST NOT expose raw HTTP, local files, ingestion,
  deletion, gateway or settings controls, Ask, Investigate, or any call that
  causes a model or embedding request.
- **FR-021**: The adapter MUST remain independent of the ingestion service, the
  graph internals and the investigation gate.

**Accepted amendments, not yet in force (spec 031, #604)**

Accepted by the owner 2026-12-25. They take effect only when the complete
Phase 0 release of spec 031 ships; until then the text above is in force.

- **FR-001**: the pilot's five tools are unchanged. The adapter offered eight
  after spec 028 and offers nine after spec 031, which adds
  `list_approved_repositories`. This spec's recorded results stay as observed.
- **FR-013**: unchanged in rule. Renewal is spec 031 FR-002, without a restart,
  and never advances an existing evidence reference (FR-024).
- **FR-016**: the record becomes an entry in a per-user store (spec 031 FR-010 to
  FR-018). The adapter starts without approvals and denies. A file given by
  `--approval` keeps this requirement as written (spec 031 FR-090).
- **FR-018** is amended to read: "An unapproved repository or generation MUST be
  denied before any evidence request is made, without revealing whether it
  exists. A tool MAY list the repositories approved within the effective scope of
  the current adapter registration (spec 031 FR-040 to FR-045). No tool MAY
  name, count or confirm any other repository."
- **FR-026, FR-029**: unchanged. Added diagnostics use the permitted fields only
  and disclose no unapproved generation identifier, commit or repository
  information.
- **FR-027**: unchanged. Spec 031's bounded retry reads the local approval store
  only; no upstream evidence request is retried automatically.

**Validation**

- **FR-022**: The adapter MUST validate client inputs: identifiers, paths (no
  absolute or drive paths, dot segments, backslashes or NUL), glob, line bounds,
  limits and cursors.
- **FR-023**: The adapter MUST check that an upstream answer matches the request
  (repository, generation, path, envelope) and that the returned text matches its
  digest, and MUST reject an answer that does not as invalid upstream data.

**Size**

- **FR-024**: A result MUST be returned whole or refused. The pilot starts with an
  evidence budget of 24 KiB and a total budget of 64 KiB, both measured on the
  final serialized result as sent, in bytes of UTF-8, after escaping. The total is the
  size of the complete response message on the wire, so text nested inside it (the
  text form of the result) is counted as escaped there. The
  evidence size is that of the evidence-bearing payload (the source text for a
  read, the rows for a listing). The total size is that of the whole result: the
  structured content and every text content block counted together, so a
  duplicated text form counts in full. When either budget would be exceeded the
  call MUST return the limit that applies, the measured size and how to ask for
  less, and MUST NOT clip source or skip rows.
- **FR-025**: Escaped characters MUST round-trip: decoding a returned text gives
  the exact original and its digest.

**Errors and operation**

- **FR-026**: A failure MUST keep the product error code Foundry returned
  alongside the adapter's own recovery guidance, so neither replaces the other.
  Framework validation failures and transport failures MUST be reported as such.
  A withheld file that Foundry reports like an outage MUST NOT be described as
  one by the adapter.
- **FR-027**: The adapter MUST NOT retry automatically, MUST bound every request
  in time, and MUST honour client cancellation.
- **FR-028**: The protocol channel MUST carry only protocol messages. Logs MUST
  NOT contain paths, source text, secrets or cursors.

- **FR-029**: A failure MUST be built by the adapter from fields it has chosen to
  permit: its own message and recovery guidance, the product code, and a closed
  set of safe detail fields (the limit that applied and its value, and a reason
  from Foundry's closed set of withheld-file reasons). Every other upstream field,
  including any identifier of a generation, any path and any upstream message,
  MUST be dropped, whether or not it is currently known to be sensitive.

### Key Entities

- **Approval record**: what the operator allows: one repository at one
  generation, with its alias, the commit when available, the disclosure
  destination, the approval time and the trusted Foundry origin. It lives outside
  the repository, and a new generation needs a new record.
- **Opened pin**: the approved repository id and generation id, with the commit,
  as returned at open. Every later call carries it. (Named *pin* so that it is not
  confused with the declaration coverage `scope` that Foundry returns.)
- **Continuation**: an opaque marker bound to one pin and one set of filters.
- **Evidence result**: a tool's structured answer, with Foundry's envelope and
  nullable fields unchanged.
- **Tool failure**: a code, a message and a safe recovery hint, never source text.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Compatibility is claimed only for a client that was exercised. Each
  exercised client discovers all five tools and calls each once, and the report
  names the client, its version and the outcome. Compatibility with both Claude
  Code and Codex is claimed only when both were exercised.
- **SC-002**: In a recorded run, 100% of upstream requests are reads of the five
  routes, and zero reach any write, generation, embedding or provider route.
- **SC-003**: For every read in the test suite, the returned text's digest equals
  the digest recomputed from the text, and a direct re-read of lines 494 to 571
  returns exactly those 78 lines.
- **SC-004**: After a generation change in the fake, 0 results from the new
  generation are returned under the old pin.
- **SC-005**: In every oversize case (a very long line, a range over the evidence
  budget, a full page over the total budget), 0 results are shortened and 100%
  name the limit that applied.
- **SC-006**: Every case listed under Edge Cases and Scenarios has an automated
  test, and the full list passes in CI. This is the automated acceptance. Real
  client interoperability checks are separate, operator-authorized and reported
  separately.
- **SC-007**: A client that was not exercised remains an outstanding
  verification item in the completion report, and no compatibility with it is
  claimed.

## Evaluation Evidence

**Evaluation Required**: No for this pilot.

It changes no retrieval, ranking, chunking, embedding, prompt or generation
behaviour (Principles III and VIII). Its tests are conventional and contractual.
Evidence that the tools help an agent is a separate increment (MCP-4) and needs
the owner's approval and ADR-054 dataset isolation.

**Protocol**: the matched with/without comparison is defined in
`evaluation-protocol.md`, before implementation, and executed as MCP-4.

**Evidence Artifact**: a completion report with the client versions, setup,
commands, results, outstanding risks, the commit and the CI run.

## Assumptions

- The operator runs Foundry locally and starts the adapter on the same machine.
  Foundry's service ports bind to loopback by default.
- One approved repository at one approved generation is enough for the pilot.
  Approval is of the specific generation, because code is not yet screened for
  secrets (#548) and screening behaviour may change between ingestions.
- The first development repository is `encode/httpx` (development evidence under
  ADR-054), after a credential review of the exact checkout and an explicit
  disclosure approval. Automated tests use synthetic fixtures and a fake Foundry.
  Local and offline testing comes first. No hosted-model transmission is
  authorized by this spec.
- The disclosure destination is a statement the operator records. A local process
  cannot prevent a client from sending returned text to a hosted model, so the
  record is a safeguard for the operator's decision, not an enforcement.
- The budgets (24 KiB and 64 KiB) and the default sizes are starting values, to
  be revised from observed use.
- Claude Code and Codex can both be run in the operator's environment. If one
  cannot, it is reported as untested.
- The owner's architecture direction of 2026-12-22 fixes: a separate top-level
  package in this repository, Python 3.12, the official MCP Python SDK, local
  stdio launched by the client, independent dependency management, no added
  production service, and an ADR (draft ADR-061). The plan records the rest.
- The 64 KiB total includes any text form of the result. If the text form repeats
  the structured form, the usable payload is about half of the total; the plan
  decides the shape of the text form and measures it, and does not lower the
  24 KiB evidence budget.
- The Investigate baseline protocol (#565) and the parked secret screening (#548)
  are unaffected.
