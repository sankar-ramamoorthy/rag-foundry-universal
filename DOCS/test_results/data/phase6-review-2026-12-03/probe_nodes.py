# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
import sys

ROOT = sys.argv[1]
sys.path[:0] = [ROOT + "/ingestion_service", ROOT]
from src.core.extractors.treesitter.base import parser_for_path

src = b"abstract class Ab { abstract am(): void; overload(a: string): void; overload(a: any) {} }\nfunction f(a: string): void;\nfunction f(a: any) {}\n"
t = parser_for_path("a.ts").parse(src)


def walk(n, d=0):
    if d < 3:
        print("  " * d + n.type)
    for c in n.children:
        walk(c, d + 1)


walk(t.root_node)
