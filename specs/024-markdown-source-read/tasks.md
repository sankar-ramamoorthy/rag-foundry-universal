# Tasks: Readable Markdown and Citation Source Kinds

**Input**: `specs/024-markdown-source-read/` | **Tracking Issue**: #430

The three stories are released together (FR-013).

## Phase 2: Foundational

- [X] T001 Unit tests for source kind and evidence basis, including agreement
  with the extractor suffix table, in `ingestion_service/tests/test_source_kind.py`
- [X] T002 Implement the classifier in `shared/source_kind.py`

## Phase 3: User Story 1, open Markdown (P1)

**Independent test**: a repository Markdown file reads by path with exact text.

- [X] T003 [US1] Unit tests for the readable set in
  `ingestion_service/tests/api/test_source_navigation.py`
- [X] T004 [US1] PostgreSQL tests in
  `ingestion_service/tests/api/test_source_navigation_integration.py`: Markdown
  read and listing, empty file, uploaded document and other types stay
  unreadable, stale generation, declaration answer unchanged
- [X] T005 [US1] Add `READABLE_TYPES` in
  `ingestion_service/src/core/source_navigation.py`

## Phase 4: User Story 2, citation source kinds (P1)

**Independent test**: every citation returned carries the right kind.

- [X] T006 [P] [US2] Tests in `rag_orchestrator/tests/test_citations.py`,
  `test_product_routes.py` and `test_source_routes.py`
- [X] T007 [US2] `source_kind` on source reads in
  `ingestion_service/src/core/source_navigation.py`
- [X] T008 [US2] `Citation.source_kind` in
  `rag_orchestrator/src/core/citations.py`; `doc_type` in the context manifest
  in `rag_orchestrator/src/retrieval/agent_adapter.py`
- [X] T009 [US2] `ProductSource.source_kind` in
  `rag_orchestrator/src/api/v1/product_routes.py`

## Phase 5: User Story 3, documented findings (P1)

**Independent test**: each finding shows its evidence basis.

- [X] T010 [P] [US3] Tests in `rag_orchestrator/tests/test_product_investigate.py`
- [X] T011 [US3] Evidence kind, recorded-excerpt kind, `evidence_basis` and the
  envelope note in `rag_orchestrator/src/api/v1/product_investigate.py`

## Phase 6: Contract, UI and documentation

- [X] T012 Product API version 0.10.0, regenerate
  `frontend/openapi/product.openapi.json` and `frontend/src/api/schema.d.ts`,
  update `frontend/fixtures/product/`
- [X] T013 UI tests in `frontend/src/AskAndSource.test.tsx` and
  `frontend/src/Investigate.test.tsx`
- [X] T014 [US2] Labels and the documentation-only note in
  `frontend/src/components/AskPanel.tsx` and `SourceViewer.tsx`
- [X] T015 [US3] Finding basis and summary count in
  `frontend/src/components/InvestigatePanel.tsx`
- [X] T016 Update `DOCS/architecture/source-navigation-api.md`,
  `DOCS/status.md` and the README if its claims change
- [X] T017 Run lint, type check, all service tests and the PostgreSQL tests

## Dependencies

T002 blocks Phases 3 to 5. T008 and T011 block T012. T012 blocks T013 to T015.

## Not covered here

The post-deployment checks in `quickstart.md` are operator-owned.
