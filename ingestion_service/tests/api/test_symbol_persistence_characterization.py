# ingestion_service/tests/api/test_symbol_persistence_characterization.py
"""
Spec 028 (MCP-2), S0 task 1: characterize what a real ingestion produces for
symbol identity, verified line ranges and symbol kind, at three layers:

  1. the entities the real graph builder emits (no database),
  2. the rows the real persistence writes (Postgres),
  3. the graph export the orchestrator consumes (Postgres).

These tests pin CURRENT behaviour so the spec's assumptions are facts, not
readings of the code. Several of the findings below contradict what the spec
first assumed (see specs/028-mcp-structural-navigation/research.md, E8):

  * no node carries a `symbol_path` value: the assembler's entities have no
    such key, persistence reads `node.get("symbol_path")`, so the column is
    NULL for every node of every generation written by the current assembler;
  * `artifact_type` (CLASS, METHOD, ...) exists on the entity but is not
    persisted, so a symbol's kind is not on the stored node;
  * same-named definitions collapse into ONE node and the surviving node's
    verified range is the LAST definition in Python and the FIRST in Java;
  * exported (TypeScript) declarations have no verified range today.

A deliberate behaviour change to any of these must update this file in the
same change, and say why.
"""

import uuid

import pytest

import src.core.models  # noqa: F401  (register IngestionRequest for FK metadata)
from shared.models.document_node import DocumentNode
from src.core import db_utils
from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
from src.core.codebase.identity import build_canonical_id
from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.database_session import get_sessionmaker
from src.core.status_manager import StatusManager

FILES = {
    "pkg/a.py": (
        "import os\n"  # 1
        "from pkg import b\n"  # 2
        "\n"  # 3
        "\n"  # 4
        "class A(b.Base):\n"  # 5
        "    def m(self):\n"  # 6
        "        return helper()\n"  # 7
        "\n"  # 8
        "    def m(self, x):\n"  # 9
        "        return 1\n"  # 10
        "\n"  # 11
        "\n"  # 12
        "def helper():\n"  # 13
        "    return os.getcwd()\n"  # 14
    ),
    "pkg/b.py": "class Base:\n    def m(self):\n        pass\n",
    "README.md": "# Title\n\n## Section\ntext\n",
    "web/app.ts": (
        'import { x } from "./lib";\n'
        "export class Widget {\n"
        "  render(): number { return helper(); }\n"
        "}\n"
        "export function helper(): number { return 1; }\n"
    ),
    "rs/src/lib.rs": (
        "pub struct S;\n"
        "impl S {\n"
        "    pub fn go(&self) -> i32 { util() }\n"
        "}\n"
        "fn util() -> i32 { 1 }\n"
    ),
    "jv/p/Main.java": (
        "package p;\n"
        "public class Main {\n"
        "    public int run() { return 1; }\n"
        "    public int run(int x) { return x; }\n"
        "}\n"
    ),
}

SOURCE_TYPES = {
    "python source",
    "typescript source",
    "javascript source",
    "rust source",
    "java source",
}


@pytest.fixture(scope="module")
def entities(tmp_path_factory):
    root = tmp_path_factory.mktemp("symbol_repo")
    for relative, text in FILES.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    graph = RepoGraphBuilder(repo_root=root, ingestion_id=str(uuid.uuid4())).build()
    return {e["canonical_id"]: e for e in graph.all_entities()}, graph


# --- layer 1: what the real builder emits (no database) -----------------------


def test_no_entity_carries_a_symbol_path_value(entities):
    nodes, _ = entities
    assert nodes, "fixture produced no entities"
    assert [cid for cid, e in nodes.items() if e.get("symbol_path")] == []


def test_artifact_type_is_on_the_entity_but_not_a_persisted_column(entities):
    nodes, _ = entities
    assert nodes["pkg/a.py#A"]["artifact_type"] == "CLASS"
    assert nodes["pkg/a.py#A.m"]["artifact_type"] == "METHOD"
    assert nodes["pkg/a.py#helper"]["artifact_type"] == "FUNCTION"
    assert nodes["pkg/a.py#import:os"]["artifact_type"] == "IMPORT"
    assert nodes["rs/src/lib.rs#S"]["artifact_type"] == "STRUCT"
    assert "artifact_type" not in DocumentNode.__table__.columns
    # a source node's doc_type is its language, never its kind
    assert {nodes[c]["doc_type"] for c in nodes if c.startswith("pkg/a.py")} == {
        "python source"
    }


