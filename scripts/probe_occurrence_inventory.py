"""Disposable occurrence projection, run from the repository root. No service writes."""

import json
import os
import sqlite3
import statistics
import sys
import time
import tracemalloc
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ingestion_service"), str(ROOT)]
os.environ.setdefault("DATABASE_URL", "postgresql://unused/unused")
from src.core.codebase.repo_graph_builder import RepoGraphBuilder  # noqa: E402
from src.core.codebase.source_span import split_lines, verified_range  # noqa: E402
from src.core.extractors.treesitter.java import JavaExtractor  # noqa: E402
from src.core.extractors.treesitter.python import (  # noqa: E402
    PythonTreeSitterExtractor,
    _effective_end,
)


class PythonProjection(PythonTreeSitterExtractor):
    def _build_symbol(self, node):
        symbol = super()._build_symbol(node)
        parent = self._enclosing_def.get(node.id)
        owner, prefix = self.paths[parent.id] if parent else (None, "")
        name = prefix + symbol.name
        end, _ = _effective_end(node)
        declaration = self._source_bytes[node.start_byte : end].decode()
        span = verified_range(self.lines, symbol.span[1], declaration)
        self.paths[node.id] = (len(self.rows), name + ".")
        self.rows.append(
            [name, owner, symbol.kind, span, symbol.metadata.get("is_async")]
        )
        return symbol


class JavaProjection(JavaExtractor):
    def _lower_method_group(self, parent_path, bare_name, nodes):
        for node in nodes:
            occurrence = super()._lower_method_group(parent_path, bare_name, [node])
            self.methods.append(occurrence)
        return super()._lower_method_group(parent_path, bare_name, nodes)


def project(path, source):
    lines = split_lines(source)
    if path.suffix == ".py":
        extractor = PythonProjection(path.name)
        extractor.lines, extractor.paths, extractor.rows = lines, {}, []
        extractor.extract(source)
        return extractor.rows
    if path.suffix == ".java":
        java = JavaProjection(path.name)
        java.methods = []
        symbols = [s for s in java.extract(source).symbols if s.kind != "METHOD"]
        symbols.extend(java.methods)
    else:
        builder = RepoGraphBuilder(path.parent, "diagnostic")
        symbols = builder._select_extractor(path).extract(source).symbols
    rows, owners = [], {}
    for s in sorted((s for s in symbols if s.symbol_path), key=lambda s: s.span):
        span = verified_range(lines, s.span[1], s.text)
        rows.append(
            [s.symbol_path, owners.get(s.parent_symbol_path), s.kind, span, None]
        )
        owners[s.symbol_path] = len(rows) - 1
    return rows


def benchmark(tmp):
    db = sqlite3.connect(tmp / "disposable.db")
    db.execute("create table files(gen integer, path text primary key, body blob)")
    source = "".join(f"def f{i}(): pass\n" for i in range(2000))
    for gen, mode in enumerate(["full", "unchanged", "one edit"], 1):
        if mode == "one edit":
            source = source.replace("f1000()", "renamed()")
        tracemalloc.start()
        start = time.perf_counter()
        rows = project(tmp / "dense.py", source)
        blob = json.dumps(rows, separators=(",", ":")).encode()
        with db:
            db.execute(
                "insert or replace into files values(?,?,?)", (gen, "dense.py", blob)
            )
        elapsed = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        times = []
        for _ in range(25):
            start = time.perf_counter()
            (payload,) = db.execute(
                "select body from files where path=? and gen=?", ("dense.py", gen)
            ).fetchone()
            page = json.loads(payload)[1950:2000]
            times.append(time.perf_counter() - start)
        assert len(page) == 50 and len(rows) == 2000
        assert not db.execute(
            "select body from files where gen=?", (gen - 1,)
        ).fetchone()
        print(
            mode,
            len(blob),
            round(elapsed * 1000),
            peak,
            round(statistics.median(times) * 1000, 2),
        )
    db.execute("delete from files")
    assert db.execute("select count(*) from files").fetchone() == (0,)
    db.close()


def run():
    folder = ROOT / "DOCS/evaluations/declaration-survival"
    cases = json.loads((folder / "fixture.json").read_text())
    baseline = json.loads((folder / "observed.json").read_text(encoding="utf-8-sig"))
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        for file, case in cases.items():
            source = "\n".join(case["lines"]) + "\n"
            (tmp / file).write_text(source, encoding="utf8")
            rows = project(tmp / file, source)
            ref = baseline["stages"][file]
            print(file, json.dumps(rows), "graph identities", len(ref["db"]) - 1)
            if isinstance(ref.get("inventory"), list):
                inventory = [
                    {
                        "name": name,
                        "start": span[0],
                        "end": span[1],
                        "kind": "async" if async_ else "sync",
                    }
                    for name, _, kind, span, async_ in rows
                    if kind != "CLASS"
                ]
                assert inventory == ref["inventory"]
        graph = RepoGraphBuilder(tmp, "diagnostic").build()
        expected_ids = {
            row[0] for result in baseline["stages"].values() for row in result["db"]
        }
        assert expected_ids == set(graph.entities)
        owners = sorted(
            [edge["from_canonical_id"], edge["to_canonical_id"]]
            for edge in graph.relationships
            if edge["relation_type"] == "DEFINES"
        )
        assert owners == baseline["defines"]["value"]
        duplicate = project(
            tmp / "duplicate.py", "def a():\n def x(): pass\ndef a():\n def x(): pass\n"
        )
        assert duplicate[1][1] == 0 and duplicate[3][1] == 2
        benchmark(tmp)


if __name__ == "__main__":
    run()
