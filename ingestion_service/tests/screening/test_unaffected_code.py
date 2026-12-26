"""#548 (spec 026 SC-003): code that only names a secret keeps its graph."""

import pytest

from src.core.codebase import screened_run
from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.screened_tree import build_screened_tree

from screening_samples import write

pytestmark = pytest.mark.unit

NAMING = {
    "pkg/__init__.py": "",
    "pkg/auth.py": (
        "import os\n\nfrom pkg.store import check\n\n"
        'PASSWORD_FIELD = "password"\n\n\n'
        "def sign_in(username, password=None):\n"
        '    password = password or os.environ.get("APP_PASSWORD")\n'
        "    return check(username, password)\n"
    ),
    "pkg/store.py": "def check(user, token):\n    return bool(token)\n",
}


def test_the_screened_graph_equals_the_unscreened_one(tmp_path):
    source = write(tmp_path / "s", NAMING)
    tree = build_screened_tree(source, tmp_path / "copy")
    assert tree.withheld == []
    plain = RepoGraphBuilder(source, "i").build()
    screened = RepoGraphBuilder(tree.root, "i").build()
    assert screened.entities == plain.entities
    assert screened.relationships == plain.relationships


def test_the_copy_keeps_the_source_directory_name(tmp_path):
    # A crate with no package name is called after its directory.
    source = write(
        tmp_path / "vault-rs",
        {"Cargo.toml": "[workspace]\n", "src/lib.rs": "pub fn open() {}\n"},
    )
    tree = screened_run.screen(str(source), tmp_path / "run", "i", cloned=False)
    assert tree.root.name == "vault-rs"
    plain = RepoGraphBuilder(source, "i").build()
    assert RepoGraphBuilder(tree.root, "i").build().entities == plain.entities
