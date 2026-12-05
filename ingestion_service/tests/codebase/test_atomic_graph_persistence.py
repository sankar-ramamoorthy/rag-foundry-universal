# ingestion_service/tests/codebase/test_atomic_graph_persistence.py
"""
F-09/F-06 (WP-S3): transactional, bulk graph persistence + per-repo lock.

Acceptance criteria covered (against docker-compose.test.yml Postgres):
- a failed rebuild rolls back completely: the previous graph is intact;
- delete + nodes + relationships commit atomically in one transaction;
- concurrent rebuilds of the same repo serialize on the advisory lock
  and can never interleave destructively (final state is exactly one
  full version, never a mix);
- persistence is bulk: statement count is constant-ish, not per-edge.

Run with DATABASE_URL pointing at the test DB (localhost:5433), e.g.:
  DATABASE_URL=postgresql://...@localhost:5433/ingestion_test \
    ../.venv/Scripts/python.exe -m pytest tests/codebase/ -m integration
"""
import threading
import uuid

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError

from src.core.models import IngestionRequest
from shared.models.document_node import DocumentNode
from shared.models.document_relationship import DocumentRelationship
from src.core.database_session import get_engine, get_sessionmaker
from src.core.status_manager import StatusManager
from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
from src.core.codebase.ir import DeclarationOccurrence

pytestmark = [pytest.mark.integration, pytest.mark.docker]


@pytest.fixture(scope="module")
def ingestion_id():
    """One ingestion_requests row all test nodes can point at (FK)."""
    Session = get_sessionmaker()
    with Session() as s:
        ing = uuid.uuid4()
        StatusManager(s).create_request(
            ingestion_id=ing, source_type="repo", metadata={}
        )
        yield str(ing)
        # Do not strand an accepted fixture row for later admission tests.
        s.query(IngestionRequest).filter_by(ingestion_id=ing).delete()
        s.commit()


@pytest.fixture()
def repo_id():
    """Fresh repo namespace per test; cleaned up afterwards."""
    rid = str(uuid.uuid4())
    yield rid
    Session = get_sessionmaker()
    with Session() as s:
        s.query(DocumentNode).filter_by(repo_id=rid).delete(
            synchronize_session=False
        )
        s.commit()


def _nodes(ingestion_id, count, tag):
    return [
        {
            "canonical_id": f"pkg/{tag}{i}.py",
            "relative_path": f"pkg/{tag}{i}.py",
            "title": tag,
            "doc_type": "code",
            "source": f"pkg/{tag}{i}.py",
            "summary": "",
            "text": f"def {tag}{i}(): pass",
            "ingestion_id": ingestion_id,
        }
        for i in range(count)
    ]


def _chain_rels(nodes):
    return [
        {
            "from_canonical_id": a["canonical_id"],
            "to_canonical_id": b["canonical_id"],
            "relation_type": "CALL",
            "relationship_metadata": {},
        }
        for a, b in zip(nodes, nodes[1:])
    ]


def _graph_state(repo_id):
    """Return ({canonical_id: title}, relationship_count) for the repo."""
    Session = get_sessionmaker()
    with Session() as s:
        rows = (
            s.query(DocumentNode.canonical_id, DocumentNode.title,
                    DocumentNode.document_id)
            .filter(DocumentNode.repo_id == repo_id)
            .all()
        )
        doc_ids = [r.document_id for r in rows]
        rel_count = (
            s.query(DocumentRelationship)
            .filter(DocumentRelationship.from_document_id.in_(doc_ids))
            .count()
            if doc_ids
            else 0
        )
        return {r.canonical_id: r.title for r in rows}, rel_count


def _persist(repo_id, nodes, relationships):
    Session = get_sessionmaker()
    with Session() as s:
        return CodebaseGraphPersistence(session=s).persist_graph(
            repo_id=repo_id, nodes=nodes, relationships=relationships
        )


