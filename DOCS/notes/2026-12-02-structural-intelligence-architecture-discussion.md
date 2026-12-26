---
title: "Structural Repository Intelligence: Owner Direction and Assessment Handoff"
date: 2026-12-02
created: 2026-12-02
type: note
status: proposed
summary: "Records the owner's architectural direction for ingestion-owned structural intelligence and a read-only assessment request. This is not an ADR, IR redesign, or implementation authorization."
tags: [repository-intelligence, architecture, multilingual, investigation, brainstorm]
source: "Owner-pasted architectural discussion dated 2026-12-02."
related:
  - "[Multilingual navigation investigation](/DOCS/notes/2026-12-02-multilingual-navigation-and-file-length.md)"
  - "[Issue #462: source navigation metadata](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/462)"
  - "[PR #461: merged investigation note](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/461)"
  - "[PR #463: merged implementation](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/463)"
  - "[November code intelligence architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md)"
  - "[Phase 6 roadmap](/DOCS/audit/07-Roadmap.md)"
---

# Structural Repository Intelligence: Owner Direction and Assessment Handoff

**Proposed architectural discussion record.** The owner agrees with the principles below as criteria for assessing Foundry's architecture. This note does not establish an accepted ADR or authorize code, common IR changes, new services, issues, roadmap edits, or deployment.

## Trigger and current context

