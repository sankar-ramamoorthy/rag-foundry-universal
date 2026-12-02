---
title: "What Foundry can locate across languages, and what a customer can read"
date: 2026-12-02
created: 2026-12-02
type: note
status: proposed
tags: [brainstorm, source-navigation, repository-intelligence, multilingual, api]
summary: "A customer found a Rust function range in the graph that locate could not return. The Windows investigation traces the historical decision and separately examines file lengths and read limits."
source: "Owner-pasted December 2 Linux handoff, Windows source and Git history at 894944a, and owner-pasted ChatGPT review of that investigation."
related:
  - "[AG0 source-navigation supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md)"
  - "[Orchestrator read and locate specification](/specs/013-orchestrator-read-and-locate/spec.md)"
  - "[November architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md)"
  - "[Strategic roadmap discussion](/DOCS/notes/20261110-full-vision-and-strategic-roadmap.md)"
---

# What Foundry can locate across languages, and what a customer can read

**Why is `locate` Python-only for definitions?** It began as file discovery with an optional, already verified Python function inventory. The specification explicitly chose that scope. The ingestion graph already supported multiple languages. Its present contract for verifying and persisting source ranges arrived in the following PR. That sequence makes the original decision understandable and gives us a concrete reason to revisit it. [Locate specification](/specs/013-orchestrator-read-and-locate/spec.md) · [Persisted ranges specification](/specs/014-persisted-source-spans/spec.md)

