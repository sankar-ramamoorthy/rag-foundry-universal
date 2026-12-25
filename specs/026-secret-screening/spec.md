# Feature Specification: Secret Screening on Every Ingestion Path

**Feature Branch**: `docs/548-secret-screening-spec`

**Created**: 2026-12-21

**Status**: Draft, awaiting owner acceptance. Revised 2026-12-25 (screening
record and repository URLs: User Story 4, FR-014 to FR-016, SC-006, SC-007).

**Tracking Issue**: #548

**Roadmap Context**: Phase 6 (Repository, document, and coding-agent intelligence)

**Input**: User description: "Secrets and passwords must not be stored or read. Screen content before it is persisted on every ingestion path: repository code, repository Markdown, and uploaded documents, on full and incremental ingestion. Withhold the whole file when a likely credential is found; redaction is a later issue. Never report the value."

## Problem

Spec 025 screens configuration files. Everything else is still stored as
written: source code, repository Markdown, and uploaded documents. A password or
key in any of them is saved in the database, embedded, returned by Ask, readable
through the source reader (code and Markdown), and sent to whichever model
provider an investigation uses.

Incremental ingestion makes this worse. Unchanged files reuse the chunks and
vectors of an earlier generation. A file that held a credential before
screening existed would keep its stored vectors even after screening ships.

## Scenarios & Testing

### User Story 1 - Keep credentials out of code and Markdown (Priority: P1)

A repository file holding a credential is not stored in any form.

**Why this priority**: the owner's rule: secrets and passwords cannot be stored
or read. Code and Markdown are the largest stores of text.

**Independent Test**: ingest a repository with planted test credentials of each
class in a Python file, a TypeScript file and a Markdown file; search every
table, vector, response and log for the planted values.

**Acceptance Scenarios**:

1. **Given** a source file with a literal credential, **When** the repository is
   ingested, **Then** the credential is stored nowhere and no text, symbol,
   signature or chunk from that file is stored.
2. **Given** that file, **When** it is listed or read, **Then** the response says
   it was withheld because a likely credential was found, without the value.
3. **Given** code that only names a secret, such as reading a password from an
   environment variable or a setting, **When** it is ingested, **Then** it is
   stored normally.
4. **Given** a Markdown file with a credential in an example, **When** it is
   ingested, **Then** the whole file is withheld.
5. **Given** a file that was ingested earlier and is unchanged, **When** the
   repository is ingested again after this change, **Then** it is screened
   like any other file, and a credential it holds is not carried forward.

### User Story 2 - Keep credentials out of uploaded documents (Priority: P1)

An uploaded document whose text holds a credential is refused.

**Why this priority**: same rule, second ingestion path.

**Independent Test**: upload a text file, a PDF and a Word document, each with a
planted credential; search every store, response and log.

**Acceptance Scenarios**:

1. **Given** an uploaded document whose extracted text holds a credential,
   **When** it is ingested, **Then** nothing from it is stored and its ingestion
   ends as failed with the reason `credential_detected`, without the value.
2. **Given** a scanned document read by OCR, **When** the recognised text holds
   a credential, **Then** it is refused the same way.
3. **Given** a document with no credential, **When** it is ingested, **Then** it
   is stored as today.

### User Story 3 - Know what was withheld and what screening cannot do (Priority: P2)

An owner can see which files were withheld and why, and what screening does not
catch.

**Why this priority**: withholding a file hides code from investigations. The
owner must be able to see it and decide what to do.

**Independent Test**: ingest a repository where three files are withheld; read
the generation's gap report and the documentation.

**Acceptance Scenarios**:

1. **Given** a generation with withheld files, **When** its structural summary is
   read, **Then** each is listed with its path and reason, never a value.
2. **Given** the documentation, **When** an owner reads it, **Then** it states
   what is detected, what is not, and what to do after a miss.

### User Story 4 - Know that a generation was screened (Priority: P2)

