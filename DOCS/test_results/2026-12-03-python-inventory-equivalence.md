---
title: "Python declaration inventory equivalence on Foundry source"
date: 2026-12-03
type: test-result
status: complete
related:
  - "[Phase 6 declaration occurrence roadmap](/DOCS/proposals/2026-12-02-phase-6-declaration-occurrence-roadmap.md)"
  - "[Comparison runner](/scripts/compare_python_inventory.py)"
---

# Python inventory equivalence

**Retain the current verified Python inventory.** Both ingestion parsers reproduced the exact ordered function rows for all 489 parseable Python files at revision `3fcdb07`, covering 3,999 functions. One further tracked file exposed a difference that matters to customers. The reference inventory rejected malformed syntax, while tree-sitter recovered three declarations and marked the file partial. A caller expecting a verified whole-file result needs that distinction. [Malformed fixture](/ingestion_service/tests/fixtures/python_repo_syntax_error/pkg/broken.py)

| Producer | Files with identical ordered rows on successful reference parses | Coverage on all 490 tracked files | Malformed tracked file |
| --- | ---: | --- | --- |
| Tree-sitter ingestion | 489/489 | 448 partial, 42 verified empty | Recovered three declarations |
| AST ingestion | 489/489 | 447 partial, 42 verified empty, one syntax error | Raised the same error class as the reference |

The comparison ran each implementation in its normal service import environment against the same Git blobs, with UTF-8 decoding and universal newline translation. The reference was the orchestrator's actual `inventory` function. For each ingestion result, the runner removed class rows and compared the entire ordered sequence of qualified function names, synchronous/asynchronous kind, and verified start and end lines. Separate controls exercised comment-only input, repeated parent and child names, and syntax recovery. Both producers matched the reference rows on the empty and duplicate-name controls. [Reference implementation](/rag_orchestrator/src/core/execution_policy.py) · [Runner](/scripts/compare_python_inventory.py)

**WP4 gate.** Ordered row agreement supports using these producers for file navigation. It does not establish equivalence of customer completion states. This run exercised parser output in memory. Replacement also requires differential evidence on persisted pages, response and work limits, failed parses, and legacy generations through the existing locate and inventory query entry points. Keep the verified Python path in service while multilingual delivery proceeds independently.

To reproduce the reported result, use the root Python environment with the implementations from `3fcdb07` and run `python scripts/compare_python_inventory.py 3fcdb07`. The argument pins the source corpus. The checkout supplies the parser implementations.
