# Feature Specification: Readable Configuration and Manifest Files

**Feature Branch**: `docs/547-config-source-read-spec`

**Created**: 2026-12-21

**Status**: Accepted by the owner on 2026-12-21

**Tracking Issue**: #547

**Roadmap Context**: Phase 6 (Repository, document, and coding-agent intelligence)

**Input**: User description: "At repository ingestion, store the exact text of an explicit allowlist of configuration and manifest files, serve it through the source read with the same generation fence, digest, line convention and limits as code, and label its citations as configuration. Read-only storage: not chunked, embedded or returned by Ask. Secrets and passwords must not be stored or read."

## Problem

An investigation cannot read `pyproject.toml`, a Dockerfile or a compose file.
These are among the first files needed to understand a repository. Ingestion
lists them but stores no text for them.

Configuration is also where credentials are written. Storing this text without
checking it would put passwords and keys in the database and in front of a
model.

## Scenarios & Testing

### User Story 1 - Read a configuration file (Priority: P1)

An investigation, or a person, reads a configuration or manifest file by its
path and gets its exact lines.

**Why this priority**: it is the reported failure.

**Independent Test**: ingest a repository holding a `pyproject.toml`, a
Dockerfile and a compose file with no credentials; read each by path and compare
text, lines and digest with the source.

**Acceptance Scenarios**:

1. **Given** a ready generation, **When** an allowed file is read by its path,
   **Then** its exact text is returned with line range and digest.
2. **Given** file discovery or Locate, **When** such a file matches, **Then** it
   is reported as readable, with its total line count.
3. **Given** a file that is not on the list, such as `.env`, **When** it is
   read, **Then** it is unavailable, and no text for it is stored.
4. **Given** a repository ingested before this change, **When** such a file is
   read, **Then** it is unavailable, never an empty file.
5. **Given** a configuration file, **When** a question is asked through Ask,
   **Then** none of its text is retrieved.

### User Story 2 - Keep credentials out (Priority: P1)

A file holding a password or key does not put it into Foundry.

**Why this priority**: the owner's rule. User Story 1 must not ship without it.

**Independent Test**: ingest a repository with planted test credentials in
allowed files; search every store, response and log for the planted values.

**Acceptance Scenarios**:

1. **Given** an allowed file containing a credential, **When** the repository is
   ingested, **Then** the credential value is stored nowhere.
2. **Given** that file, **When** it is read or listed, **Then** the response says
   it was withheld because a likely credential was found, without the value.
3. **Given** a compose file that takes a password from a variable, **When** it
   is ingested, **Then** it is stored and readable.
4. **Given** a file that was readable, **When** a credential is added and the
   repository is indexed again, **Then** its earlier text is no longer served.
5. **Given** a file whose name marks it as holding secrets, **When** the
   repository is ingested, **Then** the file is never opened.

### User Story 3 - See that evidence is configuration (Priority: P2)

A citation to such a file says it is configuration.

**Why this priority**: configuration says what is declared, not what the program
does when it runs.

**Independent Test**: with a recorded investigation result holding a finding
that cites only configuration, check the wording shown.

**Acceptance Scenarios**:

1. **Given** evidence from an allowed file, **When** it is shown, **Then** it is
   labelled configuration.
2. **Given** a finding with no code evidence, **When** it is shown, **Then** it
   reads as not confirmed in code and names what it rests on.
3. **Given** a finding citing code and configuration, **When** it is shown,
   **Then** it says it cites both.

### Edge Cases

- An empty allowed file is a readable empty file.
- A file over the per-file size limit, or not valid UTF-8 text, is skipped with
  a reason. The rest of the ingestion succeeds.
- A symbolic link is not read, whatever it points at.
- A name that only contains a credential word, such as `max_tokens`, or a
  dependency such as `tokenizers`, is not a credential.
- A default inside a variable reference, such as `${DB_PASSWORD:-hunter2}`, is a
  literal credential.
- Development defaults and placeholders cannot be told from real credentials
  and count as credentials.
- Files and directories whose names start with a dot, including CI workflows
  under `.github/`, are not read, as today.
- Text read by an investigation is sent to the model that investigation uses. A
  credential that screening misses can reach that provider.

## Non-Goals

- Screening code, Markdown or uploaded documents: #548.
- Cleanup of data already stored (owner decision, 2026-12-21).
- Searching configuration through Ask.
- Parsing dependencies or settings out of these files.
- File types beyond FR-001, such as `.env`, `.ini`, `go.mod` or Gradle files.
- Code files whose names suggest secrets, such as `secrets.py`. They are often
  code that handles secrets; screening them is #548.
- Changes to the existing repository summary of compose services. It is covered
  by #548.
