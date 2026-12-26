"""Judge the frozen #548 questions against the graph built from one tree.

Run with `ingestion_service` and the repository root on PYTHONPATH, from a
directory whose `.env` is a copy of `.env.test` (importing the builder loads the
service settings):

    python judge.py TREE REPOSITORY [WITHHELD_FILE_LIST]

TREE is a checkout at the pinned commit. WITHHELD_FILE_LIST holds one path per
line: files whose content the screened arm does not store. Their symbols and
relationships are removed by building from a copy without them. No database and
no model is used.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from src.core.codebase.repo_graph_builder import RepoGraphBuilder


def judge(tree: Path, repository: str, withheld: list[str]) -> dict:
    spec = json.loads(Path(__file__).with_name("questions.json").read_text())
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "tree"
        ignore = shutil.ignore_patterns(".git")
        shutil.copytree(tree, copy, symlinks=True, ignore=ignore)
        for relative in withheld:
            (copy / relative).unlink()
        graph = RepoGraphBuilder(copy, "judge").build()
    calls = {
        (r["from_canonical_id"], r["to_canonical_id"])
        for r in graph.relationships
        if r["relation_type"] == "CALL"
    }
    results = {}
    for question in spec["repositories"][repository]["questions"]:
        missing = [
            item
            for item in question["evidence"]
            if not (
                item["symbol"] in graph.entities
                if "symbol" in item
                else tuple(item["call"]) in calls
            )
        ]
        total = len(question["evidence"])
        verdict = (
            "reachable"
            if not missing
            else "lost"
            if len(missing) == total
            else "partial"
        )
        results[question["id"]] = {"verdict": verdict, "missing": missing}
    return results


if __name__ == "__main__":
    paths = Path(sys.argv[3]).read_text().split() if len(sys.argv) > 3 else []
    print(json.dumps(judge(Path(sys.argv[1]), sys.argv[2], paths), indent=2))
