# Feature Specification: Readable Markdown and Citation Source Kinds

**Feature Branch**: `docs/430-markdown-source-read-spec`

**Created**: 2026-12-21

**Status**: Draft, awaiting owner review

**Tracking Issue**: #430

**Roadmap Context**: Phase 6 (Repository, document, and coding-agent intelligence)

**Input**: User description: "Make stored Markdown readable through the source read API with the same generation fence, digest and line convention as code, and label every citation Foundry returns as code or documentation so that a behaviour claim supported only by documentation is presented as documented rather than confirmed in code. Includes updating the ADR-055 source navigation supplement."

## Problem

Repository ingestion stores the text of Markdown files and Ask cites lines in
them, but the source reader serves code file types only. A cited README cannot
be opened, and an investigation that tries to read it gets `SOURCE_UNAVAILABLE`.

Opening Markdown has a cost. A quotation from a README can then be verified as
present, which does not make its statement about the code true. A reader needs
to see whether a citation points at code or at documentation.

## Scenarios & Testing

### User Story 1 - Open a Markdown file that Foundry cites or an investigation needs (Priority: P1)

A user selects a citation to a README or docs page and sees the cited lines. An
investigation reads the same file through the source reader.

**Why this priority**: it is the reported failure, in Ask and in Investigate.

**Independent Test**: on a repository ingested before this change, read a
Markdown file by path and compare the text, lines and digest with the source.

**Acceptance Scenarios**:

1. **Given** a ready generation with `README.md`, **When** the file is read by
   its path, **Then** the stored text is returned with its line range and digest.
2. **Given** an Ask citation with a line range in a Markdown file, **When** the
   user opens it, **Then** those lines are shown.
3. **Given** file discovery or Locate, **When** a Markdown file matches,
   **Then** it is reported as readable, with its total line count.
4. **Given** a generation other than the current one, **When** a Markdown file
   is read, **Then** the request is refused exactly as it is for a code file.

### User Story 2 - See whether a citation is code or documentation (Priority: P1)

Every citation says what kind of source it points at.

**Why this priority**: it ships with User Story 1. Making Markdown readable
without it would present documentation as if it were evidence about the code.

**Independent Test**: ask a question whose consulted passages include a code
file and a Markdown file, and check the kind on each citation.

**Acceptance Scenarios**:

1. **Given** an answer citing a source file and a Markdown file, **When** the
   citations are returned, **Then** one is marked code and the other
   documentation.
2. **Given** an answer whose consulted passages are all documentation, **When**
   it is shown, **Then** it says that the answer rests on documentation only.
3. **Given** a cited file whose kind cannot be determined, **When** the citation
   is returned, **Then** it is marked unclassified, not code.

### User Story 3 - Tell documented findings from code-backed findings (Priority: P1)

Each investigation finding shows the kind of evidence behind it.

**Why this priority**: an investigation states findings and marks them as
supported, so this is where documentation is most easily mistaken for code.

**Independent Test**: with a recorded investigation result holding one finding
of each kind, check the wording shown for each.

**Acceptance Scenarios**:

1. **Given** a finding whose evidence is all documentation, **When** it is
   shown, **Then** it reads as documented and not confirmed in code.
2. **Given** a finding that cites code, **When** it is shown, **Then** it says
   that it cites code, without saying the code confirms the statement.
3. **Given** a run with documentation-only findings, **When** its summary is
   shown, **Then** the summary says how many findings rest on documentation only.

### Edge Cases

- An empty Markdown file is a readable empty file.
- A large Markdown file is subject to the same line, size, scan and time limits
  as code, with the same errors.
- A heading section (`README.md#install`) is not a file path. Reading is by file
  path; section line ranges are not added here.
- Documents added through document upload (PDF, Word, a Markdown file uploaded
  on its own) stay unreadable. Their text is kept as search passages, not as a
  whole file. They share a stored type with repository Markdown and MUST NOT
  appear as readable empty files.
- `.mdx`, `.markdown`, `.rst` and `.txt` files store no text today and stay
  unreadable.
- Comments and docstrings inside a source file are part of a code citation.
  A code block inside a Markdown file is documentation.
- A finding with both code and documentation evidence is shown as citing both.
  Foundry does not detect whether they agree.

## Interpretation of the tracking issue

#430 asks that "a statement about behaviour supported only by documentation" be
presented as documented. Foundry cannot decide which statements are about
behaviour without asking a model, and this feature adds no model call. The rule
therefore applies to **every** finding whose evidence is documentation only.

