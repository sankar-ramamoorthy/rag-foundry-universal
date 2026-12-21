# Implementation Plan: Readable Markdown and Citation Source Kinds

**Branch**: `feature/430-markdown-source-read` | **Date**: 2026-12-21 | **Spec**: [spec.md](spec.md)

**Tracking Issue**: #430

**Roadmap Context**: Phase 6

## Summary

Add repository Markdown modules to the readable source set, and add a source
kind to every citation. One shared, deterministic classifier serves both
services. No new storage, migration, re-ingestion or model call.

## Technical Context

**Language/Version**: Python 3.12, TypeScript (React)

**Primary Dependencies**: FastAPI, Pydantic, SQLAlchemy; no new dependency

**Storage**: PostgreSQL, read-only use of existing `document_nodes.text`

**Testing**: pytest (root `.venv`), PostgreSQL integration tests on the isolated
test database, Vitest

**Target Platform**: existing Docker Compose services

**Project Type**: web services plus single-page app

**Performance Goals**: no new database query or HTTP call per citation

**Constraints**: existing source-read limits unchanged

## Constitution Check

| Principle | Result |
|---|---|
| I Deterministic ingestion | N/A: ingestion output is unchanged |
| II Service and database boundaries | PASS: database reads stay in `ingestion_service` |
| III Evidence before retrieval changes | N/A: retrieval, ranking and prompts unchanged |
| IV Model-routing provenance | N/A: untouched |
| V Embedding lifecycle | N/A: untouched |
| VI Documented issue | PASS: #430 |
| VII Reference ADRs | PASS: the ADR-055 supplement amendment is accepted |
| VIII Test-guided | PASS: tests precede each change |

Re-checked after design: unchanged.

## Architecture Impact

**Services touched**: `shared/`, `ingestion_service`, `rag_orchestrator`,
`frontend`

**Database ownership impact**: none

**Public/API contract impact**: additive response fields; product API version
0.9.0 to 0.10.0

**Canonical identity / graph impact**: none

**Embedding/index impact**: none

**Model-routing impact**: none

**Relevant ADRs**: ADR-055 supplement (with its 2026-12-21 amendment), ADR-031,
ADR-041, ADR-059

**Known conflicts**: none

## Evaluation Plan

**Evaluation required**: No (see the spec).

## Required Non-Regressions

- Code files read exactly as before, with the same errors and limits.
- Declaration inventory answers for every file type are unchanged.
- Uploaded documents and non-code, non-Markdown files stay unreadable.
- Existing response fields keep their names and meaning.

## Project Structure

```text
shared/source_kind.py                                  new: classifier and finding basis
ingestion_service/src/core/source_navigation.py        readable set; source_kind on reads
rag_orchestrator/src/core/citations.py                 Citation.source_kind
rag_orchestrator/src/retrieval/agent_adapter.py        doc_type in the context manifest
rag_orchestrator/src/api/v1/product_investigate.py     kinds and finding basis
rag_orchestrator/src/api/v1/product_routes.py          ProductSource.source_kind, version
frontend/src/components/                               labels in Ask, Investigate, source viewer
frontend/openapi/, frontend/src/api/schema.d.ts        regenerated contract
frontend/fixtures/product/                             updated fixtures
```

**Structure Decision**: the classifier lives in `shared/` because both services
must give the same answer (spec FR-007).
