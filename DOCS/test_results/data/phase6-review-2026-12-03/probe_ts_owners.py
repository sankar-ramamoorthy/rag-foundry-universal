# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
import sys

ROOT = sys.argv[1]
sys.path[:0] = [ROOT + "/ingestion_service", ROOT]
from src.core.extractors.treesitter.typescript import TypeScriptExtractor  # noqa

CASES = {
    "abstract_class": "abstract class Ab {\n  abstract am(): void;\n  concrete() {}\n}\n",
    "class_expression": "const K = class {\n  m() {}\n};\n",
    "export_default_anon_class": "export default class {\n  m() {}\n}\n",
    "namespace": "namespace N {\n  export function nf() {}\n  export class NC {\n    z() {}\n  }\n}\n",
    "enum_and_const_enum": "enum E { A, B }\nfunction after() {}\n",
    "object_literal": "const o = {\n  m() {},\n  n: function () {},\n};\n",
    "overloads_function": "function f(a: string): void;\nfunction f(a: number): void;\nfunction f(a: any) {}\n",
    "overloads_class": "class C {\n  m(a: string): void;\n  m(a: number): void;\n  m(a: any) {}\n}\n",
    "callback_nested": "[1].forEach(() => {\n  function cb() {}\n});\n",
    "declare_module": "declare module 'x' {\n  export function dm(): void;\n}\n",
    "iife": "(function () {\n  function inner() {}\n})();\n",
}
for name, src in CASES.items():
    r = TypeScriptExtractor("src/a.ts").extract(src)
    print(f"\n### {name}")
    for i, o in enumerate(r.occurrences):
        print(
            f"  occ[{i}] {o.kind:9} owner={o.owner_ordinal!s:4} span={o.verified_span} {o.qualified_name}"
        )
    for s in r.symbols:
        if s.symbol_path is not None:
            print(
                f"  graph  {s.kind if hasattr(s, 'kind') else ''} path={s.symbol_path}"
            )
