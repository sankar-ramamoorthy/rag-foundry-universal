# Implementation Plan: Readable Configuration and Manifest Files

**Branch**: `feature/547-config-source-read` | **Date**: 2026-12-21 |
**Spec**: [spec.md](spec.md) | **Issue**: #547

## Summary

Structural inventory already walks every file. For allowed configuration files it
now reads, screens and stores the text on a new node type, `configuration`, which
the source reader serves and the embedding stage skips. Files that are not stored
are recorded with a reason in the generation's existing gap list.

## Technical Context

- Python 3.12; `ingestion_service`, `rag_orchestrator`, `shared/`, React frontend.
- No migration, no new dependency, no new table or column.
- Storage: the existing artifact row and `structural_summary`.
- Tests: pytest (unit, and PostgreSQL integration), Vitest.

## Constitution Check

| Principle | Result |
|---|---|
| I. Deterministic ingestion | Pass. Screening and storage depend only on file path and bytes. |
| II. Database boundaries | Pass. Only `ingestion_service` reads or writes. |
| III. Evidence before retrieval changes | Pass. Retrieval, ranking and prompts are unchanged. |
| V. Embedding lifecycle | Pass. No vectors are added; an explicit exclusion is tested. |
| VI. Traces to an issue | #547 |
| VII. ADRs referenced | ADR-055 amendment accepted 2026-12-21. |
| VIII. Test-guided | Tests precede each part. |

## Project Structure

- `shared/source_kind.py`: allowed and secret file names; `configuration` kind.
- `ingestion_service/src/core/codebase/configuration_files.py` (new): screening
  and collection.
- `ingestion_service/src/core/codebase/structural_inventory.py`: storage, linked
  files, compose handling.
- `ingestion_service/src/api/v1/codebase_ingest.py`: embedding exclusion, size limit.
- `ingestion_service/src/core/source_navigation.py`: readable type and reasons.
- `rag_orchestrator/src/api/v1/`: product fields and finding summary.
- `frontend/src/components/`: labels.

## Evaluation Plan

Screen this repository and the pinned Mealie corpus; list every withheld file
with its rule, never a value. Planted credentials of each class are unit tests.
Report under `DOCS/test_results/`.

## Required Non-Regressions

- Code and Markdown ingestion, vectors and reads are unchanged.
- Compose services, dependencies and `DECLARES` edges are unchanged for files
  without credentials.
- Declaration inventories stay code only.

## Constitution Exceptions / Complexity Tracking

None. ADR-039's embedding rule has the exception recorded in the ADR-055
amendment.