def test_identity_is_exactly_path_hash_symbol_so_the_symbol_is_derivable(entities):
    """The stored relative path plus the identity construction rule (ADR-031)
    recover the symbol path exactly, for every source node. A derivation that
    cannot be verified by rebuilding the identity must be refused."""
    nodes, _ = entities
    for cid, e in nodes.items():
        if e["doc_type"] not in SOURCE_TYPES:
            continue
        path = e["relative_path"]
        if cid == path:
            assert e["artifact_type"] == "MODULE"
            continue
        assert cid.startswith(path + "#"), cid
        symbol = cid[len(path) + 1 :]
        assert build_canonical_id(path, symbol) == cid
        assert (e["artifact_type"] == "IMPORT") == symbol.startswith("import:")


def test_markdown_and_placeholders_are_distinguishable_by_stored_doc_type(entities):
    nodes, _ = entities
    assert nodes["README.md"]["doc_type"] == "markdown_module"
    assert nodes["README.md#title"]["doc_type"] == "markdown_section"
    placeholders = [e for e in nodes.values() if e["doc_type"] == "external"]
    assert placeholders
    assert all(e["relative_path"] == "" for e in placeholders)
    assert all(
        e["canonical_id"].startswith(("EXTERNAL_SYMBOL:", "EXTERNAL_MODULE:"))
        for e in placeholders
    )


def test_same_named_definitions_collapse_into_one_node_per_language(entities):
    nodes, _ = entities
    py = nodes["pkg/a.py#A.m"]
    assert (py["start_line"], py["end_line"]) == (9, 10)  # the LAST definition
    java = nodes["jv/p/Main.java#Main.run"]
    assert (java["start_line"], java["end_line"]) == (3, 3)  # the FIRST definition
    assert [c for c in nodes if c.endswith("Main.run")] == ["jv/p/Main.java#Main.run"]


def test_exported_typescript_declarations_have_no_verified_range(entities):
    nodes, _ = entities
    for cid in ("web/app.ts#Widget", "web/app.ts#helper"):
        assert nodes[cid]["start_line"] is None and nodes[cid]["end_line"] is None
    assert nodes["web/app.ts#Widget.render"]["start_line"] == 3


def test_edges_are_aggregated_one_record_per_pair_and_type(entities):
    _, graph = entities
    triples = [
        (r["from_canonical_id"], r["to_canonical_id"], r["relation_type"])
        for r in graph.relationships
    ]
    assert len(triples) == len(set(triples))


# --- T002: path, nesting, decorator and line-ending edge cases ------------------

EDGE_FILES = {
    "docs/a#b.py": (
        "import os\n\n\n"  # 1-3
        "def top():\n    return 1\n\n\n"  # 4-5
        "class Outer:\n"  # 8
        "    class Inner:\n"  # 9
        "        def deep(self):\n"  # 10
        "            return top()\n\n"  # 11
        "    def meth(self):\n        return 2\n\n\n"  # 13-14
        "@staticmethod\n"  # 17
        "def decorated():\n    return 3\n"  # 18-19
    ),
    "crlf.py": "def f():\r\n    return g()\r\n\r\n\r\ndef g():\r\n    return 1\r\n",
    "lf.py": "def f():\n    return g()\n\n\ndef g():\n    return 1\n",
}


@pytest.fixture(scope="module")
def edge_entities(tmp_path_factory):
    root = tmp_path_factory.mktemp("edge_repo")
    for relative, text in EDGE_FILES.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))  # exact bytes, CRLF kept
    graph = RepoGraphBuilder(repo_root=root, ingestion_id=str(uuid.uuid4())).build()
    return {e["canonical_id"]: e for e in graph.all_entities()}, graph


def test_a_hash_inside_the_path_does_not_break_identity(edge_entities):
    nodes, _ = edge_entities
    path = "docs/a#b.py"
    assert nodes[path]["relative_path"] == path
    assert nodes[f"{path}#top"]["relative_path"] == path
    for cid, e in nodes.items():
        if e["relative_path"] == path and cid != path:
            symbol = cid[len(path) + 1 :]
            assert build_canonical_id(path, symbol) == cid
    # a split on the first '#' recovers neither the path nor the symbol
    assert f"{path}#top".split("#", 1)[0] == "docs/a"


