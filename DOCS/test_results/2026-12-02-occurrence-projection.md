---
title: "File-local occurrence identity alongside artifact identity"
date: 2026-12-02
type: test-result
status: complete
related:
  - "[Declaration survival baseline](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/73bde28/DOCS/test_results/2026-12-02-464-declaration-survival.md)"
  - "[Identity assessment](/DOCS/notes/2026-12-02-canonical-identity-dependencies.md)"
---

# File-local occurrence projection

**Result.** On the five valid frozen examples, a supplemental inventory distinguished 17 of 20 expected occurrences, up from 15 distinct graph identities. Sixteen occurrences had verified locations. The graph retained its original keys and ownership edges, including its Python collision. These counts describe the selected cases only. [Fixtures](/DOCS/evaluations/declaration-survival/fixture.json) · [Baseline readback](/DOCS/evaluations/declaration-survival/observed.json)

| File | Occurrence result | Graph or extractor limitation still observable |
| --- | --- | --- |
| Python | 7/7. Capturing syntax ancestry before key assignment distinguished both locals and owners. All five functions matched the baseline Python inventory in order, name, sync/async kind and range, including the decorated method at line 8. | Graph still has six declaration identities. Only the second local has an ownership edge. The method artifact includes the decorator on line 7. TRACE and IMPACT gain no new precision. |
| Java | 3/3. Capturing each method declaration before overload grouping distinguished the two send methods at lines 2 and 3 under the same class. | Graph still represents the overload family with one method and one representative location. The probe establishes no overload-specific CALL target. |
| JavaScript | 3/3. The arrow binding kept its occurrence even though its range failed verification. | Unknown location remains visible. |
| TypeScript | 2/3. | The bodyless interface member is absent at extraction. |
| Rust | 2/4. | Trait signature and local function are absent at extraction. |

The experiment used positions in a file-local collection as occurrence handles, with an owner position and a generation fence. Repeated same-name Python parents each retained their own child. The comment-only control matched the empty Python inventory. Malformed input still recovered a declaration where the reference AST walk failed. **The probe cannot replace Python's verified inventory.** A production consumer needs explicit handling of partial or failed parsing. Same-line or unverified spans cannot safely act as occurrence keys.

## Refresh and page costs

A generated file contained 2,000 Python functions. The Windows probe parsed, projected, serialized and replaced the complete file collection in a disposable local SQLite table each generation. These measurements include Python allocation tracing. They describe the total prototype path, not overhead relative to existing ingestion. No-change refresh deliberately recomputed the collection. The page was the last 50 occurrences, read 25 times.

| Generation | JSON bytes | Full refresh ms | Peak traced Python bytes | Median page ms |
| --- | ---: | ---: | ---: | ---: |
| Initial | 84,677 | 1,025 | 10,235,868 | 1.89 |
| Unchanged | 84,677 | 737 | 10,117,107 | 5.69 |
| One rename | 84,679 | 826 | 10,243,655 | 2.29 |

Each 50-item page fetched and decoded the entire 2,000-item payload. Page size alone therefore cannot bound work with this layout. Each replacement rejected a lookup for the previous generation and deletion removed the collection in the disposable store. These checks do not exercise concurrent PostgreSQL publication, multi-repository isolation, vector reuse, citations, API budgets or total process memory.

## Decision implications

Keep the logical separation. Report occurrence coverage, graph node/ownership coverage and verified locations independently. An accurate inventory entry must never be used as evidence that the corresponding graph edge exists. The experiment supports early capture for Python and Java. It leaves the production storage choice open. Compare bounded indexed reads or bounded page blocks against the per-file blob under PostgreSQL before choosing a layout. Validate generation replacement alongside normal graph publication and verify the existing evidence and reuse contracts through their service entry points.

Reproduction uses the repository Python environment: from `ingestion_service`, run `python ../scripts/probe_occurrence_inventory.py`. The probe reuses the extractor and verifier code, compares Python responses against the frozen inventory result, and compares rebuilt graph identity and DEFINES edge sets with the earlier PostgreSQL readback. The benchmark uses a temporary database. [Runner](/scripts/probe_occurrence_inventory.py)
