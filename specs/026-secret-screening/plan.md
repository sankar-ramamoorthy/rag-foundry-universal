# Implementation Plan: Secret Screening on Every Ingestion Path

**Branch**: `docs/548-secret-screening-plan` | **Date**: 2026-12-25 |
**Spec**: [spec.md](spec.md)

**Tracking Issue**: #548 | **Roadmap Context**: Phase 6

**Status**: for owner review. No task list and no implementation yet.

## Summary

Screen every file once, from one read, before anything else sees it. Repository
ingestion builds a private **screened copy** of the source holding only files
that passed; every later stage reads that copy. Uploaded documents are screened
after text extraction and before chunking. Each generation and document records
what was screened and by which versions. Decisions and alternatives:
[research.md](research.md).

This plan is independent of spec 031. Neither waits for the other.

## Technical Context

- **Language**: Python 3.12; `ingestion_service`, with one read route in
  `rag_orchestrator` and one additive migration.
- **Detection**: the spec 025 rules in
  `ingestion_service/src/core/codebase/configuration_files.py`, moved to a
  shared screening module and given a source-code profile. No new dependency.
- **Storage**: one nullable JSON column, `ingestion_requests.screening_record`.
- **Testing**: pytest; planted non-secret test credentials with unique markers;
  recording doubles at every boundary; PostgreSQL integration tests.
- **Performance**: screening adds one read and pattern pass per file and a disk
  copy of the eligible source. Measure ingestion time and workspace size on this
  repository and Mealie before release. No target is set in advance.

## Constitution Check

| Principle | Assessment |
|---|---|
| I Determinism and identity | Same input and versions give the same decisions. Identifiers are unchanged. Incremental must equal a clean rebuild (SC-010). Pass |
| II Service boundaries | `ingestion_service` alone writes the database; vectors are removed through the vector service's HTTP API. Pass |
| III Evidence first | Changes what retrieval can see, so evaluation is required; questions are frozen before implementation (ADR-054). Gate on Stage 0 |
| IV Model routing | Unchanged |
| V Embedding lifecycle | No model or dimension change. The reuse gate gains a condition. Pass |
| VI Issue | #548 |
| VII ADRs | ADR-031, 038, 039, 041, 042, 055. A short note on ADR-039 records the added reuse condition. No new ADR |
| VIII Tests first | Every stage below |

## Stages

| Stage | Delivers | Exit evidence |
|---|---|---|
| 0 | evaluation questions, judging rule and pinned commits frozen; baseline measured | **owner approves the frozen set** |
| 1 | screening module, profiles, versions | planted-corpus tests; spec 025 tests unchanged and passing |
| 2 | private workspaces and their removal (FR-017, FR-018) | SC-009 |
| 3 | repository path: screened copy, withheld files, reuse gate, vector removal, record | SC-001 to SC-003, SC-005, SC-008, SC-010 |
| 4 | uploaded documents | SC-001, SC-005, SC-008 for documents |
| 5 | read routes, documentation | SC-006; FR-012, FR-015 |
| 6 | evaluation and timing report under `DOCS/test_results/` | SC-004; owner judges the losses |

Stages 1 and 2 are independent. 3 and 4 need both. **One release after stage 6**
(FR-013). Stages are separate pull requests; until the release, screening is off
unless enabled by a setting, so merging a stage changes nothing deployed.

## Design

1. **Screening module** (`ingestion_service/src/core/screening/`): `decide(path,
   bytes) -> passed | withheld(reason) | not_eligible(reason)`. It returns a rule
   name, never a value, and fails closed (FR-006).
2. **Screened copy**: walk the source once with the existing ignore and link
   rules; read each file once; write passing bytes, unchanged, into the run's
   workspace; record the digest of those bytes. Binary and non-UTF-8 files appear
   as empty placeholders so path-based counts do not move. Withheld files are
   absent. A git clone is deleted as soon as the copy exists. A local source
   directory is only read.
3. **Consumers** (`RepoGraphBuilder`, structural inventory, service topology,
   crate discovery) receive the screened copy as their root. The builder takes
   its hash and text from a single read.
4. **Withheld files** get a path-only file node and a `file_not_stored` gap with
   the reason, so listing and reading report it as for spec 025.
5. **Reuse**: allowed only when the earlier generation's record has a completed
   status and the existing conditions hold.
6. **Old vectors**: today removal of superseded vectors happens after completion
   and its failure is ignored. When any file is withheld, removal moves before
   completion and failure fails the run, so a newly withheld file cannot keep
   searchable text (SC-002).
7. **Documents**: extract text locally (converter, OCR), screen the whole text,
   then chunk. Extraction errors are stored and logged as fixed reason codes,
   not exception text (FR-010).
8. **Workspaces**: a root owned by the ingestion process, used as its temporary
   directory so upload spools and converter files land there; one directory per
   run; removed in `finally`; a startup and periodic sweep removes only
   directories whose ingestion has no live owner, using the existing ownership
   check.
9. **Record and routes**: written before the run is marked completed. Read
   through a new additive product route and the document status route. The
   product OpenAPI artifact changes, so the pinned hash in
   `mcp_server/tests/contract/PRODUCT_API.sha256` must be updated with it.

Data: [data-model.md](data-model.md). Route:
[contracts/screening-record.md](contracts/screening-record.md). Validation:
[quickstart.md](quickstart.md).

## Source layout

```text
ingestion_service/src/core/screening/        rules, profiles, versions, decision
ingestion_service/src/core/workspace.py      private workspaces and sweep
ingestion_service/src/core/codebase/screened_tree.py
ingestion_service/src/api/v1/{codebase_ingest,ingest}.py
rag_orchestrator/src/api/v1/product_routes.py
migrations/versions/<new>_screening_record.py
ingestion_service/tests/screening/
```

## Repository addresses (#608) are delivered separately

FR-016, FR-023 and FR-024 are implemented in PR #610, as the owner asked for the
exposure to be prioritised. That needs FR-013 to allow address handling to be
released ahead of screening; this pull request proposes that wording. The
`secret` cases of #608 are not repeated in this plan.

## Risks

| Risk | Handling |
|---|---|
| Source rules withhold ordinary code | code profile needs a literal string, then judges its context (research R9); SC-004 measures it before acceptance |
| Prose rules withhold documentation such as "Token: see below" | context judgement (research R9); every withheld file is inspected in SC-004 |
| Context judgement lets a real secret through | unsettled cases are credentials; recognised formats are judged first; paired look-alikes (SC-012) |
| Rules are fitted to the evaluation repositories | developed against the planted corpus only (research R9, isolation) |
| A reader bypasses the screened copy | SC-008 records every parser, extractor, embedding, vector and log input and looks for the markers |
| Large repositories double disk use during ingestion | measured in stage 6; clone removed early |
| A withheld `Cargo.toml` or Compose file changes crate names or services | reported as a gap; counted in the evaluation |
| Data stored earlier stays stored | out of scope; #609 |

## Open for the owner

1. Approve the FR-013 amendment above.
2. Approve the frozen evaluation questions at stage 0. Comparing model answers
   would need separate authorisation; reachability of expected evidence does not.
