# ingestion_service/tests/codebase/test_symlinks_not_followed.py
"""
#552: repository ingestion does not follow symbolic links.

A repository may hold a link that points outside its checkout. Nothing reached
only through a link may be read or stored.
"""
import json
import os
from pathlib import Path

import pytest

from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.structural_inventory import (
    build_structural_inventory,
    inventory_to_graph_dicts,
    walk_all_files,
)

pytestmark = pytest.mark.unit

OUTSIDE = "OUTSIDE_THE_CHECKOUT"


def _link(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("this machine cannot create symbolic links")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A checkout whose links all point at files beside it."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "code.py").write_text(f"def {OUTSIDE}():\n    pass\n", "utf-8")
    (outside / "notes.md").write_text(f"# {OUTSIDE}\n", "utf-8")
    (outside / "Cargo.toml").write_text(
        f'[package]\nname = "{OUTSIDE}"\n', "utf-8"
    )
    (outside / "compose.yml").write_text(
        f"services:\n  {OUTSIDE}:\n    image: x\n", "utf-8"
    )

    root = tmp_path / "repo"
    root.mkdir()
    (root / "main.py").write_text("def inside():\n    pass\n", "utf-8")
    _link(root / "linked.py", outside / "code.py")
    _link(root / "linked.md", outside / "notes.md")
    _link(root / "Cargo.toml", outside / "Cargo.toml")
    _link(root / "docker-compose.yml", outside / "compose.yml")
    _link(root / "linked_dir", outside, directory=True)
    _link(root / "inside_again.py", root / "main.py")
    return root


def test_graph_holds_nothing_reached_through_a_link(repo: Path):
    graph = RepoGraphBuilder(repo_root=repo, ingestion_id="t").build()

    assert set(graph.files) == {"main.py"}
    assert OUTSIDE not in json.dumps(graph.all_entities(), default=str)


def test_crate_discovery_does_not_read_a_linked_manifest(repo: Path):
    builder = RepoGraphBuilder(repo_root=repo, ingestion_id="t")

    assert builder._discover_crate_roots() == {}
    assert builder._discover_python_project_roots() == ()


def test_inventory_holds_nothing_reached_through_a_link(repo: Path):
    assert [p.name for p in walk_all_files(repo)] == ["main.py"]

    inventory = build_structural_inventory(repo)
    nodes, relationships = inventory_to_graph_dicts(
        "t", inventory, {"main.py"}, repo
    )

    assert OUTSIDE not in json.dumps(inventory.summary_dict(), default=str)
    # Spec 025 FR-005: a linked configuration file is reported, never read.
    assert {
        g.path: g.reason for g in inventory.gaps if g.category == "file_not_stored"
    } == {"Cargo.toml": "symbolic_link", "docker-compose.yml": "symbolic_link"}
    assert nodes == []
    assert relationships == []