A later decision about approvals can rest on recorded evidence, not on the date
of a deployment (owner ruling D5 of 2026-12-25, #604).

**Acceptance Scenarios**:

1. **Given** a generation ingested with screening, **When** its record is read,
   **Then** it names the screening version that covered every path it used.
2. **Given** a generation ingested before screening, or one for which screening
   did not complete, **Then** it is reported as not screened, never as screened.

### Edge Cases

- A withheld source file contributes no symbols. Calls to it from other files
  stay unresolved, and the generation reports it as a gap.
- A test file with a made-up password is indistinguishable from a real
  credential and is withheld.
- A placeholder such as `changeme` or `<your-password>` is treated as a
  credential, as in spec 025.
- A password read from an environment variable, a setting or a prompt, or
  compared against a name, is not a credential.
- A file that cannot be screened is withheld, not stored.
- Parser and extractor error messages can quote file content. They MUST NOT
  reach a stored record, response or log.
- Binary and non-UTF-8 files are skipped as today.
- An uploaded document that cannot be converted to text is refused as today.
- Data stored before this change is not cleaned up. It stays until the
  repository is ingested again.
- Text read by an investigation goes to its model provider. A credential that
  screening misses can reach it.

## Non-Goals

- Removing or relaxing per-generation MCP approval. That needs this spec released
  and verified, and a separate architectural decision that also covers changed
  ingestion behaviour and disclosure risk (ADR-063, proposed in #604).
  Screening passing does not show that content is safe to disclose.
- Redaction of values. A later issue; this spec withholds whole files.
- An allow-list for known false positives. A later issue.
- Cleanup of data already stored (owner decision, 2026-12-21).
- Screening the questions users type, model answers, or text outside ingestion.
- High-entropy string detection as a rule on its own.
- Changes to the investigation service or the model providers.
- Configuration files, which spec 025 already screens. They gain nothing here
  except sharing the rules.

## Governing References

- Constitution: `.specify/memory/constitution.md`
- ADRs: ADR-030 (repository scoping), ADR-031 (canonical identity), ADR-038
  (pipeline construction), ADR-039 and ADR-040 (embedding unit), ADR-041
  (persisted text), ADR-042 (codebase vs document ownership)
- Contracts: `DOCS/architecture/source-navigation-api.md`
- Related specs: 025 (configuration files and the first screening rules)
- Tracking issues: #548; related #547, #430

**Known conflicts**: ADR-041 persists text directly on the node. Screening runs
before that write, so no change to where text is kept. Whether the reuse
decision (ADR-039) needs a new version identifier is a planning question. The
repository identifier is derived from the source address, so removing a
credential from it could change the identity of an existing repository; planning
must settle that without breaking canonical identity (ADR-031).

## Requirements

### Functional Requirements

Screening:

- **FR-001**: Every file's text MUST be screened before any of it, or anything
  derived from it, is stored. This covers repository source files in every
  supported language, repository Markdown, and the extracted text of uploaded
  documents including converted and OCR text.
- **FR-002**: Screening MUST run on every ingestion: first, repeated,
  incremental and forced full.
- **FR-003**: Reused material MUST NOT bypass screening. A file unchanged since
  an earlier generation MUST be screened under the current rules, and
  chunks or vectors reused from a generation that was not screened MUST NOT be
  carried forward.
- **FR-004**: Screening MUST detect at least: private key blocks; recognised key
  and token formats; credentials inside URLs and connection strings; literal
  values given to a name meaning password, secret, token or API key, including
  assignments, keyword arguments, dictionary entries and command-line
  arguments. An empty value, or a value read from an environment variable, a
  setting or another variable, is not a credential.
- **FR-005**: The rules MUST be the same as spec 025's, extended for code and
  prose, so one file is judged the same way on every path.
- **FR-006**: A file that cannot be screened MUST be withheld.

Action:

- **FR-007**: When a likely credential is found, nothing from the file MUST be
  stored: no text, chunk, vector, summary, symbol, signature, relationship, or
  structural fact. There is no partial redaction.
- **FR-008**: A withheld source or Markdown file MUST NOT be parsed or
  extracted.
- **FR-009**: A withheld uploaded document MUST end as a failed ingestion with
  the reason `credential_detected`.

Reporting:

- **FR-010**: A credential value MUST NOT appear in any stored record, API
  response, report or log, including error messages from parsers, extractors,
  converters and OCR.
- **FR-011**: Each withheld repository file MUST be reported in the
  generation's gap report with its path and a reason, and listing or reading it
  MUST give that reason, as spec 025 does for configuration.
- **FR-012**: Documentation MUST state what screening detects, that it cannot
  find every credential, that test fixtures and placeholders are withheld, and
  how to remove stored text after a miss.

Record and source addresses:

- **FR-014**: Each repository generation MUST record the screening version that
  covered all of its stored material, including reused material. Absence of the
  record means not screened.
- **FR-015**: The record MUST be readable through a supported read-only route.
  This spec gives it no effect on any approval or eligibility.
- **FR-016**: A credential embedded in a repository source address MUST NOT be
  stored or logged, including in failure messages. Today the address is logged
  and saved with the ingestion record as given.

Release:

- **FR-013**: Screening of all three paths, the reuse rule and the reporting
  MUST be released together.

### Key Entities

- **Withheld file**: a repository file whose text is not stored because a
  likely credential was found, with a reason and no value.
- **Refused document**: an uploaded document whose ingestion failed for the same
  reason.
- **Screening version**: an identifier of the rules in force, recorded with each
  generation so that reuse can tell screened material from unscreened.

## Success Criteria

### Measurable Outcomes

- **SC-001**: No planted test credential, of any class in FR-004, appears in any
  database row, vector, API response or log after a first ingestion and after an
  incremental ingestion, for a source file, a Markdown file and an uploaded
  document.
- **SC-002**: After deployment, an incremental ingestion of a repository that
  was first ingested before this change stores no chunk or vector from a file
  that holds a credential.
- **SC-003**: Code that only names a secret is stored, with the same symbols
  and relationships as before this change.
- **SC-004**: Every withheld file in the test repositories is inspected and
  classed as a real credential, a test fixture or placeholder, or a false
  positive. If more than 5 percent of code files in either repository are
  withheld, the owner decides before this spec is considered met.
- **SC-005**: Ingestion of a repository with withheld files completes, and an
  uploaded document refused for a credential leaves no partial records.

- **SC-006**: Every generation created after release reports a screening
  version, and every earlier one reports not screened.
- **SC-007**: A planted credential in a repository source address appears in no
  database row, API response or log, for a successful and a failed clone.

"Verified" for the purposes of D5 means SC-001 to SC-007 met on the released
version, with the evidence artifact below.

## Evaluation Evidence

**Evaluation Required**: Yes.

**Baseline**: the current ingestion, which screens configuration files only.

**Metrics**: planted credentials detected by class and path; files withheld by
class (real, fixture or placeholder, false positive); symbols and relationships
before and after on the test repositories.

**Decision Criteria**: all planted credentials detected; SC-003 and SC-004 met.

**Evidence Artifact**: a report under `DOCS/test_results/`, using test values
only.

## Assumptions

- Withholding the whole file loses that file's symbols and edges. This is
  accepted to keep the rule simple and safe, and redaction can follow.
- Test files with made-up credentials are withheld. SC-004 measures how much
  that costs before the owner accepts it.
- Existing repositories need a re-ingestion after deployment.
- Existing uploaded documents keep their stored text until the owner deletes
  them. There is no cleanup in this spec.
- The detection method belongs to the plan. The rules from spec 025 are the
  starting point.
