---
title: "P5 — Preserve distinct structural declarations"
date: 2026-12-02
created: 2026-12-02
type: note
status: proposed
tags: [repository-intelligence, architecture, declaration-identity, brainstorm]
related:
  - "[P1–P4 and the architecture assessment](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/465)"
  - "[Declaration survival diagnostic](https://github.com/sankar-ramamoorthy/rag-foundry-universal/pull/466)"
---

# P5 — Preserve distinct structural declarations

**Proposed wording for owner review.** Within its declared extraction scope, Foundry should preserve each individually identifiable declaration occurrence in a repository generation. Consumers of structural intelligence should be able to distinguish occurrences, determine their owners where known, and recover their verified source locations where available. If a location cannot be verified, retain the occurrence and report its location as unknown. Logical grouping and retrieval aggregation may share a graph node or embedding as long as the individual occurrences remain distinguishable.

## Trigger

The owner proposed P5 after diagnostic #464 followed declarations from source through extraction and graph assembly into PostgreSQL. The product objective is reliable, maintainable repository intelligence. The diagnostic gives two concrete cases where preserving a distinction matters to a consumer. [Results](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/73bde28/DOCS/test_results/2026-12-02-464-declaration-survival.md)

## Raw input

> Foundry must preserve the identity, ownership and source location of individually identifiable declarations within its declared extraction scope. Logical grouping or retrieval-oriented aggregation must not silently discard distinct declaration occurrences.

The owner agreed to qualify the location requirement: keep the occurrence when its location is unknown, and publish a range only when verified.

## Observations

- **Python shows why P5 adds to P3.** Extraction recognized both `first.local` and `second.local` with their parents. Graph assembly assigned both the same key and retained only the latter. Its line range was accurate. P3 asks what that range proves and whether the inventory is complete. P5 asks whether both recognized occurrences survived.
- **Java shows why grouping is still useful.** The fixture produced one method record for two overloads. It carried both signatures in memory and only the first source span. A grouped method can serve a caller asking about the method family. A caller asking where the second overload is declared needs to distinguish that occurrence and the evidence for its location.
- **JavaScript shows why an unknown location is a valid result.** The bound arrow function survived as an identifiable declaration while range verification yielded null. Retaining the declaration with an explicit unknown preserves useful knowledge.
- **Extraction scope comes first.** The omitted Rust trait method and TypeScript interface member raise a scope question. P5 can be evaluated only if the promised scope is stated independently of whatever the extractor happened to emit. These small fixtures establish failure mechanisms. Their frequency in customer repositories remains unmeasured. [Stage observations](https://github.com/sankar-ramamoorthy/rag-foundry-universal/blob/73bde28/DOCS/evaluations/declaration-survival/observed.json)

## Ideas

Use the owner's engineering guidelines when choosing among designs:

1. Reuse the existing IR, graph and persistence path wherever they can preserve the required distinction.
2. Generalize a contract when a demonstrated language or consumer requirement warrants it.
3. Preserve Python's verified inventory, generation fencing, and the refresh behavior of incremental ingestion.
4. Deliver verified partial inventories incrementally. State the supported declaration scope and make omissions or uncertainty visible.
5. Measure the failure and the cost of a candidate remedy before adding complexity.
6. Protect existing consumers of canonical IDs. Distinguishing two occurrences within one generation is a narrower requirement than providing a new public identity that survives edits and renames.

## Questions

For a file containing two same-name local functions, can a consumer recover both owners and address each occurrence independently within the same generation? For a grouped overload, can it tell which occurrence a published range belongs to? If verification fails, can it still discover the declaration and see that its location is unknown?

## Concerns

A broad “partial” label can communicate incomplete coverage while concealing the loss of an already recognized occurrence. Conversely, requiring a new public ID, graph node, or embedding for every occurrence would commit to storage and compatibility costs ahead of the evidence. P5 specifies what information must survive and leaves its representation open.

## Possible next outputs

Use these questions as review criteria when comparing incremental options against the frozen fixtures. Any choice of representation, expansion of extraction scope, or change to canonical identity remains a separate owner decision.
