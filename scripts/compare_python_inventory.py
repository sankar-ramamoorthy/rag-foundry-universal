"""Compare the actual inventory implementations on a pinned Git corpus (#464)."""

import argparse
import io
import json
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODES = ("reference", "tree_sitter", "ast")


def implementation(mode):
    service = "rag_orchestrator" if mode == "reference" else "ingestion_service"
    sys.path[:0] = [str(ROOT / service), str(ROOT)]
    if mode == "reference":
        from src.core.execution_policy import inventory

        def reference(path, source):
            return inventory(source), "verified_complete"

        return reference
    from src.core.extractors.python_extractor import PythonASTExtractor
    from src.core.extractors.treesitter.python import PythonTreeSitterExtractor

    parser = PythonASTExtractor if mode == "ast" else PythonTreeSitterExtractor

    def producer(path, source):
        result = parser(path).extract(source)
        rows = []
        for item in result.occurrences:
            if item.kind == "CLASS":
                continue
            start, end = item.verified_span or (None, None)
            rows.append(
                {
                    "name": item.qualified_name,
                    "start": start,
                    "end": end,
                    "kind": "async" if item.kind.startswith("ASYNC_") else "sync",
                }
            )
        return rows, result.occurrence_coverage.status

    return producer


def evaluate(revision, mode):
    parse = implementation(mode)
    raw = subprocess.check_output(
        ["git", "archive", "--format=tar", revision, "--", "*.py"], cwd=ROOT
    )
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for entry in archive:
            if not entry.isfile():
                continue
            source = io.TextIOWrapper(
                archive.extractfile(entry), encoding="utf-8"
            ).read()
            emit(entry.name, source, parse)
    for name, source in [
        ("empty", "# no functions\n"),
        ("broken", "def good(): pass\ndef broken("),
        ("duplicate", "def f():\n def g(): pass\ndef f():\n async def g(): pass\n"),
    ]:
        emit("control/" + name + ".py", source, parse)


def emit(path, source, parse):
    try:
        rows, coverage = parse(path, source)
    except (SyntaxError, ValueError, RecursionError) as exc:
        rows, coverage = None, type(exc).__name__
    print(json.dumps([path, rows, coverage]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("revision")
    ap.add_argument("--worker", choices=MODES)
    args = ap.parse_args()
    if args.worker:
        evaluate(args.revision, args.worker)
        return
    results = {}
    for mode in MODES:
        output = subprocess.check_output(
            [sys.executable, __file__, args.revision, "--worker", mode],
            cwd=ROOT
            / ("rag_orchestrator" if mode == "reference" else "ingestion_service"),
        )
        results[mode] = {p: (r, c) for p, r, c in map(json.loads, output.splitlines())}
    ref = results["reference"]
    paths = [p for p in ref if not p.startswith("control/")]
    print("Tracked files", len(paths))
    print("Reference definitions", sum(len(ref[p][0] or []) for p in paths))
    for mode in MODES[1:]:
        candidate = results[mode]
        assert candidate.keys() == ref.keys()
        mismatches = [p for p in paths if ref[p][0] != candidate[p][0]]
        print(
            mode,
            "row differences",
            len(mismatches),
            "coverage",
            dict(Counter(candidate[p][1] for p in paths)),
        )
        for p in mismatches:
            expected, actual = ref[p][0] or [], candidate[p][0] or []
            examples = next(((x, y) for x, y in zip(expected, actual) if x != y), None)
            print(p, len(expected), len(actual), examples)
        for p in ref:
            if p.startswith("control/"):
                print(
                    p,
                    mode,
                    candidate[p][1],
                    "reference",
                    ref[p][1],
                    "equal rows",
                    candidate[p][0] == ref[p][0],
                )


if __name__ == "__main__":
    main()