**Can a customer know how long a file is before reading it?** A verified, nonempty whole-file node already holds the answer in its end line. Neither the file listing nor the locate candidate exposes it. Measuring how often that value is available is a narrower decision that can proceed independently of the choice of symbol inventory. [Module range calculation](/ingestion_service/src/core/codebase/source_span.py#L63-L69) · [File listing](/ingestion_service/src/core/source_navigation.py#L242-L305)

## Trigger

A customer agent could discover Rust files and read their source, but could not get a definition inventory for them through `locate`. The owner asked for an investigation before deciding what to build. The Windows investigation used the pasted handoff and Foundry's checkout at [894944a](https://github.com/sankar-ramamoorthy/rag-foundry-universal/commit/894944a). The Linux generation was not replayed on Windows. The subsequent ChatGPT review interpreted the Windows report and supplied no independent measurements.

## Raw input

The owner's pasted handoff records these observations:

> The graph has the main() span (lines 119-169).
>
> locate returns not_covered_language for 471 of 471 Rust files.
>
> Python definitions are capped at 5 files per page.
>
> No customer endpoint returns line spans.

The last observation needs a narrower scope. The reported Rust file's **definition span was inaccessible through locate**. Python inventories return function spans, bounded reads return the interval read, and citations can return passage ranges. These answer different customer questions. The separate request was for file length on discovery and an explicit 500-line limit in read errors. Neither observation establishes the cause of the customer's L2 failure. [Product response models](/rag_orchestrator/src/api/v1/product_routes.py#L387-L462) · [Passage range contract](/specs/015-per-window-source-ranges/spec.md)

The follow-up architectural review raised this question for owner discussion:

> Should Foundry's ingestion layer ultimately be the authoritative source of structural repository intelligence, with retrieval and navigation as consumers of that intelligence?

## Observations

### How the two definition paths arose

| History | Decision and consequence |
| --- | --- |
| AG0, #379 / PR #380 | Introduced generation-fenced file discovery and bounded reads of stored source. Symbol discovery was outside the slice. [ADR-055 supplement](/DOCS/adr/ADR-055-source-navigation-supplement.md) · [API contract](/DOCS/architecture/source-navigation-api.md) |
| #396 / PR #397 | Verified a Python function inventory over paged reads. The orchestrator reconstructs the stored module, validates the pages, and runs `ast.parse`. It walks nested scopes, returning qualified names, sync/async kind, and inclusive function spans. Classes supply scopes. [PR #397](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/397) · [Inventory implementation](/rag_orchestrator/src/core/execution_policy.py#L141-L163) |
| #404 → #408 / PR #414 | The assessment identified an existing inventory available through the question-answering path. The accepted locate spec exposed it directly, used paths, globs and basenames for matching, and excluded ingestion changes and definition-name search. Unsupported-language behavior was an acceptance case. [Assessment](/DOCS/notes/20261120-evidence-api-assessment-404.md) · [Spec](/specs/013-orchestrator-read-and-locate/spec.md) · [PR #414](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/414) |
| #412 / PR #415 → #416 / PR #423 | After the locate PR, ingestion gained nullable node spans verified against the same stored module text that source reads serve. Later work mapped individual passage windows to that source. An extractor's span alone is insufficient to make the verification claim. [Node ranges](/specs/014-persisted-source-spans/spec.md) · [Window ranges](/specs/015-per-window-source-ranges/spec.md) |
| #432 / PR #441 | The typed product read API retained file matching and Python function inventory. Its public definition type includes start and end lines. [Product route](/rag_orchestrator/src/api/v1/product_routes.py#L387-L436) · [Frontend assessment](/DOCS/notes/20261123-frontend-api-assessment.md) |

The orchestrator's AST parse overlaps with ingestion's source analysis. Its promise is specific: when inventory completes, the returned functions match the whole-module AST walk, including nested functions. The graph supports other operations, including relationships, and has language-specific omissions. A graph-only replacement could lose names or change the start line of a decorated definition. The history establishes deliberate reuse and a scope decision. It leaves open whether anyone evaluated graph quality as a reason to reject it or benchmarked five as the optimal cap. [Inventory walk](/rag_orchestrator/src/core/execution_policy.py#L141-L163) · [Definition attempt cap](/rag_orchestrator/src/api/v1/source_routes.py#L240-L270) · [Range verification rules](/specs/014-persisted-source-spans/spec.md)

### Language capability matrix at the inspected revision

“Supported” indicates an implementation path. Accuracy and coverage need their own measurements. Source reads require readable retained source in the requested generation.

| Capability | Python | TypeScript | JavaScript | Rust | Java |
| --- | --- | --- | --- | --- | --- |
| File discovery, source retention, bounded reads | Supported | Supported | Supported | Supported | Supported |
| Symbol extraction into shared IR and graph | Supported | Supported | Supported | Supported with known omissions | Supported |
| Verified persisted symbol ranges | Nullable; exercised by #412 | Nullable; exercised by #412 | Shared verifier; yield unmeasured | Shared verifier; one customer-observed range | Shared verifier; yield unmeasured |
| File-scoped definition spans through locate | Verified function inventory on success; five file attempts per page | Unavailable | Unavailable | Unavailable | Unavailable |
| Definition-name search through locate | Unavailable | Unavailable | Unavailable | Unavailable | Unavailable |
| Call and import resolution quality | Known gaps; no aggregate rate here | Unmeasured here | Unmeasured here | Unmeasured here | Unmeasured here |
| TRACE / IMPACT | Shared traversal; diagnostics exist | Shared traversal; parity unestablished | Same | Same | Same |

Sources for the matrix include the [source-type allowlist](/ingestion_service/src/core/source_navigation.py#L26-L41), [November architecture audit](/DOCS/audit/2026-11-10-code-intelligence-architecture-audit.md), [span verification evidence](/specs/014-persisted-source-spans/spec.md), and [locate contract](/specs/013-orchestrator-read-and-locate/spec.md).

### What a Rust span establishes

For an extracted definition with a verified persisted range, Foundry has enough information to locate that artifact within the same generation. One accurate range provides no denominator for file-wide coverage. The Rust extractor omits locally nested functions and trait methods, counts macro invocations without expanding them, and documents an ownership limitation for methods in cross-file impl blocks. These observations raise three distinct questions: which declarations are spelled out in source, which owners and relationships are resolved correctly, and which definitions exist only after generation or macro expansion. A consumer seeking an explicitly written function can benefit from an accurate partial result even when generated-code coverage is unknown. [Rust extractor scope](/ingestion_service/src/core/extractors/treesitter/rust.py#L13-L49) · [Verification against source](/ingestion_service/src/core/codebase/source_span.py#L36-L60)

The review's strongest addition is the distinction between **a verified location** and **a complete inventory**. A useful future contract could distinguish a complete inventory for a declared symbol scope, a partial list of verified matches, an unavailable inventory, and a verified empty result. Those are discussion terms. Today Python can return `verified_complete` with an empty list, while an unsupported language returns null definitions and `not_covered_language`. File pagination and the five-attempt cap also affect what a page can claim. [Coverage handling](/rag_orchestrator/src/api/v1/source_routes.py#L149-L192) · [Locate specification](/specs/013-orchestrator-read-and-locate/spec.md)

### File length and read errors

| Situation | What the code establishes |
| --- | --- |
| Verified nonempty whole-file source | The module range is `(1, number_of_lines)` when the module text equals the file text. The assembler supplies the verified range and persistence writes both columns. An arbitrary symbol's end line cannot serve as file length. [Assembler](/ingestion_service/src/core/codebase/graph_assembler.py#L69-L76) · [Persistence](/ingestion_service/src/core/codebase/codebase_persistence.py#L176-L177) |
| Empty, legacy, unavailable or unverified source | Confirmed empty stored source has zero lines. A missing module range alone cannot distinguish empty from unknown. Line counting uses LF and excludes a phantom line after a terminal LF. [Line convention](/ingestion_service/src/core/codebase/source_span.py#L24-L34) · [Empty-source behavior](/ingestion_service/src/core/source_navigation.py#L316-L324) |
| Listing and reading | Listings omit the range columns. Locate constructs its own candidate fields. Reads already return `next_start_line` while more source remains and `total_lines` at EOF. The usability gap is planning before the first read. [Source navigation](/ingestion_service/src/core/source_navigation.py) · [Candidate projection](/rag_orchestrator/src/api/v1/source_routes.py#L240-L267) |
| Explicit interval of 501 lines | The interval validator already reports “At most 500 lines per read”. A whole-file scan reaching line 501 instead reports “Too many returned lines”. [Validation and scan checks](/ingestion_service/src/core/source_navigation.py#L309-L375) |
| Whole-file request exceeds the text-byte precheck | The error advises using line ranges. Even 300 long lines can exceed the text-byte budget. A useful error identifies the limit that fired, with any other planning limits labeled separately. [Byte precheck](/ingestion_service/src/core/source_navigation.py#L406-L415) |

For a 1,732-line file, a consumer can plan four line-bounded reads: 1–500, 501–1,000, 1,001–1,500, and 1,501–1,732. Four is a lower bound. AG0 also caps returned text at 128 KiB, serialized response at 256 KiB, scanned source at 1 MiB, database queries at 32, and logical execution at five seconds. An exact count alone cannot guarantee that a late range is reachable within the scan budget. [Budgets and scan implementation](/ingestion_service/src/core/source_navigation.py) · [PostgreSQL range assessment](/DOCS/test_results/2026-11-16-379-postgresql-source-ranges.md)

## Ideas

| Structural navigation option | Benefit | Evidence or cost to consider |
| --- | --- | --- |
| Parse each language during the request | Can define inventory semantics independently for each language | Reconstructs source under read budgets, repeats parsing, and creates a second implementation per language. |
| Query persisted symbols within ingestion's database boundary | Reuses generation-scoped extraction and verified ranges; a bounded query could serve file-scoped navigation | Measure omissions, null spans, ordering, ambiguity, and database work. Compare Python results against the existing guarantee. |
| Use persisted symbols with bounded parsing for specific gaps | Can retain a stronger inventory where a source-based check earns it | Requires rules for when fallback is allowed, which result is authoritative, and how partial completion is reported. |

The review favors investigating persisted symbols first. That is a sensible order for collecting evidence because Foundry already pays for extraction. It leaves the architecture choice open. For multilingual maturity, track retention, extraction, verified locations, relationship accuracy and customer API coverage as separate dimensions. A single numbered level would obscure a platform that can traverse relationships for a language while offering no file-scoped inventory for it.

For file length, first measure how many readable file identities already have verified whole-file ranges. Projecting those columns and exposing a nullable `total_lines` could avoid a migration and a source scan on each page. If coverage is low, examine its causes before considering a dedicated ingestion-time count, how to populate legacy rows, and how incremental reuse carries it forward. Counting newlines during each listing shifts the cost onto every consumer and requires a bounded-work comparison. An additive field must survive the ingestion response model, locate's candidate projection, and the typed product models. [Ingestion response models](/ingestion_service/src/api/v1/source_navigation.py) · [Product read routes](/rag_orchestrator/src/api/v1/product_routes.py)

For read errors, existing `details` can carry a machine-readable limit and value. The scan-budget branch already supplies numeric limits, and the product mapper preserves the details dictionary. A future contract could identify returned lines or text bytes as the triggering resource, report its maximum, and include a requested size only when known. A whole-file read can cross line 500 before its total length is known. [Budget errors](/ingestion_service/src/core/source_navigation.py#L118-L130) · [Product error mapping](/rag_orchestrator/src/api/v1/product_routes.py#L108-L127)

## Questions

1. For which structural facts should ingestion be authoritative in a given generation? Define the claim separately for source-written definitions, resolved ownership and generated definitions.
2. On pinned fixtures for all five languages, how many expected definitions become graph nodes, how many have verified spans, and how many spans resolve to the expected source through a same-generation bounded read? Compare Python names, nesting and ranges directly against its AST inventory, including decorated functions and methods.
3. What should a consumer receive when it knows only a symbol name? Today `locate(query="main")` looks for a file named `main`. A name lookup needs disambiguation across files and scopes as well as bounded pagination. The record establishes its exclusion from #408; any deeper rationale remains open. [Matching rules](/specs/013-orchestrator-read-and-locate/spec.md)
4. How frequently are file lengths already available for current and older generations? Check empty and unavailable files separately. Do line-limit and byte-limit failures retain actionable details end to end?

## Concerns

The evidence supports classifying Python-only inventory as a deliberate limitation, the second Python parser as confirmed overlap, Rust definition exposure and name discovery as product gaps, and multilingual parity as an open measurement question. The five-file cap bounds potentially expensive repeated reads; its optimal value is unmeasured. File-length omission is a metadata discoverability gap, and the inconsistent limit messages are an error-contract gap. No evidence here attributes the customer L2 failure to any of them.

## Possible next outputs

- **Owner discussion.** Decide what a structural result should promise before choosing where to compute it. A useful first example is a Rust file with one verified function span and an omitted trait method.
- **Phase 6 evidence API diagnostic, adjacent to #408 and #412.** Compare extraction coverage, verified range yield and Python inventory equivalence. Consider deterministic name discovery independently of file-scoped inventory.
- **AG0 usability assessment, adjacent to #379 and #432.** Compare existing module metadata with source-read totals and exercise line, byte and scan failures through the product route. Preserve generation fencing, pagination, existing response behavior and resource budgets.

These are discussion candidates for owner review. This note records an investigation and a follow-up interpretation; it creates no issue, milestone or implementation commitment.
