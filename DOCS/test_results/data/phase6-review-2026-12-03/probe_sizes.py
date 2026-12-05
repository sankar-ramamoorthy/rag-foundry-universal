# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
import sys
import json
from pathlib import Path

tree, corpus = sys.argv[1], sys.argv[2]
sys.path[:0] = [tree + "/ingestion_service", tree]
from src.core.codebase.repo_graph_builder import RepoGraphBuilder

g = RepoGraphBuilder(Path(corpus), "00000000-0000-0000-0000-000000000001").build()
maxname = (0, "")
maxblock = 0
total = 0
n = 0
for p, occ in g.occurrences.items():
    for s in range(0, len(occ), 64):
        entries = [
            [o.qualified_name, o.kind, o.owner_ordinal, o.verified_span]
            for o in occ[s : s + 64]
        ]
        size = len(json.dumps(entries, ensure_ascii=True))
        maxblock = max(maxblock, size)
        total += size
        for o in occ[s : s + 64]:
            n += 1
            if len(o.qualified_name) > maxname[0]:
                maxname = (len(o.qualified_name), p + " :: " + o.qualified_name[:70])
print(
    "occurrences", n, "| total payload bytes", total, "| avg B/occ", round(total / n, 1)
)
print("max qualified_name length", maxname)
print(
    "max block payload bytes", maxblock, "(scan limit 1048576; response limit 262144)"
)
