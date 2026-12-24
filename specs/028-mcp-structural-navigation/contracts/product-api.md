# Proposed Product API contracts (spec 028)

**Status**: `symbols` (0.12.0) and `relationships` (0.13.0) are implemented on synthetic fixtures and awaiting review; `trace` is PROPOSED. Each route is published in its own slice, bumping the additive product contract version (0.12.0, 0.13.0, 0.14.0) and regenerating `frontend/openapi/product.openapi.json`. Names are design starting points; semantics are the commitment.

All routes are `GET /v1/product/repos/{repo_id}/...`. `repo_id` and `generation_id` are required UUIDs, canonicalised once at the route boundary. Every success body carries `repo_id`, `generation_id`, nullable `commit_sha`, and `envelope` (existing `EvidenceEnvelope`, spec 011). Identifiers, names and paths are opaque data and are URL-encoded (including a literal `#`).

## Common behaviour

Order: validate; readiness and requested generation; admission; shared graph load in a worker thread with bounded wait; compute; enrich; final generation recheck. Any generation difference at any step returns `stale` and no result, including an empty page.

| Condition | Code | HTTP | Details (allow-listed) |
|---|---|---|---|
| bad id, empty or unsupported selection (including `DOCUMENTS`), bad limit or cursor | `invalid_request` | 400 | none |
| anchor absent from this generation, **or** a placeholder, import record, Markdown or configuration node, **or** a withheld node | `not_found` | 404 | none; one identical response, so no error distinguishes a withheld node from an absent one |
| generation differs from the request at any step | `stale` | 409 | `current_generation_id` |
| graph unavailable, failed, building, or still loading | `unavailable` | 503 | `retry_after_seconds` when loading |
| admission bound or work bound exceeded | `resource_limit` | 413 | `limit`, `measured`, `allowed` (counts, never identifiers) |

`relation_types` is a repeated query parameter, a subset of `CALL`, `DEFINES`, `IMPORTS`, `INHERITS`, `OVERRIDES`; default `CALL`; duplicates collapse; no implicit expansion. `direction` is `outgoing` or `incoming`, default `outgoing`.

## 1. `GET .../symbols` (0.12.0)

Query: `generation_id`, `query` (exact, case-sensitive bare or graph-qualified name, or an exact canonical identity), `path` (optional exact stored path), `limit` (default 10, max 50), `cursor`.

```json
{
  "repo_id": "…", "generation_id": "…", "commit_sha": null,
  "query": "get", "path": null,
  "resolution": "ambiguous",
  "candidate_count": 3,
  "candidates": [
    {
      "canonical_id": "httpx/_client.py#Client.get",
      "path": "httpx/_client.py",
      "symbol_path": "Client.get",
      "kind": "method", "kind_basis": "declaration_inventory",
      "location": {
        "status": "verified_range", "start_line": 1036, "end_line": 1063,
        "basis": "stored_span", "declaration_check": "one_occurrence",
        "occurrence_count": 1, "occurrence_count_kind": "exact",
        "inventory_coverage": "partial"
      }
    }
  ],
  "next_cursor": "…",
  "envelope": { "…": "…" }
}
```

`occurrence_count_kind` is `exact` (the total in a complete scan) or `at_least` (occurrences observed in a scan that stopped early; the total may be higher), and null when there is no count. A candidate whose count is a lower bound is reported in an envelope limitation and the coverage is `partial`. `kind` accompanies `declaration_check: one_occurrence` and may be present with status `unavailable` (no range from the node or the declaration). A declaration inventory that is internally contradictory is treated as unavailable (`declaration_check: inventory_unavailable`). A page holds `limit` candidates while more remain.

`resolution` is `none`, `unique` or `ambiguous` over the entire filtered set; `candidate_count` is exact for that set. Candidates are ordered by canonical identity. Only indexed code symbols are matches. An exact canonical identity that names a file node is `invalid_request` here (files are anchors, found with `find_files`).

## 2. `GET .../relationships` (0.13.0)

Query: `generation_id`, `canonical_id`, `direction`, `relation_types`, `limit` (default 10, max 50), `cursor`.

```json
{
  "repo_id": "…", "generation_id": "…", "commit_sha": null,
  "anchor": { "canonical_id": "httpx/_client.py#Client._send_single_request",
              "path": "httpx/_client.py", "symbol_path": "Client._send_single_request" },
  "direction": "incoming", "relation_types": ["CALL"],
  "total_edges": 1,
  "edges": [
    {
      "from_id": "httpx/_client.py#Client._send_handling_redirects",
      "relation_type": "CALL",
      "to_id": "httpx/_client.py#Client._send_single_request",
      "from_path": "httpx/_client.py", "to_path": "httpx/_client.py",
      "target_resolution": "indexed_target", "symbolic_label": null,
      "stored_record_count": 1,
      "evidence": { "call_sites": [979], "call_site_count": 1, "call_sites_truncated": false, "confidence": 1.0 }
    }
  ],
  "limited_visibility": false,
  "next_cursor": null,
  "envelope": { "…": "…" }
}
```