def test_a_nested_class_method_is_stored_without_its_outer_class(edge_entities):
    """FINDING: the method of a nested class is keyed `Inner.deep`, not
    `Outer.Inner.deep`, although the nested CLASS is keyed `Outer.Inner`. The
    stored identity is authoritative, so structural tools must not assume a
    qualified name is the concatenation of its enclosing definitions."""
    nodes, graph = edge_entities
    path = "docs/a#b.py"
    assert f"{path}#Outer.Inner" in nodes
    assert f"{path}#Inner.deep" in nodes
    assert f"{path}#Outer.Inner.deep" not in nodes
    defines = {
        (r["from_canonical_id"], r["to_canonical_id"])
        for r in graph.relationships
        if r["relation_type"] == "DEFINES"
    }
    assert (f"{path}#Outer.Inner", f"{path}#Inner.deep") in defines
    # a method of a top-level class is qualified as expected
    assert f"{path}#Outer.meth" in nodes


def test_a_decorated_definition_range_starts_at_its_decorator(edge_entities):
    nodes, _ = edge_entities
    node = nodes["docs/a#b.py#decorated"]
    assert (node["start_line"], node["end_line"]) == (17, 19)


def test_a_crlf_checkout_yields_the_same_identities_and_ranges_as_lf(edge_entities):
    nodes, graph = edge_entities
    for name in ("f", "g", ""):
        crlf = nodes["crlf.py" + (f"#{name}" if name else "")]
        lf = nodes["lf.py" + (f"#{name}" if name else "")]
        assert (crlf["start_line"], crlf["end_line"]) == (
            lf["start_line"],
            lf["end_line"],
        )
    calls = {
        (r["from_canonical_id"], r["to_canonical_id"])
        for r in graph.relationships
        if r["relation_type"] == "CALL"
    }
    assert ("crlf.py#f", "crlf.py#g") in calls and ("lf.py#f", "lf.py#g") in calls


# --- layers 2 and 3: real persistence and export (Postgres) --------------------


@pytest.fixture()
def persisted(entities):
    nodes, graph = entities
    repo_id, ingestion_id = str(uuid.uuid4()), str(uuid.uuid4())
    Session = get_sessionmaker()
    with Session() as s:
        manager = StatusManager(s)
        manager.create_request(
            ingestion_id=uuid.UUID(ingestion_id),
            source_type="repo",
            metadata={},
            repo_id=repo_id,
        )
        manager.mark_running(uuid.UUID(ingestion_id))
        manager.mark_completed(uuid.UUID(ingestion_id))
        rows = [{**e, "ingestion_id": ingestion_id} for e in nodes.values()]
        CodebaseGraphPersistence(session=s).persist_graph(
            repo_id=repo_id,
            nodes=rows,
            occurrences=graph.occurrences,
            relationships=graph.relationships,
        )
    yield repo_id, ingestion_id
    with Session() as s:
        s.query(DocumentNode).filter_by(repo_id=repo_id).delete(
            synchronize_session=False
        )
        s.commit()
    with Session() as s:
        from src.core.models import IngestionRequest

        s.query(IngestionRequest).filter_by(repo_id=repo_id).delete(
            synchronize_session=False
        )
        s.commit()


@pytest.mark.integration
@pytest.mark.docker
def test_the_symbol_path_column_is_null_for_every_persisted_node(persisted):
    repo_id, _ = persisted
    with get_sessionmaker()() as s:
        rows = s.query(DocumentNode).filter_by(repo_id=repo_id).all()
    assert rows
    assert [r.canonical_id for r in rows if r.symbol_path is not None] == []


@pytest.mark.integration
@pytest.mark.docker
def test_verified_ranges_are_persisted_and_null_when_unverified(persisted):
    repo_id, _ = persisted
    with get_sessionmaker()() as s:
        rows = {
            r.canonical_id: r for r in s.query(DocumentNode).filter_by(repo_id=repo_id)
        }
    assert (rows["pkg/a.py#A.m"].start_line, rows["pkg/a.py#A.m"].end_line) == (9, 10)
    assert rows["web/app.ts#helper"].start_line is None
    assert rows["EXTERNAL_SYMBOL:os.getcwd"].start_line is None


@pytest.mark.integration
@pytest.mark.docker
def test_the_export_carries_ranges_but_no_symbol_path(persisted):
    """Spec 028 S0 (T003): the export gained `start_line` and `end_line`
    (additive, nullable). It deliberately did NOT gain `symbol_path`: the column
    is never populated and the orchestrator derives the symbol from the stored
    path and identity (research D11)."""
    repo_id, _ = persisted
    export = db_utils.get_full_graph_for_repo(repo_id)
    node = export["nodes"]["pkg/a.py#A.m"]
    assert set(node) == {
        "document_id",
        "canonical_id",
        "relative_path",
        "title",
        "doc_type",
        "provenance",
        "start_line",
        "end_line",
    }
    assert (node["start_line"], node["end_line"]) == (9, 10)
    assert export["nodes"]["web/app.ts#helper"]["start_line"] is None