def test_occurrence_blocks_refresh_atomically(repo_id, ingestion_id):
    nodes = _nodes(ingestion_id, 1, "a")
    path = nodes[0]["canonical_id"]
    nodes[0]["occurrence_coverage"] = {
        "status": "partial", "scope": "methods", "reason": "fixture scope",
    }
    items = [DeclarationOccurrence("Owner", "CLASS", None, (1, 1))]
    items.extend(DeclarationOccurrence("Owner.send", "METHOD", 0, None)
                 for _ in range(64))
    Session = get_sessionmaker()
    with Session() as session:
        writer = CodebaseGraphPersistence(session)
        writer.persist_graph(repo_id, nodes, [], {path: items})
        with session.begin():
            doc = session.query(DocumentNode).filter_by(repo_id=repo_id).one()
            doc_id = doc.document_id
            assert doc.occurrence_count == 65
            blocks = session.execute(text("""
                SELECT entries FROM ingestion_service.declaration_blocks
                WHERE document_id = :doc ORDER BY block_no
            """), {"doc": doc_id}).scalars().all()
            assert [len(b) for b in blocks] == [64, 1]
            assert blocks[1] == [["Owner.send", "METHOD", 0, None]]
        with pytest.raises(ValueError, match="owner"):
            bad = DeclarationOccurrence("lost", "METHOD", 1, None)
            writer.persist_graph(repo_id, nodes, [], {path: [bad]})
        with session.begin():
            assert session.get(DocumentNode, doc_id).occurrence_count == 65
        writer.persist_graph(repo_id, nodes, [], {path: []})
        with session.begin():
            assert session.get(DocumentNode, doc_id).occurrence_count == 0
            assert session.execute(text("""
                SELECT count(*) FROM ingestion_service.declaration_blocks
                WHERE document_id = :doc
            """), {"doc": doc_id}).scalar_one() == 0


# ---------------------------------------------------------------------
# Atomic commit of nodes + relationships
# ---------------------------------------------------------------------

def test_persist_graph_round_trip(repo_id, ingestion_id):
    nodes = _nodes(ingestion_id, 5, "a")
    rels = _chain_rels(nodes)
    rels.append(
        {
            "from_canonical_id": "pkg/a0.py",
            "to_canonical_id": "pkg/ghost.py",  # unknown endpoint
            "relation_type": "CALL",
            "relationship_metadata": {},
        }
    )

    stats = _persist(repo_id, nodes, rels)

    assert stats["nodes"] == 5
    assert stats["relationships"] == 4
    assert stats["skipped_relationships"] == 1

    state, rel_count = _graph_state(repo_id)
    assert set(state) == {f"pkg/a{i}.py" for i in range(5)}
    assert rel_count == 4


def test_rebuild_replaces_previous_graph(repo_id, ingestion_id):
    _persist(repo_id, _nodes(ingestion_id, 5, "a"), [])
    v2 = _nodes(ingestion_id, 3, "b")
    stats = _persist(repo_id, v2, _chain_rels(v2))

    assert stats["deleted"] == 5
    state, rel_count = _graph_state(repo_id)
    assert set(state) == {f"pkg/b{i}.py" for i in range(3)}
    assert rel_count == 2


def test_failed_rebuild_preserves_previous_graph(repo_id, ingestion_id):
    v1 = _nodes(ingestion_id, 4, "a")
    _persist(repo_id, v1, _chain_rels(v1))

    poisoned = _nodes(ingestion_id, 3, "b")
    poisoned.append(dict(poisoned[0]))  # duplicate canonical_id -> uq violation

    # Issue #196: persist_graph moved from plain bulk-insert to an
    # ON CONFLICT DO UPDATE upsert (R1), so a duplicate canonical_id within
    # the same batch now fails as a CardinalityViolation ("cannot affect
    # row a second time") rather than a uq_repo_canonical IntegrityError —
    # still a SQLAlchemyError, still rolled back; the invariant under test
    # (previous graph left intact) is unchanged.
    with pytest.raises(SQLAlchemyError):
        _persist(repo_id, poisoned, [])

    state, rel_count = _graph_state(repo_id)
    assert set(state) == {f"pkg/a{i}.py" for i in range(4)}, (
        "failed rebuild must leave the previous graph intact"
    )
    assert rel_count == 3


# ---------------------------------------------------------------------
# Per-repo advisory lock: concurrent rebuilds never interleave
# ---------------------------------------------------------------------

