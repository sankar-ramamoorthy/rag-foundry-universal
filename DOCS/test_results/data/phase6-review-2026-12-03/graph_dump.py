# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
"""Dump a repo graph (entities + relationships) using the code tree given as argv[1]."""

import hashlib
import json
import sys
from pathlib import Path

tree, corpus, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path[:0] = [tree + "/ingestion_service", tree]
from src.core.codebase.repo_graph_builder import RepoGraphBuilder  # noqa

graph = RepoGraphBuilder(Path(corpus), "00000000-0000-0000-0000-000000000001").build()
ents = graph.all_entities()
keep = (
    "relative_path",
    "symbol_path",
    "doc_type",
    "artifact_type",
    "start_line",
    "end_line",
    "language",
    "name",
)
rows = []
for e in ents:
    row = {k: e.get(k) for k in keep if k in e}
    row["text_sha"] = hashlib.sha256(str(e.get("text", "")).encode()).hexdigest()
    rows.append(row)
rows.sort(key=lambda r: json.dumps(r, sort_keys=True, default=str))
rels = sorted(
    json.dumps(
        {
            k: r.get(k)
            for k in ("from_canonical_id", "to_canonical_id", "relation_type")
        },
        sort_keys=True,
        default=str,
    )
    for r in graph.relationships
)
occ = getattr(graph, "occurrences", {})
cov = {}
for e in ents:
    c = e.get("occurrence_coverage")
    if c:
        cov[c["status"] + " | " + c["reason"]] = (
            cov.get(c["status"] + " | " + c["reason"], 0) + 1
        )
Path(out).write_text(
    json.dumps(
        {
            "entity_count": len(rows),
            "relationship_count": len(rels),
            "entities": rows,
            "relationships": rels,
            "occurrence_files": len(occ),
            "occurrence_total": sum(len(v) for v in occ.values()),
            "coverage_histogram": cov,
        },
        indent=1,
        default=str,
    )
)
print(
    tree.split("/")[-1],
    "entities",
    len(rows),
    "relationships",
    len(rels),
    "occ files",
    len(occ),
    "occ total",
    sum(len(v) for v in occ.values()),
    cov,
)
