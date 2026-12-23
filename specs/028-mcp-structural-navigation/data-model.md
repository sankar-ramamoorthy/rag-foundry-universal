# Data Model: MCP-2 structural navigation (spec 028)

Field names are the product contract's (snake_case). "Source" says where each value comes from so the contract never invents a fact.

## VisibilityClass

Code symbol nodes (stored `doc_type` in the source-language set, stored `relative_path`, identity reconstructed from path and derived symbol, symbol not an import record), file nodes of code files (identity equals path), import records and the placeholder kinds (`doc_type` external) as edge endpoints only, never as anchors. Everything else (Markdown, configuration, unknown types), and any node whose identity cannot be reconstructed, is withheld. One replaceable predicate over stored facts.

## SymbolCandidate

| Field | Type | Source |
|---|---|---|
| canonical_id | string | stored |
| path | string | stored relative path |
| symbol_path | string | stored symbol path (the graph-qualified name) |
| kind | string or null | declaration inventory `kind` when exactly one occurrence matches; otherwise null |
| kind_basis | `declaration_inventory` or null | |
| location | LocationState | below |

## LocationState

| Field | Values | Meaning |
|---|---|---|
| status | `verified_range`, `range_unconfirmed`, `multiple_occurrences`, `unavailable` | `verified_range`: a complete scan of the recorded inventory found exactly one occurrence. `range_unconfirmed`: the stored range, uniqueness not established. |
| start_line, end_line | integer or null | stored node range (issue #412), one-based inclusive; null unless `verified_range` |
| basis | `stored_span` or null | |
| declaration_check | `one_occurrence` (complete scan), `several_occurrences`, `none_listed`, `inventory_unavailable`, `scan_incomplete`, `not_checked` | result of the bounded inventory read |
| occurrence_count | integer or null | when checked |
| inventory_coverage | `partial`, `verified_empty`, `unavailable`, or null | as the file's inventory reports; `partial` is never complete |

Rules: two occurrences found (complete scan or not) force `multiple_occurrences` and a null range. `verified_range` requires `one_occurrence` from a complete scan; `scan_incomplete`, `not_checked`, `none_listed` and `inventory_unavailable` with a stored range give `range_unconfirmed`. A missing stored range is `unavailable`. A range is never inferred. Under `partial` inventory coverage `verified_range` means unique among recorded declarations.

## ResolutionState (of an edge target)

`indexed_target` | `unresolved_name` | `unresolved_import_root`. `symbolic_label` (string or null) holds the stored label of a placeholder and is null for indexed targets. No state means "external dependency".

## RelationshipRecord

| Field | Type | Notes |
|---|---|---|
| from_id, to_id | string | stored orientation, whatever the query direction |
| relation_type | `CALL`, `DEFINES`, `IMPORTS`, `INHERITS`, `OVERRIDES` | |
| from_path, to_path | string or null | stored path; null for placeholders |
| target_resolution | ResolutionState | of `to_id` |
| symbolic_label | string or null | |
| evidence | EdgeEvidence | allow-listed |
| stored_record_count | integer | 1 normally; greater than 1 reports a duplicated stored triple |

## EdgeEvidence (all fields optional; absent means not recorded)

CALL: `call_sites` (list of one-based lines in recorded order, repeats kept, at most the site cap), `call_site_count` (exact recorded count, the length of the recorded list), `call_sites_truncated` (count exceeds the list), `confidence`. A stored `count` that disagrees with the list is reported as a limitation and not trusted. IMPORTS: `imports` (list of `{name, alias}`), `import_count`. INHERITS: `bases` (strings as written), `confidence`. OVERRIDES: `method_name`. DEFINES: none. Nothing else is returned.

## TraceHop

`depth` (1 up), `parent_id`, `node` (`canonical_id`, `path`, `symbol_path`), `edge` (`from_id`, `relation_type`, `to_id`, `evidence`).

## TraceGap

`parent_id`, `relation_type`, `reason` (`unresolved_name`, `unresolved_import_root`), `symbolic_label`, and for CALL the same `call_sites`, `call_site_count`, `call_sites_truncated` as an edge. A withheld node never appears as a gap (it is removed whole and signalled only by the response's `limited_visibility` flag).

## ProductContinuation

Opaque string, at most 4,096 characters. Binds: operation, repository, generation, normalised anchor or query, direction, type set, path filter, ordering, last sort key. Sort keys: symbols by canonical identity; relationships by (relation type, from identity, to identity).

## StructuralApproval

An addition to the operator's approval record (`ApprovalRecord`): an explicit field, absent in existing records, stating that names, paths and relationship metadata of the approved generation may be disclosed to the approved destination. Required for the three new tools only.

## Limits (server ceilings; the response echoes the effective values)

| Limit | Default | Ceiling |
|---|---|---|
| symbols and relationships page | 10 | 50 |
| trace `max_depth` | 2 | 6 |
| trace `max_nodes` (newly reached, root excluded) | 12 | 30 |
| trace gaps | 50 | 50 |
| call sites returned per edge | 64 | 64 |
| location enrichment per request | 8 files, 8 inventory pages | same |
| cold-load wait | 12 s | 15 s |
| evidence, total (MCP) | 24 KiB, 64 KiB | unchanged |

Values marked as defaults are starting points to be confirmed by the S0 and S2 measurements, not promises.