S2 as built (additions and clarifications to the sketch above). Evidence is returned only from a fixed per-type allow-list and an unrecorded field is ABSENT, never null: CALL `call_sites`, `call_site_count`, `call_sites_truncated`, `confidence`; IMPORTS `imports` (`{name, alias}`), `import_count`, `imports_truncated`; INHERITS `bases`, `base_count`, `bases_truncated`, `confidence`; OVERRIDES `method_name`; DEFINES none. Every list is capped at 64 with its exact count and a truncation flag (the CALL cap is FR-025; IMPORTS and INHERITS follow it so no edge's size is unbounded). Evidence that is not in the expected form is dropped and reported in a limitation; a stored `count` that disagrees with the site list is reported and not trusted. `stored_record_count` is exact (the loader records how many records a duplicated triple had). `anchor.symbol_path` is null for a file. `relation_types` is echoed sorted and de-duplicated. A hub whose VISIBLE selection exceeds 20,000 edges is `resource_limit` with `limit: "edges"`, `measured` and `allowed` (the measured figure never counts a withheld edge). The `not_found` body is a constant (`"no such entity in this generation"`, empty details) so absent, placeholder, import, Markdown, configuration and withheld anchors are byte-identical; a generation that moved on is still `stale` first. A missing or mistyped query parameter is answered by the framework with 422 on every product route (the adapter validates its inputs and never sends one).

Edges are ordered by (relation type, from identity, to identity). `total_edges` is exact for the filtered, visible set. An edge with a withheld endpoint is removed whole before counting and paging; `limited_visibility` is true when any was removed and carries no count or identity. `confidence` and `count` are present only when stored. An unresolved target example: `"to_id": "EXTERNAL_SYMBOL:client.request"`, `"to_path": null`, `"target_resolution": "unresolved_name"`, `"symbolic_label": "client.request"`.

## 3. `GET .../trace` (0.14.0)

Query: `generation_id`, `canonical_id`, `direction`, `relation_types`, `max_depth` (default 2, ceiling 6), `max_nodes` (default 12, ceiling 30). No cursor.

```json
{
  "repo_id": "…", "generation_id": "…", "commit_sha": null,
  "start": { "canonical_id": "…", "path": "…", "symbol_path": "…" },
  "direction": "outgoing", "relation_types": ["CALL"],
  "limits": { "max_depth": 2, "max_nodes": 12, "max_gaps": 50 },
  "hops": [
    { "depth": 1, "parent_id": "…",
      "node": { "canonical_id": "…", "path": "…", "symbol_path": "…" },
      "edge": { "from_id": "…", "relation_type": "CALL", "to_id": "…",
                "evidence": { "call_sites": [812], "call_site_count": 1, "confidence": 1.0 } } }
  ],
  "gaps": [
    { "parent_id": "…", "relation_type": "CALL", "reason": "unresolved_name",
      "symbolic_label": "transport.handle_request",
      "call_sites": [1014], "call_site_count": 1, "call_sites_truncated": false }
  ],
  "depth_limited": false, "truncated": false, "gaps_truncated": false,
  "limited_visibility": false,
  "envelope": { "…": "…" }
}
```

Rules: breadth-first; at equal depth, discovery order; relation types alphabetical; neighbours by canonical identity; each node is attributed to the first edge that reaches it. `depth_limited` is true only when an unexplored matching edge was cut off by `max_depth`; `truncated` only when `max_nodes` stopped the walk before an unvisited indexed node; `gaps_truncated` when the gap cap stopped gap collection. Placeholders and withheld nodes are gaps, never hops, and are not traversed. A node absent from the result is not thereby unreachable.

## Export and snapshot additions (ingestion, additive, S0)

Graph export node: `start_line` (integer or null), `end_line` (integer or null). (`symbol_path` is not added: the column is never populated and the orchestrator derives and verifies the symbol, spec 028 D11.) Size route (called on a cache miss only): `GET /v1/graph/repos/{repo_id}/size?expected_generation_id=` returns `node_count`, `relationship_count`, `node_identity_bytes`, `relationship_metadata_bytes` with the generation identity from one snapshot, and 409 when the generation is not the current ready one. The generation snapshot is unchanged (it is read on every warm request). Existing consumers ignore the additions; the orchestrator's validator accepts old and new shapes.

## Versioning and compatibility

Each published change is a minor, additive bump of the product contract version, regenerates the artifact and its dependants, and updates the MCP adapter's pinned artifact hash and route allowlist in the same change. Legacy routes and their consumers are unchanged. Tests retained for the original five tools.
