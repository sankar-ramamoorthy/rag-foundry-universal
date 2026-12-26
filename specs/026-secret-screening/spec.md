# Feature Specification: Secret Screening on Every Ingestion Path

**Feature Branch**: `docs/548-secret-screening-spec`

**Created**: 2026-12-21

**Status**: Accepted by the owner 2026-12-25; detection context amended by owner
ruling the same day (FR-025). Implementation planning follows in `plan.md`.
Nothing is implemented, and no deployment is authorised.

**Tracking Issue**: #548 (related: #608 repository address credentials, #609 historical data remediation)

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
   **Then** it gives the policy and implementation versions, the completion
   status and the coverage counts.
2. **Given** a generation ingested before screening, **Then** it is reported as
   not screened.
3. **Given** screening that was interrupted or that failed, **Then** the
   generation is never served as ready and never reported as screened.

### Edge Cases

- A withheld source file contributes no symbols. Calls to it from other files
  stay unresolved, and the generation reports it as a gap.
- **Known limitation** (owner ruling D3, 2026-12-26): a withheld Compose file
  yields no service facts, so its services and the relationships derived from
  them (declarations, exposed endpoints, calls between services) are absent.
  Extracting sanitized facts needs its own specification and security review.
- A test file with a made-up password is indistinguishable from a real
  credential and is withheld.
- In code and prose, a generic placeholder recognisable by its form, such as
  `<your-password>`, `{{ password }}` or `********`, is not a credential. A value
  that would work as written, such as `changeme`, is one. Configuration files
  keep spec 025's judgement (FR-025).
- A password read from an environment variable, a setting or a prompt, or
  compared against a name, is not a credential.
- A file that cannot be screened is withheld, not stored.
- Parser and extractor error messages can quote file content. They MUST NOT
  reach a stored record, response or log.
- Binary and non-UTF-8 files are skipped as today.
- An uploaded document that cannot be converted to text is refused as today.
- Data stored before this change is not cleaned up by this spec. See #609 and
  the [remediation runbook](/DOCS/deployment/secret-remediation-runbook.md).
- Text read by an investigation goes to its model provider. A credential that
  screening misses can reach it.

## Non-Goals

