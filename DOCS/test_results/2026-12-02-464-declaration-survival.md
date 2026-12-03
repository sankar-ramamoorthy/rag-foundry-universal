---
title: "Where source declarations and their locations first diverged"
date: 2026-12-02
type: test-result
status: complete
related:
  - "[Diagnostic issue #464](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/464)"
  - "[Frozen fixture](/DOCS/evaluations/declaration-survival/fixture.json)"
  - "[Stage observations and persisted DEFINES edges](/DOCS/evaluations/declaration-survival/observed.json)"
---

# Declaration survival and Python inventory equivalence

The five valid language examples contain 20 hand-enumerated declaration occurrences, excluding modules. The extractors returned 16 records, graph assembly retained 15 distinct declaration identities, and PostgreSQL retained all 15. Fourteen had a verified range containing their artifact text at the expected occurrence. One of those ranges included a decorator. These are counts for deliberately selected examples. Two additional Python controls are reported separately.

| File | Source occurrences | IR records | Graph / DB identities | Located | Earliest observed difference |
| --- | ---: | ---: | ---: | ---: | --- |
| Python | 7 | 7 | 6 / 6 | 6 | Both local functions had IR path `local`, but distinct parents and lines. Graph insertion under the same key kept only the second occurrence. The database had only the second owner's DEFINES edge. |
| TypeScript | 3 | 2 | 2 / 2 | 2 | The interface survived. Its bodyless method had no IR record. |
| JavaScript | 3 | 3 | 3 / 3 | 2 | The bound arrow had IR span 4–4. Assembly returned a null range for its identity. The stored source starts with the binding declaration, while extraction starts inside that line. |
| Rust | 4 | 2 | 2 / 2 | 2 | The trait and top-level function survived. The trait signature and local function had no IR records. |
| Java | 3 | 2 | 2 / 2 | 2 | Both overload signatures were already grouped in one IR method record with the first overload's span. No distinct graph or persisted location identified the second. |

## What the stored records could answer

The persisted node IDs retained the assembled names, all declaration rows had null `symbol_path`, and `doc_type` identified the source language. DECLARES-style ownership was available through the persisted DEFINES relationships for surviving records. The database row projection has no dedicated artifact-kind, async flag or overload-signature field. The text of both overloads remains readable inside their enclosing class and module. Recovering declarations from that text would be another analysis step. [Assembler](/ingestion_service/src/core/codebase/graph_assembler.py) · [Node persistence](/ingestion_service/src/core/codebase/codebase_persistence.py) · [Ownership evidence](/DOCS/evaluations/declaration-survival/observed.json)

**Python equivalence failed.** The reference walk returned, in order, first (1–2), first.local (2), second (3–4), second.local (4), and Outer.Inner.work (8). Only work was async. Four function/method nodes survived. No row or ownership edge represented first.local. The surviving method's ID ended in Inner.work and its verified range was 7–8, including the decorator. Its owner edge did lead to Outer.Inner. Ordering the rows or joining ownership therefore cannot recover the five equivalent name/kind/range tuples. The comment-only file returned an empty reference inventory and had no declaration nodes. For malformed input, the reference walk raised SyntaxError while ingestion persisted good at line 1. Calling that recovered subset verified-complete would change the contract. [Inventory function](/rag_orchestrator/src/core/execution_policy.py) · [Per-file outputs](/DOCS/evaluations/declaration-survival/observed.json)

## Method and limits

The source and expected occurrences were committed at `6536143` before observing extractor results. Revision `29f4c69` ran the repository builder, each selected extractor, production graph persistence and SQLAlchemy readback on migrated, isolated PostgreSQL in CI. The reference was the actual orchestrator inventory function on the identical Python strings. The runner asserted that retained module text matched the fixture and checked containment in each advertised line range. The frozen occurrence lines allow an independent check where text repeats. No HTTP paging, customer corpus, incremental refresh, performance benchmark or macro expansion was exercised. [Runner](/scripts/measure_declaration_survival.py) · [Successful diagnostic job](https://github.com/sankar-ramamoorthy/rag-foundry-universal/actions/runs/47015256670/job/143943020066)

To reproduce on a disposable migrated localhost database named ingestion_test, set DATABASE_URL to that instance and run `python scripts/measure_declaration_survival.py` from the repository root with the project's Python environment. Each run writes a fresh fixture namespace. The stage records and ownership edges are emitted to standard output.

For owner review, distinguish three decisions: what source-written declarations each extractor promises, how distinct occurrences obtain identities and locations, and which surviving facts navigation may expose. In this sample a persistence-only change could preserve more metadata, but could not recover the missing Python occurrence, TypeScript member or Rust declarations. A broader independently labeled corpus would be needed to measure prevalence before prioritizing any of these changes.
