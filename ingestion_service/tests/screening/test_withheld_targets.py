"""#548 T016: code of this repository that screening withheld must not read as
an external dependency (spec 028 FR-050)."""

import pytest

from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.screened_tree import build_screened_tree

from screening_samples import write

pytestmark = pytest.mark.unit

V = "Zq7xPlanted9"
SECRET = f'TOKEN = "{V}"\n\n\nclass Vault:\n    pass\n\n\ndef open_vault():\n    pass\n'


def _graph(tmp_path, files):
    source = write(tmp_path / "s", files)
    tree = build_screened_tree(source, tmp_path / "copy")
    withheld = {w.path for w in tree.withheld}
    return RepoGraphBuilder(tree.root, "i", withheld=withheld).build()


def _edges(graph, kind):
    return {
        (r["from_canonical_id"], r["to_canonical_id"]): r["relationship_metadata"]
        for r in graph.relationships
        if r["relation_type"] == kind
    }


@pytest.mark.parametrize(
    "statement, call",
    [
        ("from pkg.vault import open_vault", "open_vault()"),
        ("from pkg import vault", "vault.open_vault()"),
        ("import pkg.vault", "pkg.vault.open_vault()"),
        ("from .vault import open_vault", "open_vault()"),
    ],
)
def test_python_imports_bind_to_the_withheld_file(tmp_path, statement, call):
    graph = _graph(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/vault.py": SECRET,
            "pkg/use.py": f"{statement}\n\n\ndef go():\n    {call}\n",
        },
    )
    imports = _edges(graph, "IMPORTS")
    assert ("pkg/use.py", "pkg/vault.py") in imports
    assert not [t for _, t in imports if t.startswith("EXTERNAL_MODULE:")]
    ((_, target), metadata), = _edges(graph, "CALL").items()
    assert target.startswith("EXTERNAL_SYMBOL:")  # unresolved, not invented
    assert metadata["target_withheld"] == "pkg/vault.py"
    assert metadata["confidence"] == 0.0


def test_a_base_class_from_a_withheld_file_is_marked(tmp_path):
    graph = _graph(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/vault.py": SECRET,
            "pkg/use.py": (
                "from pkg.vault import Vault\n\n\nclass Mine(Vault):\n    pass\n"
            ),
        },
    )
    ((_, _), metadata), = _edges(graph, "INHERITS").items()
    assert metadata["target_withheld"] == "pkg/vault.py"


def test_a_typescript_import_binds_to_the_withheld_file(tmp_path):
    graph = _graph(
        tmp_path,
        {
            "web/vault.ts": f'export const apiKey = "{V}";\n',
            "web/use.ts": (
                'import { openVault } from "./vault";\n\n'
                "export function go() {\n  openVault();\n}\n"
            ),
        },
    )
    assert ("web/use.ts", "web/vault.ts") in _edges(graph, "IMPORTS")


def test_a_real_dependency_is_still_an_unbound_import(tmp_path):
    graph = _graph(
        tmp_path,
        {"pkg/use.py": "import requests\n\n\ndef go():\n    requests.get()\n"},
    )
    assert ("pkg/use.py", "EXTERNAL_MODULE:requests") in _edges(graph, "IMPORTS")
    ((_, _), metadata), = _edges(graph, "CALL").items()
    assert "target_withheld" not in metadata


def test_a_withheld_project_marker_keeps_local_imports(tmp_path):
    graph = _graph(
        tmp_path,
        {
            "svc/pyproject.toml": f'[tool]\npassword = "{V}"\n',
            "svc/src/__init__.py": "",
            "svc/src/a.py": "from src.b import f\n\n\ndef go():\n    f()\n",
            "svc/src/b.py": "def f():\n    pass\n",
        },
    )
    assert ("svc/src/a.py", "svc/src/b.py") in _edges(graph, "IMPORTS")


def test_the_mark_belongs_to_the_caller_that_imports_it(tmp_path):
    # Placeholders are shared by spelled name, so the mark is per edge.
    graph = _graph(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/vault.py": SECRET,
            "pkg/a.py": (
                "from pkg.vault import open_vault\n\n\n"
                "def go():\n    open_vault()\n"
            ),
            # the same spelling with no import of it
            "pkg/b.py": "def go(pkg):\n    pkg.vault.open_vault()\n",
        },
    )
    marked = {
        source: metadata.get("target_withheld")
        for (source, _), metadata in _edges(graph, "CALL").items()
    }
    assert marked == {"pkg/a.py#go": "pkg/vault.py", "pkg/b.py#go": None}
