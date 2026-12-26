# Tasks: Secret Screening on Every Ingestion Path (#548)

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md),
[contracts/screening-record.md](contracts/screening-record.md)

**Gate**: T002 is the owner's approval. No task after it starts until it is done.

Tests come before or beside the code they cover (Constitution VIII). Every test
credential is made up and its file carries a unique non-secret marker. Paths are
relative to the repository root. `ING` means `ingestion_service`.

## Stage 0: freeze the evaluation

- [X] T001 Commit the questions, judge and baseline in `DOCS/evaluations/548-screening/` and the protocol `DOCS/evaluations/2026-12-25-548-screening-protocol.md`
- [X] T002 Owner reviews and approves the 17 frozen questions, judging rule and commits (approved 2026-12-25 as a targeted development regression suite, not held-out validation; `FROZEN.sha256`)

## Stage 1: screening module (FR-004 to FR-006, FR-019)

- [X] T003 [P] Planted-corpus tests per FR-004 class for the code, configuration and prose profiles in `ING/tests/screening/test_rules.py`, including names that only refer to a secret and the paired look-alikes of FR-025 (SC-012), written without copying from the pinned repositories
- [X] T004 [P] Tests that a failure or oversize input withholds, and that no result carries a value, in `ING/tests/screening/test_decision.py`
- [X] T005 [P] Test that fails when rule or decision sources change without a version change in `ING/tests/screening/test_versions.py`
- [X] T006 Move the spec 025 rules to `ING/src/core/screening/rules.py`, leaving `configuration_files.py` behaviour unchanged and its tests unedited
- [X] T007 Add the source-code and prose profiles with context judgement (research R9), `decide()` and the two version constants in `ING/src/core/screening/`

## Stage 2: private workspaces (FR-017, FR-018; SC-009)

- [X] T008 [P] Tests for private permissions, removal on success, failure and cancellation, the ownership-aware sweep and a recorded removal failure in `ING/tests/screening/test_workspace.py`
- [X] T009 Implement `ING/src/core/workspace.py` as the process temporary root, with startup and periodic sweeps
- [X] T010 Use it for clones, upload spools and converter files in `ING/src/api/v1/codebase_ingest.py` and `ING/src/api/v1/ingest.py` (uploads and converter files follow the redirected temporary directory)

## Stage 3: repository path (FR-001 to FR-003, FR-007, FR-008, FR-011, FR-020 to FR-022)

- [X] T011 [US1] Recording-double test that no byte or marker of a withheld file reaches a parser, extractor, graph, embedding, vector write, other service or log (SC-008) in `ING/tests/screening/test_repo_boundary.py`
- [X] T012 [US1] PostgreSQL tests for first, incremental and forced ingestion: nothing stored from withheld files, old chunks and vectors removed, result equal to a clean rebuild (SC-001, SC-002, SC-010) in `ING/tests/api/test_incremental_ingest.py` (CI names its database test files, and editing the workflow is blocked)
- [X] T013 [P] [US1] Test that code naming a secret keeps the same symbols and relationships (SC-003) in `ING/tests/screening/test_unaffected_code.py`
- [X] T014 [US1] Build the screened copy, one read per file, in `ING/src/core/codebase/screened_tree.py`
- [X] T015 [US1] Give the graph builder, structural inventory, service topology and crate discovery the screened copy, and take hash and text from one read
- [X] T016 [US3] Path-only file node and `file_not_stored` gap for each withheld file; calls and imports from stored files into a withheld file are reported as a consequence of withholding and never presented as established external dependencies (spec 028 FR-050)
- [X] T017 [US1] Allow reuse only from a generation with a completed screening record, in `_resolve_reuse_eligibility`
- [X] T018 [US1] With any withheld file, remove superseded vectors before completion and fail the run if that fails; first verify what a failed run leaves readable (research R5)
- [X] T019 [US4] Migration adding `ingestion_requests.screening_record`, and write it before completion (FR-014), in `migrations/versions/` and `ING/src/core/db_utils.py`
- [X] T020 [US1] A setting, off by default, that enables screening until the single release

## Stage 4: uploaded documents (FR-009, FR-010)

- [X] T021 [US2] Tests for text, PDF, Word and OCR input: `credential_detected`, no partial rows, no value in errors or logs, in `ING/tests/screening/test_documents.py`
- [X] T022 [US2] Screen extracted text before chunking and replace extraction exception text with fixed reason codes in `ING/src/api/v1/ingest.py`
- [X] T023 [P] [US2] Test that document conversion enables no remote service

## Stage 5: routes and documentation (FR-012, FR-015; SC-006)

- [X] T024 [US4] Contract tests for the record on both routes, including unscreened generations, in `rag_orchestrator/tests/`
- [X] T025 [US4] Add the read route and status field, and update `mcp_server/tests/contract/PRODUCT_API.sha256`
- [X] T026 [P] [US3] Document what is detected, what is not and what to do after a miss, in `DOCS/deployment/`; add the short note to ADR-039

## Stage 6: evidence (SC-004; FR-013)

- [X] T027 Ingest both pinned commits with screening on in disposable containers; inspect and class every withheld file
- [X] T028 With the rules frozen, run `judge.py` and `degradation.py` for both arms and time ingestion and workspace size
- [X] T029 Report under `DOCS/test_results/`; owner judges the losses before release (2026-12-26: the owner accepted the observed intelligence loss and the 7% withholding rate; the [remaining detection gaps](/DOCS/test_results/2026-12-26-548-detection-gap-assessment.md) are assessed separately, and release is not approved)

## Stage 7: assessed detection gaps (owner instruction of 2026-12-26)

- [X] T030 [US1] Paired look-alikes for gaps B1 to B6 of the [assessment](/DOCS/test_results/2026-12-26-548-detection-gap-assessment.md), in `ING/tests/screening/test_detection_gaps.py`
- [X] T031 [US1] Close the six gaps, telling literals from variable references and illustrative placeholders (research R13); policy version 4
- [X] T032 Rerun both pinned commits and report the incremental intelligence loss

## Dependencies

T002 blocks everything after it. Stages 1 and 2 are independent. Stages 3 and 4
need both. Stage 5 needs 3 and 4. Stage 6 is last. One release after stage 6.

## Traceability

| Requirement | Tasks |
| --- | --- |
| FR-001 to FR-003 | T011, T012, T014, T015 |
| FR-004 to FR-006, FR-025 | T003, T004, T006, T007 |
| FR-007, FR-008 | T011, T016 |
| FR-009, FR-010 | T021, T022 |
| FR-011, FR-012 | T016, T026 |
| FR-013 | T020, T029 |
| FR-014, FR-015 | T019, T024, T025 |
| FR-016, FR-023, FR-024 | done in #610 |
| FR-017, FR-018 | T008 to T010, T023 |
| FR-019 to FR-022 | T005, T012, T015, T017, T018 |
| SC-001 to SC-006 | T012, T013, T019, T021, T027 |
| SC-007, SC-011 | done in #610 |
| SC-008 to SC-010 | T005, T008, T011, T012 |
| SC-012 | T003 |