@pytest.mark.integration
@pytest.mark.docker
def test_graph_size_describes_the_export_it_replaces(persisted):
    """Spec 028 S0 (T004): the size route reports exactly what the export holds."""
    repo_id, ingestion_id = persisted
    export = db_utils.get_full_graph_for_repo(repo_id)
    size = db_utils.get_graph_size_for_repo(repo_id, ingestion_id)
    assert size["ingestion_id"] == ingestion_id
    assert size["generation_status"] == "ready"
    assert size["node_count"] == len(export["nodes"])
    assert size["relationship_count"] == sum(
        len(edges) for edges in export["relationships"].values()
    )
    assert size["node_identity_bytes"] > 0
    assert size["relationship_metadata_bytes"] > 0


@pytest.mark.integration
@pytest.mark.docker
def test_graph_size_refuses_a_generation_that_is_not_the_current_one(persisted):
    repo_id, ingestion_id = persisted
    other = str(uuid.uuid4())
    with pytest.raises(db_utils.GraphGenerationConflict) as raised:
        db_utils.get_graph_size_for_repo(repo_id, other)
    assert raised.value.detail["expected_generation_id"] == other
    assert raised.value.detail["ingestion_id"] == ingestion_id


@pytest.mark.integration
@pytest.mark.docker
def test_graph_size_of_an_unknown_repository_is_zero_and_not_ready():
    size = db_utils.get_graph_size_for_repo(str(uuid.uuid4()))
    assert size["generation_status"] != "ready"
    assert (size["node_count"], size["relationship_count"]) == (0, 0)


@pytest.mark.integration
@pytest.mark.docker
def test_file_content_hashes_selects_every_node_because_symbol_path_is_null(persisted):
    """Separate finding, characterized and NOT changed here: this helper means
    'file-level nodes' by `symbol_path IS NULL`, which today is every node, so
    it returns symbol and placeholder ids with a None hash. Only the 'deleted'
    count in a log line is affected (see codebase_ingest snapshot diff)."""
    repo_id, ingestion_id = persisted
    hashes = db_utils.file_content_hashes(repo_id, ingestion_id)
    assert "pkg/a.py#A.m" in hashes and hashes["pkg/a.py#A.m"] is None
    assert hashes["pkg/a.py"] is not None


@pytest.mark.integration
@pytest.mark.docker
def test_graph_size_http_route_and_conflict(persisted):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from src.api.v1 import graph as graph_module

    app = FastAPI()
    app.include_router(graph_module.router)
    client = TestClient(app)
    repo_id, ingestion_id = persisted

    ok = client.get(f"/graph/repos/{repo_id}/size")
    assert ok.status_code == 200
    body = ok.json()
    assert body["ingestion_id"] == ingestion_id and body["node_count"] > 0

    pinned = client.get(
        f"/graph/repos/{repo_id}/size", params={"expected_generation_id": ingestion_id}
    )
    assert pinned.status_code == 200

    stale = client.get(
        f"/graph/repos/{repo_id}/size",
        params={"expected_generation_id": str(uuid.uuid4())},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "generation_conflict"


@pytest.mark.integration
@pytest.mark.docker
def test_the_database_refuses_a_second_row_for_a_stored_triple(persisted):
    """Corrects research E6: the relationship table carries
    UNIQUE (from_document_id, to_document_id, relation_type)
    (`uq_document_relationship`) and the persister keeps the first record on a
    conflict. A duplicated stored triple therefore cannot arise through
    persistence; the orchestrator's duplicate detection stays as a cheap
    defence in depth for exports built any other way."""
    from sqlalchemy.exc import IntegrityError

    from shared.models.document_relationship import DocumentRelationship

    repo_id, _ = persisted
    with get_sessionmaker()() as s:
        existing = (
            s.query(DocumentRelationship)
            .filter_by(repo_id=repo_id, relation_type="CALL")
            .first()
        )
        assert existing is not None
        s.add(
            DocumentRelationship(
                repo_id=repo_id,
                from_document_id=existing.from_document_id,
                to_document_id=existing.to_document_id,
                relation_type="CALL",
                relationship_metadata={"call_sites": [999]},
            )
        )
        with pytest.raises(IntegrityError) as raised:
            s.commit()
        assert "uq_document_relationship" in str(raised.value)
        s.rollback()
