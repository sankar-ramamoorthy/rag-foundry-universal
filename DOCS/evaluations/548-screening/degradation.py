"""Measure what withholding files removes from the graph of one tree (#548).

Run as `judge.py` is run:

    python degradation.py TREE WITHHELD_FILE_LIST

Builds the graph from TREE, then from a copy without the listed files, and
prints counts only. No database and no model is used.
"""

import collections
import json
import shutil
import sys
import tempfile
from pathlib import Path

from src.core.codebase.repo_graph_builder import RepoGraphBuilder


def _graph(tree: Path, withheld: list[str]):
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "tree"
        ignore = shutil.ignore_patterns(".git")
        shutil.copytree(tree, copy, symlinks=True, ignore=ignore)
        for relative in withheld:
            (copy / relative).unlink()
        graph = RepoGraphBuilder(copy, "degradation").build()
    edges = {
        (r["relation_type"], r["from_canonical_id"], r["to_canonical_id"])
        for r in graph.relationships
    }
    return set(graph.entities), edges


def _file(canonical_id: str) -> str:
    return canonical_id.split("#", 1)[0]


def _by_type(edges) -> dict:
    return dict(sorted(collections.Counter(e[0] for e in edges).items()))


def _files_with_declarations(entities: set) -> set:
    return {_file(e) for e in entities if "#" in e}


def degradation(tree: Path, withheld: list[str]) -> dict:
    entities, edges = _graph(tree, [])
    kept_entities, kept_edges = _graph(tree, withheld)
    gone = set(withheld)
    lost = edges - kept_edges
    return {
        "withheld_files": len(gone),
        "entities": {"baseline": len(entities), "screened": len(kept_entities)},
        "relationships": {
            "baseline": _by_type(edges),
            "screened": _by_type(kept_edges),
            "lost": _by_type(lost),
            # The source file is still stored: its code lost a target.
            "lost_from_surviving_files": _by_type(
                e for e in lost if _file(e[1]) not in gone
            ),
            # Resolution can change when a candidate disappears.
            "new_in_screened": _by_type(kept_edges - edges),
        },
        "surviving_files_that_lost_all_declarations": len(
            _files_with_declarations(entities)
            - _files_with_declarations(kept_entities)
            - gone
        ),
    }


if __name__ == "__main__":
    paths = Path(sys.argv[2]).read_text().split()
    print(json.dumps(degradation(Path(sys.argv[1]), paths), indent=2))