- Removing or relaxing per-generation MCP approval. That needs this spec released
  and verified, and a separate architectural decision that also covers changed
  ingestion behaviour and disclosure risk (ADR-063, #604).
  Screening passing does not show that content is safe to disclose.
- Redaction of values. A later issue; this spec withholds whole files.
- An allow-list for known false positives. A later issue.
- Cleanup of data already stored (owner decision, 2026-12-21). It is tracked in
  #609 with a separate runbook.
- Phase 0 of the MCP approval work (spec 031), which is independent of this spec.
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
decision (ADR-039) needs a new version identifier is a planning question.

## Requirements

### Functional Requirements

Screening:

- **FR-001**: Every file's text MUST be screened before any of it, or anything
  derived from it, is stored or leaves the ingestion process. This covers
  repository source files in every supported language, repository Markdown, and
  the extracted text of uploaded documents including converted and OCR text.
- **FR-002**: Screening MUST run on every ingestion: first, repeated,
  incremental and forced full.
- **FR-003**: Reused material MUST NOT bypass screening (FR-019 to FR-022).
- **FR-004**: Screening MUST detect at least: private key blocks; recognised key
  and token formats; credentials inside URLs and connection strings; literal
  values given to a name meaning password, secret, token or API key, including
  assignments, keyword arguments, dictionary entries and command-line
  arguments. An empty value, or a value read from an environment variable, a
  setting or another variable, is not a credential.
- **FR-025**: In source code and prose, detection MUST use the context of a
  match (the name it is given to, the form of the value, the part of a URL it
  is) to tell a generic placeholder, an ordinary URL component and the name of a
  thing from a credential-bearing pattern. There MUST be no blanket exemption
  for a word such as `token` or `password`, or for URL paths. A private key, a
  recognised key or token format, a password in URL user information and a
  credential-bearing query parameter are credentials in every context. Where the
  context does not settle it, the value is a credential. Configuration files
  keep spec 025's judgement.
  *Amended 2026-12-26 (owner rulings D1 and D2):* in source code and prose, a
  route or file path, ordinary prose and an illustrative connection address are
  not credentials, and neither is an identifier that names an authentication
  mechanism, such as `LDAP` or `OIDC`. Research note R11 gives the forms.
  *Amended 2026-12-26 (#629 and owner ruling):* a cell of a table is judged by
  its column heading or the cell naming it, in prose and documents. A member of
  an enumeration named after itself, an interpolated query value and a value
  built from a letters-only prefix and a name are not credentials. Research note
  R12 gives the forms.
- **FR-005**: The rules MUST be the same as spec 025's, extended for code and
  prose, so one file is judged the same way on every path.
- **FR-006**: A file that cannot be screened MUST be withheld.

Where unscreened content may be:

- **FR-017**: Unscreened content, whole or in part, MUST NOT be sent to any other
  service or model, local or external: not to embedding, summarization,
  generation, vector storage, telemetry, tracing, error reporting or request
  capture. It MUST NOT be written to a log or a persistent store. Text extraction
  needed to obtain the text to screen (conversion, OCR) MUST run within the
  ingestion service and its own local processes, with no remote processing.
- **FR-018**: **Temporary workspaces** (the repository clone, the upload spool,
  conversion and OCR files, memory) necessarily hold unscreened content and are
  distinct from persistent ingestion storage. They MUST be private to the
  ingestion service, under a dedicated workspace root that is not backed up,
  indexed or served, and removed when a run ends, whether it succeeds, fails or
  is cancelled. Leftovers under that root MUST be removed when the service starts.
  A removal that fails MUST be recorded without content and retried, not left
  silently to the operating system. A repository clone, including its Git
  metadata, is such a workspace. A local source directory supplied by the owner
  is not one and MUST NOT be changed or deleted.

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
  find every credential, that made-up credentials in test fixtures and
  placeholders that would work as written are withheld, and
  how to remove stored text after a miss.

Content identity, versions and reuse:

- **FR-019**: A screening **policy version** (the rules) and **implementation
  version** (the code applying them) MUST be recorded. A change to either is a
  different screening.
- **FR-020**: A file's content identity MUST be a digest of the exact bytes that
  were screened, taken from the same read that is parsed and stored.
- **FR-021**: Text, chunks or vectors MAY be reused from an earlier generation
  only when all hold: the file passed screening in the current run under the
  current versions; its content identity is unchanged; the earlier generation is
  recorded as screened; and the existing reuse conditions hold. Otherwise they
  are derived again. A version change therefore needs no re-embedding of a file
  that passes again unchanged; nothing is carried from an unscreened generation.
- **FR-022**: For every stored derived artifact (text, chunk, vector, symbol,
  relationship, structural fact, summary) it MUST be possible to determine the
  content identity it came from and that this content passed screening in the
  generation that serves it. An incremental result MUST equal a clean rebuild
  (Constitution I), including the removal of everything from a newly withheld
  file.

Record:

- **FR-014**: Each repository generation, and each uploaded document ingestion,
  MUST carry a screening record: policy version, implementation version,
  completion status, and coverage counts (eligible inputs, screened, withheld by
  reason, not eligible by reason, reused). No record means **not screened**.

  | Status | Meaning | May be served |
  |---|---|---|
  | `incomplete` | not every eligible input has a decision | no |
  | `failed` | the screening mechanism itself failed | no; nothing unscreened is kept |
  | `completed_with_exclusions` | every eligible input decided; one or more withheld, by detection or because it could not be screened | yes |
  | `completed_without_detections` | every eligible input screened, nothing withheld | yes |

  `completed_without_detections` means the rules found nothing, not that the
  content holds no secret. An uploaded document that is withheld records
  `completed_with_exclusions` and its ingestion fails (FR-009).
- **FR-015**: The record MUST be readable through a supported read-only route.
  This spec gives it no effect on any approval or eligibility.

Repository addresses (#608):

- **FR-016**: A credential embedded in a repository source address MUST NOT be
  stored, logged or returned by any API or user interface, including in failure
  messages. Today the address is saved with the ingestion record as given, logged
  at debug level, and returned by the ingestion service's repository list. Cloning
  may use the credential for the duration of the run only.
- **FR-023**: Repository identity MUST be derived from the address without
  authentication material: for HTTP(S), without user information and
  credential-bearing query parameters; for SSH forms, without a password, keeping
  the user name. Rotating a credential MUST NOT change identity.
- **FR-024**: The identifier of a repository whose address holds no credential
  MUST NOT change. One derived from a credential-bearing address is not silently
  re-keyed: it is identified and handled by remediation (#609).

Release:

- **FR-013**: Screening of all three paths, the reuse rule, the record and the
  reporting MUST be released together. Address handling (FR-016, FR-023,
  FR-024) closes an existing exposure (#608) and MAY be released ahead of them
  (amendment proposed 2026-12-25; in force when the owner merges it).

### Key Entities

- **Withheld file**: a repository file whose text is not stored because a
  likely credential was found, with a reason and no value.
- **Refused document**: an uploaded document whose ingestion failed for the same
  reason.
- **Screening record**: policy and implementation versions, completion status and
  coverage counts for one generation or document ingestion.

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
  positive. Withholding whole files, including fixtures and placeholders, is
  accepted. More than 5 percent of code files withheld in either repository
  triggers an owner review before this spec is considered met; 5 percent is a
  trigger, not an accepted false-positive rate.
- **SC-012**: A planted corpus of paired look-alikes, each non-credential case of
  FR-025 beside a credential in the same context, is classed correctly.
- **SC-005**: Ingestion of a repository with withheld files completes, and an
  uploaded document refused for a credential leaves no partial records.

- **SC-006**: Every generation created after release reports a screening
  version, and every earlier one reports not screened.
- **SC-007**: A planted credential in a repository source address appears in no
  database row, API response or log, for a successful and a failed clone.

- **SC-008**: In tests that record every input to parsers, extractors, graph
  construction, embedding, vector storage, other services and logging, **no
  content of a withheld file appears**. Each planted file also carries a unique
  non-secret marker, so leakage of any part is detected, not only of the secret.
  Searching stored data for planted credentials is not sufficient evidence.
- **SC-009**: Killing a run or making removal fail leaves no workspace after the
  next service start, or a recorded failure.
- **SC-010**: Changing the policy or implementation version, content, or screening
  outcome each produces the reuse decision of FR-021, and the incremental result
  equals a clean rebuild.
- **SC-011**: Two addresses differing only in credential give one repository
  identifier; identifiers of credential-free addresses are unchanged.

"Verified" for the purposes of D5 means every success criterion met on the
released version, with the evidence artifact below.

## Evaluation Evidence

**Evaluation Required**: Yes.

**Baseline**: the current ingestion, on the same pinned commits of this
repository and Mealie.

**Metrics**:

- planted credentials detected, by class and path;
- files withheld, by class (real, fixture or placeholder, false positive);
- **intelligence lost**: symbols and relationships (by type) removed, calls that
  become unresolved, files with no declarations;
- **investigation quality**: a set of representative questions, at least five per
  repository, including some whose evidence lies in or calls into withheld
  files, with expected evidence and a judging rule. Questions and rule are frozen
  before implementation (ADR-054). Compare which expected evidence is reachable
  in both arms; compare answers only if model runs are separately authorised.

**Decision Criteria**: all planted credentials detected; SC-003, SC-004 and
SC-008 met. The owner judges the intelligence and investigation losses; they are
reported even when no threshold is crossed.

**Evidence Artifact**: a report under `DOCS/test_results/`, using test values
only.

## Assumptions

- Withholding the whole file loses that file's symbols and edges. This is
  accepted to keep the rule simple and safe, and redaction can follow.
- Test files with made-up credentials are withheld. SC-004 measures how much
  that costs before the owner accepts it.
- Existing repositories need a re-ingestion after deployment.
- Existing uploaded documents keep their stored text until remediation (#609).
- No ADR change is expected. Screening precedes the write that ADR-041 governs;
  planning confirms whether the reuse record needs a note on ADR-039 or ADR-040.
- The detection method belongs to the plan. The rules from spec 025 are the
  starting point.
