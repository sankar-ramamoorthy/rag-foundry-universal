# ruff: noqa: E402, E501  (read-only review evidence: sys.path is set before imports, and probe sources are long literals)
"""Read-only edge-case probe of Phase 6 occurrence capture (review of #470/#473)."""

import sys
import traceback

ROOT = sys.argv[1]
sys.path[:0] = [ROOT + "/ingestion_service", ROOT]

from src.core.extractors.treesitter.java import JavaExtractor
from src.core.extractors.treesitter.typescript import TypeScriptExtractor
from src.core.extractors.treesitter.rust import RustExtractor
from src.core.extractors.treesitter.python import PythonTreeSitterExtractor
from src.core.extractors.python_extractor import PythonASTExtractor


def show(label, factory, source):
    print(f"\n### {label}")
    try:
        r = factory().extract(source)
    except Exception as e:  # noqa
        print("  EXCEPTION:", type(e).__name__, e)
        traceback.print_exc(limit=3)
        return None
    c = r.occurrence_coverage
    print(f"  coverage={c.status if c else None} reason={c.reason if c else None}")
    for i, o in enumerate(r.occurrences or []):
        print(
            f"  [{i}] {o.kind:14} owner={o.owner_ordinal!s:5} span={o.verified_span} {o.qualified_name}"
        )
    return r


JAVA = {
    "local_and_anon": """package p;
class A {
  void m() {
    class Local { void inner() {} }
    Runnable r = new Runnable() { public void run() {} };
  }
  void m(int x) {}
  A() {}
  A(int y) {}
  enum E { ONE { void f() {} }, TWO; void g() {} }
  record R(int a) { void h() {} }
  interface I { void sig(); default void d() {} }
  @interface Ann { int v(); }
}
""",
    "two_types_same_line": "class A { void a() {} } class B { void b() {} }\n",
    "generic_overload": "class G { <T> void f(T t) {} void f(String s) {} void f(int i) {} }\n",
    "syntax_error": "class A { void m( { } \n",
    "empty": "// nothing\n",
}
for k, v in JAVA.items():
    show("java/" + k, lambda: JavaExtractor("src/A.java"), v)

TS = {
    "nested": """export class C {
  m() { function inner() {} const arrow = () => 1; class Inner { z() {} } }
  field = () => 2;
  get g() { return 1; }
  static s() {}
}
interface I { a(): void; b(x: number): string; c: () => void; }
export default function () {}
const f = function () {}, g = () => {};
namespace N { export function nf() {} }
abstract class Ab { abstract am(): void; overload(a: string): void; overload(a: number): void; overload(a: any) {} }
declare function ext(): void;
[1].forEach(() => { function cb() {} });
""",
    "syntax_error": "class A { m( { } \n",
    "empty": "// c\n",
}
for k, v in TS.items():
    show("ts/" + k, lambda: TypeScriptExtractor("src/a.ts"), v)
show(
    "js/nested",
    lambda: TypeScriptExtractor("src/a.js"),
    "class C { m() { function inner() {} } f = () => 1; }\nconst h = () => {}, i = 3;\nobj = { m() {}, n: () => {} };\n",
)

RS = {
    "mixed": """mod outer { pub mod inner { pub fn deep() { fn local() {} } } }
trait T { fn sig(&self); fn dflt(&self) { fn nested() {} } }
struct S;
impl S { fn a(&self) {} }
impl T for S { fn sig(&self) {} }
extern "C" { fn c_fn(); }
macro_rules! m { () => { fn from_macro() {} } }
fn main() { fn nested_in_main() {} let c = || {}; }
""",
    "syntax_error": "fn main( { \n",
    "empty": "// c\n",
}
for k, v in RS.items():
    show("rust/" + k, lambda: RustExtractor("src/lib.rs"), v)

PY = {
    "nested": """import x
@dec
class C:
    def m(self):
        def inner(): pass
        class K:
            def z(self): pass
    async def am(self): pass
    if True:
        def cond(): pass
    else:
        def cond(): pass
def f(): pass
def f(): pass
lam = lambda: 1
""",
    "syntax_error": "def f(:\n  pass\n",
    "empty": "# c\n",
    "docstring_only": '"""doc"""\n',
}
for k, v in PY.items():
    a = show("py-ts/" + k, lambda: PythonTreeSitterExtractor("pkg/m.py"), v)
    b = show("py-ast/" + k, lambda: PythonASTExtractor("pkg/m.py"), v)
    if a and b:
        ra = [
            (o.qualified_name, o.kind, o.owner_ordinal, o.verified_span)
            for o in a.occurrences
        ]
        rb = [
            (o.qualified_name, o.kind, o.owner_ordinal, o.verified_span)
            for o in b.occurrences
        ]
        print("  AST==TS rows:", ra == rb)
