# Research and decisions: secret screening (#548)

Findings are from reading the code on `main` at `a3ca9bf`.

## R1. Where screening happens

- **Finding**: repository files are read independently by the graph builder
  (twice per file), the structural inventory, the Compose snapshot, service
  topology and crate discovery.
- **Decision**: one screening pass that builds a private screened copy; all
  consumers read the copy.
- **Rationale**: withheld content cannot reach a consumer, including one added
  later; one read gives the content identity (FR-020); a local source directory
  is never modified (FR-018).
- **Rejected**: screening inside each reader (easy to miss one, and SC-008 then
  holds by discipline only); deleting withheld files from the clone (cannot be
  done for a local source directory); an in-memory virtual filesystem (every
  reader would have to change).

## R2. Detection method

- **Finding**: spec 025 has bounded-repetition patterns for private keys, token
  formats, URL passwords and named values. Its value rule treats any non-empty
  right-hand side as a value, which in source code includes `get_password()`.
- **Decision**: one rule set with two profiles chosen by file type, not by
  ingestion path (FR-005). Configuration and prose keep spec 025's behaviour.
  Source code treats a named value as a credential only when it is a string
  literal, including a literal default passed to an environment lookup.
- **Rejected**: parsing with tree-sitter to find literals (FR-008 forbids parsing
  a withheld file, and parser errors can quote content); an external scanner
  (new dependency and a second rule set); entropy alone (a non-goal).

## R3. Versions

- **Decision**: `POLICY_VERSION` for the rules and `IMPLEMENTATION_VERSION` for
  the code, both constants. A test holds a digest of the rule and decision
  sources and fails when they change without a version change (FR-019).

## R4. Reuse

- **Finding**: reuse requires a prior generation and matching chunking and
  embedding identity (`_resolve_reuse_eligibility`).
- **Decision**: add "the prior generation has a completed screening record".
  Passing files are unchanged bytes, so no re-embedding is needed after a
  version change (FR-021).

## R5. Stale vectors

- **Finding**: superseded vectors are removed after completion, and a failure is
  logged and ignored.
- **Decision**: with any withheld file, remove them before completion and fail
  the run if that fails. Uses the existing delete-by-ingestion call.
- **To verify in stage 3**: what a failed run leaves readable, since graph
  persistence replaces nodes before completion.

## R6. Documents

- **Finding**: conversion is Docling and OCR is Tesseract, both local; the only
  registered OCR engine is `tesseract`. Exception text from conversion is logged
  and stored.
- **Decision**: screen extracted text before any chunking; fixed reason codes
  for extraction failures.
- **To verify in stage 4**: that Docling's configuration enables no remote
  service, asserted by a test.

## R7. Workspaces

- **Finding**: clones use `tempfile.mkdtemp()`; uploads spool to the default
  temporary directory; a failed removal is logged and left to the system.
- **Decision**: a dedicated root set as the process's temporary directory, with
  an ownership-aware sweep.
- **Rejected**: a memory filesystem (large repositories would exhaust memory on
  the 16 GB host).

## R8. Where the record lives

- **Decision**: a new nullable column. Absent means not screened.
- **Rejected**: `ingestion_metadata`, which holds client-supplied metadata for
  documents, so a caller could claim to be screened; `structural_summary`, which
  documents do not have.
