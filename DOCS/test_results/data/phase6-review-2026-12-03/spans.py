# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
import sys
import collections
from pathlib import Path

tree, corpus = sys.argv[1], sys.argv[2]
sys.path[:0] = [tree + "/ingestion_service", tree]
from src.core.codebase.repo_graph_builder import RepoGraphBuilder

g = RepoGraphBuilder(Path(corpus), "00000000-0000-0000-0000-000000000001").build()
tot = collections.Counter()
unk = collections.Counter()
kinds = collections.Counter()
biggest = 0
for p, occ in g.occurrences.items():
    ext = Path(p).suffix
    biggest = max(biggest, len(occ))
    for o in occ:
        tot[ext] += 1
        kinds[o.kind] += 1
        if o.verified_span is None:
            unk[ext] += 1
print("occurrences by ext:", dict(tot))
print("unknown span by ext:", dict(unk))
print("kinds:", dict(kinds))
print("max occurrences in one file:", biggest)
