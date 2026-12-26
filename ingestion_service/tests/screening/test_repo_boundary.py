"""#548 (spec 026 FR-001, FR-007, FR-008; SC-008): nothing of a withheld file
reaches a parser, the graph, the inventory, the topology or a log."""

import logging

import pytest

from src.core.codebase import repo_graph_builder
from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.screened_tree import build_screened_tree
from src.core.codebase.service_topology import build_service_topology
from src.core.codebase.structural_inventory import (
    build_structural_inventory,
    inventory_to_graph_dicts,
    walk_all_files,
)

from screening_samples import MARKERS, V

pytestmark = pytest.mark.unit

WITHHELD = {
    "app/settings.py": "credential_detected",
    "web/client.ts": "credential_detected",
    "docs/setup.md": "credential_detected",
    "deploy/server.pem": "secret_file_name",
}


def _leaks(seen: str) -> list[str]:
    return [m for m in (*MARKERS, V) if m.lower() in seen.lower()]


def _screen(planted, tmp_path):
    return build_screened_tree(planted, tmp_path / "screened")


def test_the_copy_holds_only_what_passed(planted, tmp_path):
    tree = _screen(planted, tmp_path)
    assert {w.path: w.reason for w in tree.withheld} == WITHHELD
    for path in WITHHELD:
        assert not (tree.root / path).exists()
    for path in ("app/main.py", "app/util.py", "README.md"):
        assert (tree.root / path).read_bytes() == (planted / path).read_bytes()
    # A type that is never stored stays listed, without its content.
    assert (tree.root / "LICENSE").read_bytes() == b""
    assert not (tree.root / ".env").exists()
    assert tree.eligible == tree.screened == 8


def test_a_local_source_directory_is_only_read(planted, tmp_path):
    before = {p: p.read_bytes() for p in planted.rglob("*") if p.is_file()}
    _screen(planted, tmp_path)
    assert before == {p: p.read_bytes() for p in planted.rglob("*") if p.is_file()}


def test_links_are_not_followed(planted, tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text(f'password = "{V}"\n')
    (planted / "app" / "linked.py").symlink_to(outside)
    tree = _screen(planted, tmp_path)
    copy = tree.root / "app" / "linked.py"
    assert copy.is_symlink() and not copy.exists()


@pytest.mark.parametrize("name", ["a.py", "package.json"])
def test_what_is_not_text_is_left_out_and_listed(planted, tmp_path, name):
    (planted / name).write_bytes(b"\xff\x00")
    tree = _screen(planted, tmp_path)
    assert {w.path: w.reason for w in tree.withheld}[name] == "not_text"
    assert not (tree.root / name).exists()
    assert tree.not_eligible["not_text"] == 1


def test_nothing_of_a_withheld_file_reaches_a_consumer(
    planted, tmp_path, monkeypatch, caplog
):
    parsed: list[str] = []
    for cls in set(repo_graph_builder.EXTRACTORS.values()) | {
        repo_graph_builder._PythonExtractorProxy
    }:
        real = cls.extract

        def recording(self, source, _real=real):
            parsed.append(source)
            return _real(self, source)

        monkeypatch.setattr(cls, "extract", recording)

    caplog.set_level(logging.DEBUG)
    tree = _screen(planted, tmp_path)
    withheld = {w.path for w in tree.withheld}
    graph = RepoGraphBuilder(tree.root, "i", withheld=withheld).build()
    inventory = build_structural_inventory(
        tree.root, set(graph.files), withheld=tree.withheld
    )
    nodes, relationships = inventory_to_graph_dicts(
        "i", inventory, set(graph.files), tree.root
    )
    topology = build_service_topology(
        tree.root, walk_all_files(tree.root), inventory.services, set(graph.entities)
    )

    assert parsed and not _leaks("".join(parsed))
    stored = str(
        [graph.all_entities(), graph.relationships, nodes, relationships,
         inventory.summary_dict(), topology]
    )
    assert not _leaks(stored)
    assert not _leaks(caplog.text)

    gaps = {
        g.path: g.reason for g in inventory.gaps if g.category == "file_not_stored"
    }
    assert gaps == WITHHELD
    by_id = {n["canonical_id"]: n for n in nodes}
    for path in WITHHELD:
        assert by_id[path]["text"] == ""
    assert inventory.summary_dict()["languages"]["typescript"] == 1