- A way for an owner to allow a flagged value: #548.

## Governing References

- Constitution: `.specify/memory/constitution.md`
- ADRs: `DOCS/adr/ADR-055-source-navigation-supplement.md` (amended with this
  spec), ADR-030, ADR-031, ADR-039, ADR-041, ADR-059
- Contracts: `DOCS/architecture/source-navigation-api.md`
- Related specs: 024 (source kinds), 023 (Investigate)
- Tracking issues: #547; related #548

**Known conflicts**: ADR-055's supplement says configuration and manifest files
fail closed. Its amendment for this spec changes that and needs the owner's
acceptance before code. ADR-039 makes the artifact the embedding unit; this spec
stores artifacts that are deliberately not embedded.

## Requirements

### Functional Requirements

Storing and reading:

- **FR-001**: Repository ingestion MUST store the exact decoded text of files
  named `pyproject.toml`, `package.json`, `Cargo.toml`, `pom.xml`,
  `requirements*.txt`, Dockerfiles, and `*.yml` or `*.yaml`. No other
  non-code, non-Markdown file gains stored text.
- **FR-002**: A stored file MUST be readable by its exact path with the same
  generation fence, digest, line numbering, limits and errors as a code file. No
  conversion may change its lines.
- **FR-003**: File discovery and Locate MUST report availability correctly. A
  file without stored text MUST NOT appear as a readable empty file.
- **FR-004**: Stored configuration text MUST NOT be chunked, embedded,
  summarised or returned by Ask retrieval.
- **FR-005**: A file that is too large, not text, or a symbolic link MUST be
  skipped with a reason, without failing the ingestion.
- **FR-006**: No declaration inventory is produced for these files.

Credentials:

- **FR-007**: Every file MUST be screened before any of its text is stored, on
  every ingestion, including re-ingestion.
- **FR-008**: Screening MUST detect at least: private key blocks; recognised key
  and token formats; credentials inside URLs and connection strings; and literal
  values given to a name meaning password, secret, token or API key. An empty
  value or a plain reference to a variable defined elsewhere is not a
  credential.
- **FR-009**: When a likely credential is found, none of the file's text MUST be
  stored. There is no partial redaction.
- **FR-010**: A file known by name to hold secrets MUST NOT be opened: `.env`,
  `.env.*` and `*.env`; private key, certificate store and keystore files
  (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, `id_rsa`,
  `id_dsa`, `id_ecdsa`, `id_ed25519`); and any non-code, non-Markdown file whose
  name contains `secret` or `credential`; and YAML inside a directory named
  `secrets` or `credentials` (added at planning). A Kubernetes `Secret` manifest
  can only be recognised from its content and MUST be withheld.
- **FR-011**: A credential value MUST NOT appear in any stored record, API
  response, report or log produced by this feature.
- **FR-012**: Each withheld or skipped file MUST be reported with its path and
  reason, and reading it MUST give that reason.
- **FR-013**: Documentation MUST state what screening detects, that it cannot
  find every credential, and how to remove stored text after a miss.

Labels and release:

- **FR-014**: Citations to these files MUST carry the source kind
  configuration, everywhere spec 024 requires a kind.
- **FR-015**: A finding with no code evidence MUST read as not confirmed in code.
- **FR-016**: Storing, screening, reading and labelling MUST be released
  together.

### Key Entities

- **Configuration file**: an allowed file, stored for reading only.
- **Withheld file**: an allowed file whose text is not stored because of a likely
  credential, with a reason and no value.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Every allowed file with no credential in the test repository reads
  back with identical text and line count.
- **SC-002**: No planted test credential appears in any database row, vector,
  API response or log, after a first and a repeat ingestion.
- **SC-003**: No `pyproject.toml`, `package.json` or Dockerfile in this
  repository or the Mealie test repository is withheld without holding a real
  literal credential.
- **SC-004**: Ask retrieval returns zero passages from configuration files.
- **SC-005**: Ingestion of a repository with an oversized or unreadable
  configuration file completes.

## Evaluation Evidence

**Evaluation Required**: Yes, for screening.

**Baseline**: no screening exists.

**Metrics**: planted credentials detected, by class; files withheld without a
real literal credential.

**Decision Criteria**: all planted credentials detected; SC-003 met.

**Evidence Artifact**: a report under `DOCS/test_results/`, using test values
only.

## Assumptions

- Existing repositories need a re-ingestion to gain readable configuration.
- The per-file size limit is the one ingestion already applies to stored
  artifacts.
- The separate investigation service accepts a new source kind value. This
  cannot be checked from this repository and is verified after deployment.
- The choice of detection method or library belongs to the plan.
