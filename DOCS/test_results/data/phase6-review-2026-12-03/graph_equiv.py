# ruff: noqa: E402, E501  (read-only evidence script)
"""Graph IR digest per file (symbols, imports, calls) plus occurrence counts."""

import hashlib
import json
import os
import sys

root, corpus = sys.argv[1], sys.argv[2]
sys.path[:0] = [root + "/ingestion_service", root]
os.environ.setdefault("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
from src.core.extractors.treesitter.typescript import TypeScriptExtractor
from src.core.extractors.treesitter.java import JavaExtractor
from src.core.extractors.treesitter.rust import RustExtractor

EXT = {
    ".ts": TypeScriptExtractor,
    ".tsx": TypeScriptExtractor,
    ".java": JavaExtractor,
    ".rs": RustExtractor,
}
out, occ, failed = {}, {}, 0
for folder, _, files in os.walk(corpus):
    for name in sorted(files):
        ext = os.path.splitext(name)[1]
        if ext not in EXT:
            continue
        path = os.path.join(folder, name)
        rel = os.path.relpath(path, corpus).replace("\\", "/")
        src = open(path, encoding="utf-8", errors="replace").read()
        try:
            r = EXT[ext](rel).extract(src)
        except Exception:
            failed += 1
            continue
        g = [
            [s.kind, s.name, s.symbol_path, s.parent_symbol_path, s.span, s.text]
            for s in r.symbols
        ]
        g += [
            ["I", i.raw_module, i.imported_name, i.alias, i.parent_symbol_path]
            for i in r.imports
        ]
        g += [
            ["C", c.callee_name, c.receiver, c.caller_symbol_path, c.span]
            for c in r.calls
        ]
        out[rel] = hashlib.sha256(
            chr(10).join(sorted(json.dumps(x, default=str) for x in g)).encode()
        ).hexdigest()
        occ[rel] = len(r.occurrences or [])
print(
    json.dumps(
        {
            "files": len(out),
            "failed": failed,
            "graph": out,
            "occ_total": sum(occ.values()),
            "occ": occ,
        }
    )
)