## Non-Goals

- Reading documents added through document upload. This feature covers
  repository ingestion only (owner decision, 2026-12-21: documents come later).
- Configuration and manifest files (`pyproject.toml`, YAML, Dockerfiles): #547.
- Secret screening: #548. The owner decided on 2026-12-21 that it does not block
  this work.
- How the separate investigation service chooses or weighs its sources.
- Deciding whether a statement is true, or whether documentation matches code.
- Line ranges for Markdown sections or split passages (#412, #417).
- Definition listings or declaration inventories for Markdown.
- Changes to retrieval, ranking, chunking, embedding or prompts.

## Governing References

- Constitution: `.specify/memory/constitution.md`
- ADRs: `DOCS/adr/ADR-055-source-navigation-supplement.md` (amended with this
  spec), `ADR-055-node-text-read-endpoint.md`, ADR-031 (canonical identity),
  ADR-041 (stored artifact text), ADR-059 (product API)
- Contracts: `DOCS/architecture/source-navigation-api.md`, updated with the
  implementation
- Related specs: 012 (structured citations), 016 (product frontend), 023
  (Investigate)
- Tracking issue: #430

**Known conflicts**: the ADR-055 supplement limits readable source to code file
types. The amendment proposed with this spec changes that. Implementation MUST
NOT start before the owner accepts it.

## Requirements

### Functional Requirements

Reading Markdown:

- **FR-001**: A Markdown file stored by repository ingestion MUST be readable by
  its exact path, with the same generation fence, digest, line numbering, limits
  and errors as a code file.
- **FR-002**: File discovery and Locate MUST report such a file as readable and
  give its total line count where known. Locate MUST still say that definitions
  are not covered for Markdown.
- **FR-003**: No other file becomes readable. A file without stored text MUST
  NOT be presented as readable.
- **FR-004**: The declaration inventory for a Markdown file MUST still be
  reported as not produced for this file type.

Source kinds:

- **FR-005**: Every citation Foundry returns MUST carry a source kind: code,
  documentation or unclassified. This covers Ask through the product API and the
  existing query route, investigation evidence and recorded excerpts, and source
  reads.
- **FR-006**: Foundry MUST determine the kind from how the file was indexed,
  never from a model or from the investigation service. A kind that cannot be
  determined is unclassified.
- **FR-007**: The same file MUST get the same kind everywhere, including after
  the repository is indexed again.
- **FR-008**: Each investigation finding MUST show its evidence basis:
  documentation only, code, code and documentation, or unknown. Documentation
  only MUST read as documented, not confirmed in code. No basis may be worded as
  confirming the statement.
- **FR-009**: An investigation summary MUST NOT imply code support for a run that
  has documentation-only findings, and MUST say how many it has.
- **FR-010**: Ask MUST label each consulted passage, and MUST say when all of
  them are documentation. It MUST NOT claim which statement a passage supports.

Compatibility:

- **FR-011**: The new information MUST be added without changing the meaning of
  existing response fields, and the published product contract MUST be updated.
- **FR-012**: No re-ingestion, database migration or change to stored data is
  required.
- **FR-013**: Reading Markdown and showing source kinds MUST be released
  together.

### Key Entities

- **Source kind**: what a cited file is: code, documentation or unclassified.
- **Evidence basis**: the combined kinds of the evidence behind one finding.

## Success Criteria

### Measurable Outcomes

- **SC-001**: The source-range audit on a Mealie generation reports zero read
  errors and zero wrong ranges for Markdown samples.
- **SC-002**: Every citation returned by each surface in FR-005 carries a source
  kind.
- **SC-003**: No documentation-only finding is shown without saying that it is
  not confirmed in code.
- **SC-004**: No file other than repository-ingested Markdown becomes readable.
- **SC-005**: An already ingested repository gets the new behaviour without
  being ingested again.

## Evaluation Evidence

**Evaluation Required**: No. Foundry's retrieval, ranking and answer generation
do not change.

Investigation answers may change, because the service can now read Markdown.
This spec makes no claim that they improve. Observing that is a separate,
owner-run check that uses model calls.

## Assumptions

- Markdown text is already stored and already reaches Ask, so this adds a way to
  read it, not a new copy. Secrets in it are not screened until #548 is done.
- The investigation service reads through Foundry's source reader and accepts a
  Markdown file type from it. That is not verified in this repository and needs
  one live check after deployment.
- Deployment is operator-owned.