The [first assessment](#first-assessment) below records findings from the Windows source review at `24af836`, the implementation head merged in #463.

The discussion began when a customer agent could not retrieve Rust definitions through `locate`, although Foundry's ingestion graph held a source span for one observed function. The investigation in [PR #461](/DOCS/notes/2026-12-02-multilingual-navigation-and-file-length.md) established that file discovery supports the retained languages, while direct definition inventory in `locate` is Python-only. Python's request-time AST inventory and ingestion's graph extraction have different coverage and guarantees. A verified span establishes a location, not that all definitions were found. Symbol-name discovery is also absent from `locate`.

File-length metadata and structured source-read limit errors were handled as a separate usability change in issue #462 and merged PR #463. Linux deployment and live verification remain pending.

## Owner-agreed principles

| ID | Principle | Direction |
| --- | --- | --- |
| P1 | Parse once, consume many times. | Perform primary language-specific structural analysis during ingestion and make its results reusable. Multiple analysis stages and targeted verification remain possible when justified. |
| P2 | Structural intelligence is independent of retrieval. | Repository structure should not depend on chunking, embeddings, summarization, ranking, or other retrieval choices. A definition should not disappear from navigation because retrieval did not select it. |
| P3 | Distinguish accuracy from completeness. | Explain verified facts, extraction coverage, known omissions, unresolved relationships, unavailable information, and incomplete inventories. Do not manufacture completeness rates without an independent denominator. |
| P4 | Minimal, extensible, language-independent contracts. | Preserve useful language-specific semantics and limitations without requiring every language to mean the same thing. Extend contracts in response to demonstrated requirements. |

These principles do not require a universal compiler, complete semantic analysis, support for every language, replacement of the current graph or IR, or a prescribed service topology. The graph is an important representation and need not be the only representation.

## Architectural direction for assessment

Ingestion should be the primary authority for persisted, generation-scoped structural repository intelligence. Deterministic navigation, TRACE, IMPACT, retrieval and external APIs should consume that intelligence through appropriate bounded contracts.

The assessment should determine how well the current system already follows this direction. It should distinguish confirmed architectural gaps from deliberate scope, missing product capabilities, duplicated analysis, debt, validation gaps, and open hypotheses.

## Assessment handoff

### Current architecture

- Trace analysis from source ingestion through each language extractor, common IR, graph construction, persistence and consumers.
- Identify where equivalent structural analysis is repeated and who owns persisted facts.
- Determine coupling between structural intelligence and retrieval artifacts. Find whether structural facts are lost due to retrieval-oriented decisions.

### Multilingual capabilities

Assess Python, TypeScript, JavaScript, Rust and Java separately for source retention, extraction scope, identity and disambiguation, definition completeness, verified locations, relationship extraction and resolution, deterministic API exposure, omissions, and failure handling.

Distinguish a code path from measured accuracy. Avoid claiming cross-language parity without comparative evidence.

### Common IR

Assess whether current IR and persistence can support P1-P4. Identify reusable fields, omitted structural information, language semantics that normalization loses, and what the extractors retain or discard.

When a gap appears, determine whether it requires a common contract change or can be addressed in one extractor. Do not propose an IR replacement without evidence that the current contract cannot serve the demonstrated need.

### Python inventory and multilingual navigation

Determine whether persisted structural data can reproduce today's Python inventory behavior, including nested functions, qualified names, decorators, methods, ownership and source ranges. Do not weaken the current `verified_complete` guarantee.

Assess whether existing Rust, TypeScript, JavaScript and Java definitions can be exposed through bounded navigation APIs with honest coverage reporting. Treat file-scoped inventory and deterministic symbol-name discovery as separate capabilities.

### Validation and operations

Identify measurements needed for extraction completeness against independent ground truth, source-range accuracy, Python inventory equivalence, incremental-refresh behavior, ingestion time and memory, storage, and bounded query performance.

Where evidence is missing, specify a diagnostic or benchmark. Preserve generation fencing, lifecycle guarantees and resource limits.

## Expected assessment

Produce a source-referenced report with:

1. Executive summary and current data flow.
2. Findings against P1-P4.
3. A capability matrix for the five languages, distinguishing implementation from validation.
4. Confirmed gaps, limitations and reusable functionality.
5. Unresolved questions and measurements.
6. Incremental evolution options with tradeoffs.
7. Recommended sequencing and possible Phase 6 placement.

Classify each finding as existing alignment, deliberate limitation, missing product capability, architectural overlap, architectural debt, validation gap, or unresolved hypothesis. State clearly which claims are observed and which are recommendations.

## Scope and governance

This is a read-only assessment. It does not authorize application changes, IR redesign, new services or databases, request-time language parsers, issue creation, milestone or roadmap changes, or deployment. Do not inspect customer-agent internals. Preserve the boundary between Foundry and its customers.

Review the applicable architecture decisions, specifications, audit reports, issues and roadmap before drawing conclusions. Record the results in a proposed architecture discussion note for owner review. Present findings before requesting implementation authorization.

## Suggested sequence after assessment

1. Owner review of the principles and assessment.
2. Targeted diagnostics for the largest unresolved questions.
3. Evidence-based architectural decision.
4. Issue sequencing and acceptance criteria under existing governance.
5. Spec Kit implementation that preserves current behavior.
6. Evaluation and live verification of correctness, completeness, cost and customer-facing behavior.

The principles are criteria, not four separate implementation projects. A modest change to ingestion or its persisted contracts may address several findings. The current degree of misalignment and engineering effort remain unmeasured.

## First assessment

The owner agreed with the assessment and selected declaration survival and Python inventory equivalence for measurement before choosing implementation changes. The Phase 6 diagnostic tracks that decision. [Issue #464](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/464)

**Ingestion already owns the structural graph. The largest gap is between a declaration in source and the record a navigation client can actually receive.** For example, TypeScript ingestion skips a bodyless interface method, Java ingestion combines overloads under one identity, and the Python inventory returns qualified function names that differ from ingestion's names for some nested scopes. Each affects a different stage. A new endpoint alone can expose surviving records, but it cannot recover a declaration that never received one. This is a static assessment using the cited source, existing fixture suites and recorded measurements. Cross-language accuracy and deployment behavior were not newly measured.

### Where a structural fact travels

1. The repository builder selects an extractor by file, reads raw bytes for hashing and UTF-8 text for analysis, then collects extraction results. Read or extraction exceptions skip that file on this path. Structural inventory can still identify a path separately. A ready generation therefore does not by itself certify successful parsing of each file. [Repository builder](/ingestion_service/src/core/codebase/repo_graph_builder.py#L271-L310) · [Structural inventory and persistence](/ingestion_service/src/api/v1/codebase_ingest.py#L482-L531)
2. Extractors supply symbol kind, name, path, parent, source text, optional span, metadata, imports, calls and inheritance records. The shared assembler assigns identities, checks ranges against module text and resolves typed edges. This is the natural point for verifying a source location. The verified range uses retained LF lines and can be null. [IR](/ingestion_service/src/core/codebase/ir.py) · [Assembler](/ingestion_service/src/core/codebase/graph_assembler.py) · [Verifier](/ingestion_service/src/core/codebase/source_span.py)
3. Persistence writes repo and generation identity, canonical ID, path, title, document type, text, range and relationships. **IR expressivity and durable availability differ.** The assembler's symbol dictionary carries artifact kind and metadata, but the node upsert has no corresponding general metadata or artifact-kind field. It reads an optional symbol_path which the shown symbol lowering does not emit as a separate key. The canonical ID can still encode the path and DEFINES can express ownership. Consumers need to verify which fields survive before promising kinds, overload signatures or async flags. [Symbol lowering](/ingestion_service/src/core/codebase/graph_assembler.py#L135-L169) · [Node upsert](/ingestion_service/src/core/codebase/codebase_persistence.py#L148-L185) · [Canonical identity](/DOCS/adr/ADR-031-canonical-identity-model.md)
4. Chunking and embedding consume the stored artifacts after graph construction. Passage ranges describe a retrieval window. File and source routes instead query the current ready owner in a read snapshot. TRACE and IMPACT traverse an exported graph, while hybrid retrieval uses graph expansion and selected passages. Python locate takes another path: bounded reads, page and digest checks, then a whole-module AST walk in the orchestrator. [Ingestion stages](/ingestion_service/src/api/v1/codebase_ingest.py) · [Source navigation](/ingestion_service/src/core/source_navigation.py) · [Traversal](/rag_orchestrator/src/retrieval/trace_impact.py) · [Python inventory](/rag_orchestrator/src/core/execution_policy.py)

### Findings against the principles

| Principle | Classification and finding |
| --- | --- |
| P1 | **Existing alignment and architectural overlap.** One assembler resolves multilingual IR. Python locate repeats declaration discovery at request time to meet #396's whole-module guarantee. Python's ingestion fallback and relationship resolution have distinct roles. The documented reuse decision in #408 was reasonable at the time. Equivalence is the gate for consolidating these paths. [Locate spec](/specs/013-orchestrator-read-and-locate/spec.md) |
| P2 | **Existing alignment and deliberate limitation.** A passage losing a ranking or chunk budget does not remove its stored graph node on the traced path. But the TS extractor explicitly ties omission of bodyless interface members to their lack of implementation to embed. This confirms retrieval-oriented scope can remove structural facts *before* persistence. Publication also depends on a ready generation, even though extraction precedes embedding. [TS scope](/ingestion_service/src/core/extractors/treesitter/typescript.py#L12-L26) · [Artifact persistence](/DOCS/adr/ADR-041-code-artifact-persistence-embedding-strategy.md) |
| P3 | **Validation gap and missing product capability.** Individual ranges have a text check. Extractor omissions, parse recovery, skipped files and unresolved edges have different meanings. ExtractionResult has no common per-file completion outcome. A list of persisted matches cannot distinguish a verified empty file from one with omitted declarations. The Python route already distinguishes unsupported, unattempted and verified inventories. [IR](/ingestion_service/src/core/codebase/ir.py) · [Coverage handling](/rag_orchestrator/src/api/v1/source_routes.py) |
| P4 | **Existing alignment with a specific loss of information.** Shared symbol and edge records already support different constructs. Rust can represent a trait implementation declared separately from either type. Java overloads demonstrate the limit of one file-plus-symbol identity with one range. Native metadata can exist in memory and disappear at persistence. A replacement IR has no demonstrated necessity. [Rust lowering](/ingestion_service/src/core/extractors/treesitter/rust.py) · [Java lowering](/ingestion_service/src/core/extractors/treesitter/java.py) |

### Language capability matrix

All five have a module/source retention path, generation-fenced file discovery and bounded reads when eligible. All use path-based identity, a shared verifier and graph resolution. None has definition-name search through locate. The matrix records implemented behavior and the limits of the available evidence. Golden fixtures show selected examples, not population-wide completeness. [Source eligibility](/ingestion_service/src/core/source_navigation.py) · [Resolution contract](/DOCS/adr/ADR-032-symbol-resolution-call-graph.md)

| Language | Definitions, identity and relationships | Location, API exposure and evidence |
| --- | --- | --- |
| Python | Classes, functions, methods, imports, calls and bases. Ingestion uses the nearest class's bare name for method paths and can give a nested function a bare identity. Tree-sitter can recover definitions outside syntax errors. | Locate verifies function inventory through the AST path. The ingestion parity harness compares ingestion extractors, a different comparison. Decorator-inclusive artifact ranges may begin earlier than AST function spans. [Extractor](/ingestion_service/src/core/extractors/treesitter/python.py#L12-L46) · [Parity harness](/ingestion_service/tests/codebase/test_python_parity_harness.py) |
| TypeScript | Named declarations, bound arrows, classes and interfaces. Imports, calls and bases feed graph resolution. Bodyless interface members lack individual method records. Anonymous expressions can increment a skip count. | Verified source ranges are conditional. #412 exercised TS and documented source mismatches. Locate returns unsupported for definition inventory. [Extractor](/ingestion_service/src/core/extractors/treesitter/typescript.py) · [Range baseline](/DOCS/test_results/2026-11-21-412-mealie-span-baseline.md) |
| JavaScript | JS grammar uses the shared TS lowering with its own symbol queries. Named functions and selected bindings receive identities. Anonymous callbacks do not. CommonJS require and ES imports have lowering paths. | Retained modules and verified ranges can exist. No JS inventory in locate. A JS range failure appears in the #412 baseline. No independent JS inventory denominator was established. [JS queries](/ingestion_service/src/core/extractors/treesitter/queries/typescript/symbols_js.scm) · [Lowering](/ingestion_service/src/core/extractors/treesitter/typescript.py) |
| Rust | Structs, enums, traits, functions and impl methods. Trait methods and local functions are omitted. Macro invocations are counted without expansion. Cross-file impl ownership has limits. Calls and use bindings participate in shared resolution. | A customer observed one main range. Locate rejected Rust inventories on 471 file candidates. These measure exposure, not declaration recall. Foundry has golden graph fixtures. [Extractor](/ingestion_service/src/core/extractors/treesitter/rust.py) · [Golden fixture suite](/ingestion_service/tests/codebase/test_rust_repo_graph_golden.py) |
| Java | Classes, interfaces, records, enums, methods and constructors. Bodyless interface methods are represented. Overloads share one method identity and a representative span. Local classes and static imports are omitted. Wildcard resolution is limited. | Shared range verification applies. A range for one overload cannot locate every declaration in its group. No Java inventory in locate. Golden fixtures exercise selected graph behavior. [Extractor](/ingestion_service/src/core/extractors/treesitter/java.py) · [Golden fixture suite](/ingestion_service/tests/codebase/test_java_repo_graph_golden.py) |

TS, JS, Rust and Java parser error checks can reject an entire input. Python tree-sitter's partial recovery can instead produce a plausible subset. Reporting only a count conceals both cases. **Unresolved hypothesis:** a file-level parse outcome plus a declared construct scope may suffice for a useful partial inventory. Neither provides an independent denominator for semantic or generated-code coverage.

### Can persisted definitions serve locate?

**Python cannot be substituted directly.** In a nested class, the AST walk reports `Outer.Inner.method` while ingestion constructs `Inner.method`. Two outer functions can each contain a local function with the same bare name, giving ingestion the same file-plus-symbol identity for two declarations. Ownership edges might reconstruct a qualified name for an unambiguous survivor, but cannot guarantee recovery of two occurrences from a single key. The AST walks functions in source order, distinguishes async from sync and starts at the definition line. A decorated artifact may verify from its first decorator instead. A compatibility check must compare the entire ordered result, including stop reasons and verified empty results. [Ingestion naming](/ingestion_service/src/core/extractors/treesitter/python.py#L12-L30) · [AST walk](/rag_orchestrator/src/core/execution_policy.py#L141-L163) · [Span contract](/specs/014-persisted-source-spans/spec.md)

**Across languages, a narrower claim is feasible in principle:** list extracted, identifiable records for one file and return their verified ranges where available. Existing source and snapshot contracts support fencing that lookup. Accurate classification of persisted rows, stable ordering and pagination, per-file extraction status, and query cost remain to be demonstrated. Name discovery across files adds duplicate names, overload groups and different indexing requirements. It deserves a separate decision. [Source-navigation contract](/DOCS/architecture/source-navigation-api.md) · [Generation-aware graph cache](/DOCS/adr/ADR-051-generation-aware-graph-cache.md)

### Evidence gates and possible evolution

1. **Establish what survives.** On pinned files for each language, independently enumerate source-written declarations with kind, owner, occurrence and bounds. Include repeated names, async/decorated functions, interface members, overloads, macros and malformed files. Compare expected declarations with IR records, graph entities, persisted rows and returned API results in that order. Record the first divergence, missing and extra occurrences, incorrect ownership and unresolved calls/imports. Count generated definitions separately only where ground truth exists.
2. **Check meaning and fidelity.** Compare Python's ordered AST inventory with results derivable from stored rows. For every advertised range in the sample, read the same generation and compare to the intended occurrence. Report wrong locations separately from null ranges and extraction omissions. Existing passage evidence and file-length evidence use different denominators. [Window verification](/DOCS/test_results/2026-11-22-416-live-verification.md) · [Whole-file measurement](/specs/017-source-navigation-metadata/research.md)
3. **Price the alternatives.** Compare full, no-change incremental, and one-file-change ingestions on fixed corpora. Measure elapsed time, peak memory, node/edge rows and bytes, bytes written, and ID/range stability. Incremental vector reuse still rebuilds the graph and upserts current ranges. For lookup, measure queries, transferred bytes and latency on ordinary and symbol-dense files, ambiguous names and deep pages. Exercise concurrent rebuild and stale generation rejection. Compare against request-time Python paging under its current caps. [Incremental path](/ingestion_service/src/api/v1/codebase_ingest.py) · [Lifecycle contract](/DOCS/adr/ADR-050-repository-lifecycle-consistency.md)
4. **Choose the smallest evidenced change.** Exposing verified subsets first reuses existing records and leaves Python's stronger promise intact. Improving ingestion can close specific extractor or persistence gaps, with identity compatibility and write cost to evaluate. Keeping a bounded source verifier for a demonstrated gap protects stronger claims at the cost of two execution paths. Adding separate request parsers per language would repeat work and still require a coverage policy. Treat the overlap as architectural debt only if an equivalent cheaper authority is demonstrated.

**Recommended placement for owner discussion:** begin with the declaration-survival and Python differential diagnostics under Phase 6, adjacent to AG0 and #408/#412. Use the results to decide a file-scoped contract before considering cross-file symbol search or changes to canonical identity. The November audit already distinguishes multilingual extraction from validated query parity. The evidence here supports reusing ingestion and measuring the specific losses above. It leaves cross-language completeness, performance and implementation effort open. [Architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md) · [Roadmap](/DOCS/audit/07-Roadmap.md)