def test_concurrent_rebuilds_never_interleave(repo_id, ingestion_id):
    version_a = _nodes(ingestion_id, 6, "a")
    version_b = _nodes(ingestion_id, 9, "b")
    errors = []

    def worker(nodes):
        try:
            _persist(repo_id, nodes, _chain_rels(nodes))
        except Exception as exc:  # noqa: BLE001 - recorded for the assert
            errors.append(exc)

    for _ in range(3):  # repeat to give interleaving a chance
        barrier = threading.Barrier(2)

        def run(nodes):
            barrier.wait()
            worker(nodes)

        threads = [
            threading.Thread(target=run, args=(version_a,)),
            threading.Thread(target=run, args=(version_b,)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert not errors, errors
        state, rel_count = _graph_state(repo_id)
        titles = set(state.values())
        assert titles in ({"a"}, {"b"}), f"interleaved graph: {state}"
        if titles == {"a"}:
            assert len(state) == 6 and rel_count == 5
        else:
            assert len(state) == 9 and rel_count == 8


# ---------------------------------------------------------------------
# Bulk persistence: statements scale with batches, not edges
# ---------------------------------------------------------------------

def test_persist_graph_statement_count_is_bulk(repo_id, ingestion_id):
    nodes = _nodes(ingestion_id, 50, "a")
    rels = _chain_rels(nodes)  # 49 edges
    statements = []

    def counter(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = get_engine()
    event.listen(engine, "before_cursor_execute", counter)
    try:
        _persist(repo_id, nodes, rels)
    finally:
        event.remove(engine, "before_cursor_execute", counter)

    # lock + delete + 1 node batch + 1 relationship batch (+ session noise);
    # the old path issued 3 statements per edge (~150 here).
    assert len(statements) <= 10, (
        f"{len(statements)} statements for 50 nodes / 49 edges:\n"
        + "\n".join(statements[:20])
    )


# ---------------------------------------------------------------------
# Issue #199 (ADR-053, Stage B1): provenance classification persists
# through the real upsert chokepoint, not just the pure classifier tests.
# ---------------------------------------------------------------------

def _provenance_by_canonical_id(repo_id):
    Session = get_sessionmaker()
    with Session() as s:
        rows = (
            s.query(DocumentNode.canonical_id, DocumentNode.provenance)
            .filter(DocumentNode.repo_id == repo_id)
            .all()
        )
        return {r.canonical_id: r.provenance for r in rows}


def test_persist_graph_populates_provenance_deterministically(repo_id, ingestion_id):
    nodes = [
        {
            "canonical_id": "tests/test_foo.py",
            "relative_path": "tests/test_foo.py",
            "title": "test_foo",
            "doc_type": "python source",
            "source": "tests/test_foo.py",
            "summary": "",
            "text": "",
            "ingestion_id": ingestion_id,
        },
        {
            "canonical_id": "src/foo.py",
            "relative_path": "src/foo.py",
            "title": "foo",
            "doc_type": "python source",
            "source": "src/foo.py",
            "summary": "",
            "text": "",
            "ingestion_id": ingestion_id,
        },
    ]
    _persist(repo_id, nodes, [])

    provenance = _provenance_by_canonical_id(repo_id)
    assert provenance["tests/test_foo.py"]["role"]["value"] == "test"
    assert provenance["src/foo.py"]["role"]["value"] == "implementation"
    assert provenance["src/foo.py"]["subject"]["value"] == "selected_repository"


def test_reused_node_gets_reclassified_on_rebuild_not_just_new_ones(
    repo_id, ingestion_id
):
    """A canonical_id that survives a rebuild (R1: same document_id kept)
    must still have its provenance recomputed on that rebuild -- this is
    what lets a classifier-version bump reach an unchanged node without
    requiring re-embedding (spec 008 FR-005); persist_graph always
    recomputes on every upsert, reused row or not."""
    node = {
        "canonical_id": "src/bar.py",
        "relative_path": "src/bar.py",
        "title": "bar",
        "doc_type": "python source",
        "source": "src/bar.py",
        "summary": "",
        "text": "",
        "ingestion_id": ingestion_id,
    }
    _persist(repo_id, [node], [])
    first = _provenance_by_canonical_id(repo_id)["src/bar.py"]
    assert first["role"]["value"] == "implementation"

    # Simulate a path-convention change: same canonical_id, now under tests/.
    moved = {**node, "relative_path": "tests/bar.py"}
    _persist(repo_id, [moved], [])
    second = _provenance_by_canonical_id(repo_id)["src/bar.py"]
    assert second["role"]["value"] == "test"
