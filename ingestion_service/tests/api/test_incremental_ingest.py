# ingestion_service/tests/api/test_incremental_ingest.py
"""
Issue #196, Phase 3 (US1): incremental re-ingestion end to end, through
the real `_background_ingest_repo` orchestration (not just the
persistence layer, which Phase 2's Foundational tests already cover)
against real Postgres and a real vector_store_service process.

T014: an unchanged file's document_id/vectors are reused, not
re-embedded, and re-tagged to the new generation.
T015: FR-006 -- a content-hash match with a different chunking_config_
version or embedding_config_version forces re-embedding anyway.
T016: FR-005 -- a non-`completed` prior generation performs a full
ingestion.
T017: FR-005a -- force_full_rebuild bypasses reuse even with a valid
prior generation, and still records parent_generation_id.

Run with DATABASE_URL pointing at the test DB (localhost:5433), e.g.:
  DATABASE_URL=postgresql://...@localhost:5433/ingestion_test \
    ../.venv/Scripts/python.exe -m pytest \
    tests/api/test_incremental_ingest.py -m integration
"""
import json
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from sqlalchemy import text

from src.api.v1 import codebase_ingest as api
from src.core.database_session import get_sessionmaker, get_engine
from src.core.status_manager import StatusManager
from src.core.models import IngestionRequest
from shared.models.document_node import DocumentNode
from src.core.pipeline import IngestionPipeline
from src.core.http_vectorstore import HttpVectorStore
from src.core.codebase.identity import build_repo_id

pytestmark = [pytest.mark.integration, pytest.mark.docker]


@pytest.fixture(scope="module")
def vector_http_url():
    """Real vector_store_service process, mirroring test_artifact_paging.py."""
    engine = get_engine()
    assert engine.url.database and engine.url.database.endswith("_test"), (
        "HTTP durability tests require an isolated *_test database"
    )
    root = Path(__file__).resolve().parents[3]
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        port = reserved.getsockname()[1]
    env = {
        **os.environ,
        "DATABASE_URL": engine.url.render_as_string(hide_password=False),
        "PYTHONPATH": os.pathsep.join([str(root), str(root / "vector_store_service")]),
        "EMBEDDING_PROVIDER": "mock",
        "VECTOR_DIMENSION": "1024",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "src.api.v1.main:app",
            "--host", "127.0.0.1", "--port", str(port),
        ],
        cwd=root / "vector_store_service",
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            assert process.poll() is None, (
                "Isolated vector service exited during startup"
            )
            try:
                if requests.get(url + "/health", timeout=0.5).status_code == 200:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.1)
        else:
            pytest.fail("Isolated vector HTTP service failed to become healthy")
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


@pytest.fixture()
def repo_id(tmp_path):
    # repo_id is a pure function of the source path (build_repo_id),
    # recomputed internally by _background_ingest_repo -- it must match
    # exactly, so it is derived here rather than an arbitrary UUID.
    rid = build_repo_id(str(tmp_path))
    yield rid
    Session = get_sessionmaker()
    with Session() as s:
        s.query(DocumentNode).filter_by(repo_id=rid).delete(synchronize_session=False)
        s.commit()
    with Session() as s:
        s.query(IngestionRequest).filter_by(repo_id=rid).delete(
            synchronize_session=False
        )
        s.commit()


def _write_repo(root: Path, touch_body: str):
    (root / "keep.py").write_text(
        "def keep():\n    return 1\n", encoding="utf-8",
    )
    (root / "touch.py").write_text(touch_body, encoding="utf-8")


def _counting_embedder():
    embedded_canonical_ids: set[str] = set()

    def _embed(chunks):
        for chunk in chunks:
            cid = chunk.metadata.get("canonical_id")
            if cid:
                embedded_canonical_ids.add(cid)
        return [[0.0] * 1024 for _ in chunks]

    embedder = Mock()
    embedder.embed.side_effect = _embed
    return embedder, embedded_canonical_ids


def _run_ingestion(
    monkeypatch, vector_http_url, repo_path, repo_id, ingestion_id,
    *, force_full_rebuild=False, embedder=None,
):
    Session = get_sessionmaker()
    with Session() as s:
        StatusManager(s).create_request(
            ingestion_id=ingestion_id, source_type="repo", metadata={},
            repo_id=repo_id,
        )

    if embedder is None:
        embedder, _ = _counting_embedder()

    store = HttpVectorStore(vector_http_url)
    pipeline = IngestionPipeline(
        validator=Mock(), embedder=embedder, vector_store=store,
    )
    monkeypatch.setattr(api, "_build_pipeline", lambda provider: pipeline)

    api._background_ingest_repo(
        ingestion_id, None, str(repo_path), "mock", force_full_rebuild,
    )


def _request_row(ingestion_id):
    Session = get_sessionmaker()
    with Session() as s:
        return s.get(IngestionRequest, ingestion_id)


def _document_id(repo_id, canonical_id):
    Session = get_sessionmaker()
    with Session() as s:
        row = (
            s.query(DocumentNode)
            .filter_by(repo_id=repo_id, canonical_id=canonical_id)
            .one()
        )
        return row.document_id


def _vector_ingestion_ids(document_id):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            text(
                "SELECT ingestion_id FROM ingestion_service.vector_chunks "
                "WHERE document_id = :document_id"
            ),
            {"document_id": document_id},
        ).all()
        return {str(r[0]) for r in rows}


def test_java_occurrence_lifecycle_through_ingest_worker(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    from src.core.declaration_navigation import read_declarations
    from src.core.source_navigation import NavigationError

    source_file = tmp_path / "Sample.java"
    source_file.write_text(
        "class Sample {\n void send(int x) {}\n void send(String x) {}\n}\n"
    )
    # Keep the repository ready after its Java file is deleted.
    (tmp_path / "keep.py").write_text("def keep(): pass\n")

    def ingest():
        generation = uuid.uuid4()
        embedder, embedded = _counting_embedder()
        _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, generation,
                       embedder=embedder)
        assert _request_row(generation).status == "completed"
        return str(generation), embedded

    first, _ = ingest()
    doc = _document_id(repo_id, "Sample.java#Sample.send")
    page = read_declarations(repo_id, first, source_file.name)
    methods = page["occurrences"][1:]
    assert [m["qualified_name"] for m in methods] == ["Sample.send"] * 2
    assert [m["start_line"] for m in methods] == [2, 3]
    assert [m["owner_ordinal"] for m in methods] == [0, 0]

    second, embedded = ingest()
    assert "Sample.java#Sample.send" not in embedded
    assert _document_id(repo_id, "Sample.java#Sample.send") == doc
    assert _vector_ingestion_ids(doc) == {second}
    assert read_declarations(repo_id, second, source_file.name)["occurrences"] == (
        page["occurrences"]
    )
    source_file.write_text("class Sample {\n void send(int x) {}\n}\n")
    third, _ = ingest()
    assert len(read_declarations(repo_id, third, source_file.name)["occurrences"]) == 2
    moved = source_file.with_name("Moved.java")
    source_file.rename(moved)
    fourth, _ = ingest()
    assert len(read_declarations(repo_id, fourth, moved.name)["occurrences"]) == 2
    with pytest.raises(NavigationError) as exc:
        read_declarations(repo_id, fourth, source_file.name)
    assert exc.value.status == 404
    moved.unlink()
    last, _ = ingest()
    with pytest.raises(NavigationError) as exc:
        read_declarations(repo_id, last, moved.name)
    assert exc.value.status == 404


def test_multilingual_occurrence_readback(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    from src.core.declaration_navigation import read_declarations

    root = Path(__file__).resolve().parents[3]
    fixture = root / "DOCS/evaluations/declaration-survival"
    cases = json.loads((fixture / "fixture.json").read_text())
    owners = {"sample.rs": [None, 0, None, 2], "sample.ts": [None, 0, None],
              "sample.js": [None, 0, None], "sample.py": [None, 0, None, 2, None, 4, 5]}
    for path in owners:
        (tmp_path / path).write_text("\n".join(cases[path]["lines"]) + "\n")
    generation = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, generation)
    assert _request_row(generation).status == "completed"
    for path, expected_owners in owners.items():
        page = read_declarations(repo_id, str(generation), path)
        rows = page["occurrences"]
        observed = [[r["qualified_name"], r["start_line"], r["end_line"]] for r in rows]
        assert observed == cases[path]["expected"]
        assert [r["owner_ordinal"] for r in rows] == expected_owners
        assert page["coverage"] == "partial"


def _vector_source_metadata(document_id):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            text(
                "SELECT source_metadata FROM ingestion_service.vector_chunks "
                "WHERE document_id = :document_id"
            ),
            {"document_id": document_id},
        ).all()
        return [r[0] for r in rows]


# ---------------------------------------------------------------------
# T014: unchanged file reuses document_id + vectors, no re-embed, re-tagged
# ---------------------------------------------------------------------

def test_unchanged_file_reuses_vectors_and_retags(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    req1 = _request_row(id1)
    assert req1.status == "completed"
    assert req1.is_incremental is False  # no prior generation

    keep_doc_id = _document_id(repo_id, "keep.py")
    assert _vector_ingestion_ids(keep_doc_id) == {str(id1)}

    # Edit touch.py only; keep.py's bytes are untouched.
    (tmp_path / "touch.py").write_text("def touch():\n    return 2\n", encoding="utf-8")

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )
    req2 = _request_row(id2)
    assert req2.status == "completed"
    assert req2.is_incremental is True
    assert str(req2.parent_generation_id) == str(id1)

    assert "keep.py" not in embedded_ids and "keep.py#keep" not in embedded_ids, (
        "an unchanged file must not be re-embedded"
    )
    assert "touch.py" in embedded_ids or "touch.py#touch" in embedded_ids, (
        "the changed file must be re-embedded"
    )

    # document_id stability (R1) + FR-007b: same document_id, vectors
    # re-tagged to the new generation, not deleted and re-created.
    assert _document_id(repo_id, "keep.py") == keep_doc_id
    assert _vector_ingestion_ids(keep_doc_id) == {str(id2)}


# ---------------------------------------------------------------------
# Issue #199 (Stage B2 incremental-reuse fix): a reused (not re-embedded)
# artifact's vector-level provenance must still track the current
# classifier's output, exactly like DocumentNode.provenance already does
# (Stage B1). Root cause found via a real production incremental ingest
# (see DOCS/test_results/2026-09-19-stage-c-authority-aware-sufficiency.md's
# follow-up note): the reuse path retagged ingestion_id but never touched
# source_metadata, so /v1/rag's manifest silently read stale/unknown
# provenance for anything an incremental generation didn't re-embed.
# ---------------------------------------------------------------------

def test_reused_vector_provenance_refreshed_without_reembed(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)

    keep_doc_id = _document_id(repo_id, "keep.py")
    original_metadata = _vector_source_metadata(keep_doc_id)
    assert original_metadata, "keep.py must have persisted vector rows"
    original_provenance = original_metadata[0]["provenance"]
    assert original_provenance["role"]["value"] == "implementation"
    original_canonical_id = original_metadata[0]["canonical_id"]

    # Edit touch.py only; keep.py's bytes stay untouched, so it is reuse-
    # eligible on the next generation -- exactly the path that skipped
    # provenance entirely before this fix.
    (tmp_path / "touch.py").write_text("def touch():\n    return 2\n", encoding="utf-8")

    # Simulate a classifier-version bump (spec 008 FR-005): keep.py's
    # bytes/path/doc_type are unchanged, but the classifier's output for
    # it is different now.
    bumped_provenance = {
        "role": {"value": "test", "basis": "simulated-classifier-v2"},
        "subject": {"value": "selected_repository", "basis": None},
        "derivation": {"status": "source"},
        "validity": {"declared_status": "unknown"},
        "classification": {
            "schema_version": "provenance-v1",
            "classifier_version": "simulated-v2",
            "scope": "artifact",
        },
    }
    from src.api.v1 import codebase_ingest as codebase_ingest_module
    from src.core.codebase import codebase_persistence as codebase_persistence_module

    # Both modules import classify_node independently (persist_graph's
    # DocumentNode-level recompute and codebase_ingest's chunk/reuse-path
    # recompute are separate call sites by design -- see B1/B2) -- patch
    # both so this test simulates one consistent classifier-version bump
    # across the whole pipeline, not a contradiction between the two.
    monkeypatch.setattr(
        codebase_ingest_module, "classify_node", lambda *a, **k: bumped_provenance
    )
    monkeypatch.setattr(
        codebase_persistence_module, "classify_node", lambda *a, **k: bumped_provenance
    )

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )

    # No re-embed for the reused artifact -- the fix must not have
    # started re-chunking/re-embedding to refresh provenance.
    assert "keep.py" not in embedded_ids and "keep.py#keep" not in embedded_ids

    # DocumentNode.provenance (Stage B1) was always going to pick this up
    # (persist_graph recomputes on every upsert) -- confirmed as a sanity
    # baseline, not the regression this test targets.
    Session = get_sessionmaker()
    with Session() as s:
        keep_node = s.get(DocumentNode, keep_doc_id)
        assert keep_node.provenance == bumped_provenance

    refreshed_metadata = _vector_source_metadata(keep_doc_id)
    assert refreshed_metadata, "reused rows must still exist (no delete/re-insert)"
    for row in refreshed_metadata:
        assert row["provenance"] == bumped_provenance, (
            "reused vector row's source_metadata.provenance must be "
            "refreshed to the current classifier's output without a "
            "re-embed"
        )
        # Every other source_metadata key survives the patch untouched.
        assert row["canonical_id"] == original_canonical_id


# ---------------------------------------------------------------------
# T015: FR-006 -- a chunking/embedding config change forces full re-embed
# ---------------------------------------------------------------------

def test_config_version_mismatch_forces_full_reembed(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)

    # Nothing about the files changes -- only the chunking config "version".
    monkeypatch.setattr(api.ChunkerFactory, "VERSION", "heuristic-v2-test")

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )
    req2 = _request_row(id2)
    assert req2.is_incremental is True  # a valid prior generation still exists

    assert "keep.py" in embedded_ids, (
        "a chunking_config_version mismatch must force re-embedding for "
        "EVERY file, including ones whose content didn't change"
    )
    assert "touch.py" in embedded_ids


# ---------------------------------------------------------------------
# CI-06 (#337): vectors built under the legacy embedding-input contract
# (heuristic-v1 chunks cut to 800 chars by the embedder) are never reused.
# ---------------------------------------------------------------------

def test_legacy_input_contract_generation_is_fully_reembedded(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    req1 = _request_row(id1)
    assert req1.chunking_config_version == api.ChunkerFactory.VERSION
    assert req1.embedding_config_version.endswith(f":{api.EMBEDDING_INPUT_CONTRACT}")

    # Make generation 1 look exactly like one built before CI-06.
    _mark_legacy_contract(id1)

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )
    req2 = _request_row(id2)
    assert req2.status == "completed" and req2.is_incremental is True
    assert "keep.py" in embedded_ids and "touch.py" in embedded_ids, (
        "unchanged files built under the legacy contract must be re-embedded"
    )
    # Fresh vectors exist for generation 2 (superseded-generation cleanup is
    # best-effort and not under test here).
    keep_doc_id = _document_id(repo_id, "keep.py")
    assert str(id2) in _vector_ingestion_ids(keep_doc_id)

    # Generation 2 is current-contract: an unchanged re-run reuses it again.
    id3 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id3, embedder=embedder,
    )
    assert "keep.py" not in embedded_ids and "touch.py" not in embedded_ids


def _vector_generations(document_id):
    """Ingestion id of every vector row for a document, one entry per row."""
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            text(
                "SELECT ingestion_id FROM ingestion_service.vector_chunks "
                "WHERE document_id = :document_id"
            ),
            {"document_id": document_id},
        ).all()
        return sorted(str(r[0]) for r in rows)


def _mark_legacy_contract(ingestion_id):
    Session = get_sessionmaker()
    with Session() as s:
        row = s.get(IngestionRequest, ingestion_id)
        settings = api.get_settings()
        row.chunking_config_version = "heuristic-v1"
        # The deployed pre-CI-06 identity: provider and model only.
        row.embedding_config_version = (
            f"{settings.EMBEDDING_PROVIDER}:{settings.OLLAMA_EMBED_MODEL}"
        )
        s.commit()


def _fail_superseded_cleanup(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("injected superseded-generation cleanup failure")

    monkeypatch.setattr(api.db_utils, "superseded_ingestion_ids_for_repo", fail)


def test_failed_cleanup_never_mixes_generations_on_reuse(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    """CI-06 review R2 (#337), with one embedding contract throughout:
    G1 fresh -> G2 re-embeds a changed file while cleanup of G1 fails ->
    G3 reuses that file unchanged. Only G2's rows may become G3's rows; the
    stale G1 rows (obsolete source text) must stay G1 and remain removable."""
    _write_repo(tmp_path, "def touch():\n    return 1\n")
    _fail_superseded_cleanup(monkeypatch)

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    touch_doc_id = _document_id(repo_id, "touch.py")
    stale_rows = _vector_generations(touch_doc_id)
    assert stale_rows and set(stale_rows) == {str(id1)}

    # G2: touch.py changes, so it is re-embedded under the same document_id.
    (tmp_path / "touch.py").write_text(
        "def touch():\n    return 2\n", encoding="utf-8"
    )
    id2 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id2)
    assert _request_row(id2).status == "completed"
    assert _document_id(repo_id, "touch.py") == touch_doc_id
    after_g2 = _vector_generations(touch_doc_id)
    # Cleanup failed, so G1's obsolete rows coexist with G2's for one document.
    assert after_g2.count(str(id1)) == len(stale_rows)
    current_rows = after_g2.count(str(id2))
    assert current_rows > 0

    # G3: nothing changes; touch.py is reused from G2.
    id3 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id3, embedder=embedder,
    )
    req3 = _request_row(id3)
    assert req3.status == "completed" and req3.is_incremental is True
    assert "touch.py" not in embedded_ids and "touch.py#touch" not in embedded_ids

    after_g3 = _vector_generations(touch_doc_id)
    assert after_g3.count(str(id3)) == current_rows, (
        "only the expected prior generation's rows may join the new generation"
    )
    assert after_g3.count(str(id1)) == len(stale_rows), "stale rows were relabeled"
    assert str(id2) not in after_g3

    # Generation-scoped deletion of G1 now removes exactly the stale rows.
    HttpVectorStore(vector_http_url).delete_by_ingestion_id(str(id1))
    assert _vector_generations(touch_doc_id) == [str(id3)] * current_rows


def test_reusable_artifact_without_prior_vectors_is_embedded(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    """Reuse is verified: an unchanged-file artifact with no vectors in the
    prior generation is embedded instead of completing without vectors."""
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    keep_doc_id = _document_id(repo_id, "keep.py")
    Session = get_sessionmaker()
    with Session() as s:
        s.execute(
            text(
                "DELETE FROM ingestion_service.vector_chunks "
                "WHERE document_id = :document_id"
            ),
            {"document_id": keep_doc_id},
        )
        s.commit()

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )
    req2 = _request_row(id2)
    assert req2.status == "completed" and req2.is_incremental is True
    assert "keep.py" in embedded_ids
    assert set(_vector_generations(keep_doc_id)) == {str(id2)}


# ---------------------------------------------------------------------
# T016: FR-005 -- prior generation not completed -> full ingestion
# ---------------------------------------------------------------------

def test_non_completed_prior_generation_performs_full_ingestion(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    # A prior attempt that never completed (still "running").
    stuck_id = uuid.uuid4()
    Session = get_sessionmaker()
    with Session() as s:
        StatusManager(s).create_request(
            ingestion_id=stuck_id, source_type="repo", metadata={}, repo_id=repo_id,
        )
        StatusManager(s).mark_running(stuck_id)

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )
    req2 = _request_row(id2)
    assert req2.is_incremental is False
    assert "keep.py" in embedded_ids
    assert "touch.py" in embedded_ids


# ---------------------------------------------------------------------
# T017: FR-005a -- force_full_rebuild bypasses reuse, still records lineage
# ---------------------------------------------------------------------

def test_force_full_rebuild_bypasses_reuse_but_records_parent(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")

    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)

    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2,
        embedder=embedder, force_full_rebuild=True,
    )
    req2 = _request_row(id2)

    assert req2.is_incremental is False, (
        "force_full_rebuild must bypass reuse classification entirely"
    )
    assert str(req2.parent_generation_id) == str(id1), (
        "parent_generation_id records lineage regardless of "
        "force_full_rebuild -- it is not a reuse opt-out"
    )
    assert "keep.py" in embedded_ids, (
        "force_full_rebuild must re-embed every file, even unchanged ones"
    )


# ---------------------------------------------------------------------
# Issue #416 WP4: a reused artifact gains window ranges without a re-embed.
# Vectors written before window ranges existed are simulated by stripping the
# range keys after the first generation. The reuse path must patch them back,
# digest-verified, leaving text, vectors and ordinals exactly as they were.
# ---------------------------------------------------------------------

LEGACY_REASON = "line span not persisted at ingestion"
LOCATION_KEYS = ("start_line", "end_line", "range_reason")


def _keep_document_ids(repo_id):
    return [
        _document_id(repo_id, "keep.py"),
        _document_id(repo_id, "keep.py#keep"),
    ]


def _vector_rows(document_id):
    Session = get_sessionmaker()
    with Session() as s:
        rows = s.execute(
            text(
                "SELECT chunk_index, chunk_text, vector::text, chunk_id, "
                "ingestion_id::text, source_metadata FROM "
                "ingestion_service.vector_chunks WHERE document_id = :d "
                "ORDER BY chunk_index"
            ),
            {"d": document_id},
        ).all()
        return [tuple(r) for r in rows]


def _make_legacy(document_ids):
    """Rewrite the stored location metadata as a pre-#416 vector had it."""
    Session = get_sessionmaker()
    with Session() as s:
        s.execute(
            text(
                "UPDATE ingestion_service.vector_chunks SET source_metadata = "
                "(source_metadata - 'start_line' - 'end_line' - 'range_reason') "
                "|| CAST(:legacy AS jsonb) WHERE document_id = ANY(:ids)"
            ),
            {"legacy": '{"range_reason": "%s"}' % LEGACY_REASON,
             "ids": list(document_ids)},
        )
        s.commit()


def _without_location(metadata):
    return {k: v for k, v in metadata.items() if k not in LOCATION_KEYS}


def test_reuse_attaches_ranges_to_legacy_vectors_without_reembed(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")
    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)

    docs = _keep_document_ids(repo_id)
    first = {d: _vector_rows(d) for d in docs}
    assert all(first[d] for d in docs)
    # The first generation already tags windows with ranges (WP2).
    original = {
        d: [(r[5].get("start_line"), r[5].get("end_line")) for r in first[d]]
        for d in docs
    }
    assert all(a is not None for d in docs for a, _ in original[d])
    _make_legacy(docs)
    assert all(
        "start_line" not in r[5] and r[5]["range_reason"] == LEGACY_REASON
        for d in docs for r in _vector_rows(d)
    )

    (tmp_path / "touch.py").write_text("def touch():\n    return 2\n", encoding="utf-8")
    id2 = uuid.uuid4()
    embedder, embedded_ids = _counting_embedder()
    _run_ingestion(
        monkeypatch, vector_http_url, tmp_path, repo_id, id2, embedder=embedder,
    )

    assert "keep.py" not in embedded_ids and "keep.py#keep" not in embedded_ids
    # The run's final result says the ranges were patched, not just reused.
    progress = _request_row(id2).ingestion_metadata["embed_progress"]
    assert progress["ranges_outcome"] == "patched"
    assert progress["ranges_patched"] == progress["ranges_requested"] > 0
    assert progress["ranges_skipped"] == 0 and progress["ranges_retried_batches"] == 0
    for d in docs:
        after = _vector_rows(d)
        assert len(after) == len(first[d])
        for old, new in zip(first[d], after):
            # Text, ordinal, chunk id and vector are exactly what they were.
            assert (old[0], old[1], old[2], old[3]) == (new[0], new[1], new[2], new[3])
            assert new[4] == str(id2)  # moved to the new generation
            assert _without_location(new[5]) == _without_location(old[5])
        assert [(r[5].get("start_line"), r[5].get("end_line")) for r in after] == (
            original[d]
        )
        assert all("range_reason" not in r[5] for r in after)


def test_reuse_skips_a_passage_whose_digest_does_not_match(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    _write_repo(tmp_path, "def touch():\n    return 1\n")
    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)

    module_doc, function_doc = _keep_document_ids(repo_id)
    _make_legacy([module_doc, function_doc])
    Session = get_sessionmaker()
    # The stored passage is no longer the window ingestion recomputes.
    with Session() as s:
        s.execute(
            text(
                "UPDATE ingestion_service.vector_chunks SET chunk_text = 'tampered' "
                "WHERE document_id = :d"
            ),
            {"d": module_doc},
        )
        s.commit()
    tampered_before = _vector_rows(module_doc)

    (tmp_path / "touch.py").write_text("def touch():\n    return 2\n", encoding="utf-8")
    id2 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id2)
    assert _request_row(id2).status == "completed"
    # Reuse succeeded, but the result says the patching was only partial.
    progress = _request_row(id2).ingestion_metadata["embed_progress"]
    assert progress["ranges_outcome"] == "partial"
    assert progress["ranges_skipped"] >= 1
    assert progress["ranges_patched"] + progress["ranges_skipped"] == (
        progress["ranges_requested"]
    )

    # The mismatched passage was still reused (moved), but its metadata and text
    # are exactly as they were: no range was attached to a passage that is not
    # the window the range was computed for.
    tampered_after = _vector_rows(module_doc)
    assert len(tampered_after) == len(tampered_before)
    for old, new in zip(tampered_before, tampered_after):
        assert (old[0], old[1], old[2], old[3], old[5]) == (
            new[0], new[1], new[2], new[3], new[5])
        assert new[4] == str(id2)
    # The other artifact in the same ingestion was patched.
    assert all(r[5].get("start_line") for r in _vector_rows(function_doc))


# ---------------------------------------------------------------------
# Issue #416 live finding: a failure between retag requests must not leave a
# partially promoted generation eligible for serving. Each retag request is
# atomic in the vector store, but a run is many requests; the generation is
# promoted only when the whole run is marked `completed`. A run that dies
# midway is `failed`, nothing is served from it, and the next run is a full
# ingestion (its prior generation did not complete), which leaves one
# consistent generation with no duplicated vectors.
# ---------------------------------------------------------------------

def test_failure_between_retag_requests_is_never_servable_and_recovers_by_full_run(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    from src.core import db_utils

    _write_repo(tmp_path, "def touch():\n    return 1\n")
    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    docs = _keep_document_ids(repo_id)
    first_counts = {d: len(_vector_rows(d)) for d in docs}
    assert db_utils.resolve_current_generation(repo_id) == str(id1)

    (tmp_path / "touch.py").write_text("def touch():\n    return 2\n", encoding="utf-8")
    original = HttpVectorStore._post_retag
    calls = {"n": 0}

    def times_out_on_the_second_request(self, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise requests.Timeout("read timed out")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(HttpVectorStore, "RETAG_BATCH_SIZE", 1)  # one doc per request
    monkeypatch.setattr(HttpVectorStore, "_post_retag", times_out_on_the_second_request)
    id2 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id2)

    # The first request committed, the second did not: a split generation exists
    # physically, and it must not be servable.
    assert calls["n"] == 2
    assert _request_row(id2).status == "failed"
    generations = {g for d in docs for g in _vector_ingestion_ids(d)}
    assert generations == {str(id1), str(id2)}, (
        f"generations on the reused documents: {sorted(generations)}; "
        f"id1={id1} id2={id2}; per document: "
        f"{ {d: sorted(_vector_ingestion_ids(d)) for d in docs} }"
    )
    assert db_utils.resolve_current_generation(repo_id) is None
    assert db_utils.generation_status(repo_id) == "failed"

    # Recovery: the next run sees no completed prior generation, so it is a full
    # ingestion, and ends with one consistent generation and no duplicates.
    monkeypatch.setattr(HttpVectorStore, "_post_retag", original)
    id3 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id3)
    assert _request_row(id3).status == "completed"
    assert _request_row(id3).is_incremental is False
    assert db_utils.resolve_current_generation(repo_id) == str(id3)
    # Rows of older generations may linger here: their best-effort cleanup call
    # needs the production service hostname, which this test process cannot
    # resolve. They are not served; what matters is the current generation.
    for d in docs:
        current = [r for r in _vector_rows(d) if r[4] == str(id3)]
        assert len(current) == first_counts[d]
        assert len({r[0] for r in current}) == len(current)  # no duplicate ordinals


def test_declarations_are_fenced_when_the_worker_fails_after_the_graph_commit(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    """WP1b: the real worker commits the new graph and its occurrence blocks,
    then fails before readiness. Neither generation may serve declarations;
    a full recovery run serves the current inventory with no orphan blocks."""
    from src.core.declaration_navigation import read_declarations
    from src.core.source_navigation import NavigationError

    java = tmp_path / "Sample.java"
    java.write_text("class Sample {\n void a() {}\n}\n")
    (tmp_path / "keep.py").write_text("def keep(): pass\n")
    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    assert _request_row(id1).status == "completed"
    assert len(read_declarations(repo_id, str(id1), "Sample.java")["occurrences"]) == 2

    java.write_text("class Sample {\n void a() {}\n void b() {}\n}\n")
    original = HttpVectorStore._post_retag

    def fail_before_readiness(self, *args, **kwargs):
        raise requests.Timeout("injected failure after the graph commit")

    monkeypatch.setattr(HttpVectorStore, "_post_retag", fail_before_readiness)
    id2 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id2)
    assert _request_row(id2).status == "failed"

    # The graph transaction committed, so the new generation's blocks exist ...
    Session = get_sessionmaker()
    with Session() as s:
        stored = s.execute(
            text(
                "SELECT occurrence_count FROM ingestion_service.document_nodes "
                "WHERE repo_id = :repo AND canonical_id = 'Sample.java'"
            ),
            {"repo": repo_id},
        ).scalar_one()
    assert stored == 3
    # ... but neither generation is servable.
    for generation in (id1, id2):
        with pytest.raises(NavigationError) as exc:
            read_declarations(repo_id, str(generation), "Sample.java")
        assert exc.value.body["error_code"] == "GENERATION_UNAVAILABLE"

    monkeypatch.setattr(HttpVectorStore, "_post_retag", original)
    id3 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id3)
    assert _request_row(id3).status == "completed"
    page = read_declarations(repo_id, str(id3), "Sample.java")
    assert [o["qualified_name"] for o in page["occurrences"]] == [
        "Sample", "Sample.a", "Sample.b",
    ]
    with Session() as s:
        orphans = s.execute(
            text(
                "SELECT count(*) FROM ingestion_service.declaration_blocks b "
                "LEFT JOIN ingestion_service.document_nodes d USING (document_id) "
                "WHERE d.document_id IS NULL"
            )
        ).scalar_one()
    assert orphans == 0


def test_competing_ingest_and_delete_are_refused_while_a_failing_attempt_owns_the_repo(
    monkeypatch, vector_http_url, repo_id, tmp_path,
):
    """#471: while an attempt holds ownership and fails after its graph commit,
    a competing ingest and a competing delete are refused without side effects,
    declarations stay fenced, and a recovery run is admitted once the failed
    attempt has released ownership."""
    from src.core.declaration_navigation import read_declarations
    from src.core.ingestion_ownership import (
        AdmissionBusy, RepositoryBusy, reserve_ingestion, reserve_repo_mutation,
    )
    from src.core.source_navigation import NavigationError

    (tmp_path / "Sample.java").write_text("class Sample {\n void a() {}\n}\n")
    (tmp_path / "keep.py").write_text("def keep(): pass\n")
    id1 = uuid.uuid4()
    _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id1)
    assert _request_row(id1).status == "completed"

    (tmp_path / "Sample.java").write_text(
        "class Sample {\n void a() {}\n void b() {}\n}\n"
    )
    engine = get_engine()
    Session = get_sessionmaker()

    def state():
        with Session() as s:
            return s.execute(
                text(
                    "SELECT "
                    "(SELECT count(*) FROM ingestion_service.ingestion_requests "
                    " WHERE repo_id = :r), "
                    "(SELECT count(*) FROM ingestion_service.document_nodes "
                    " WHERE repo_id = :r), "
                    "(SELECT count(*) FROM ingestion_service.declaration_blocks b "
                    " JOIN ingestion_service.document_nodes d USING (document_id) "
                    " WHERE d.repo_id = :r)"
                ),
                {"r": repo_id},
            ).one()

    id2 = uuid.uuid4()
    owner = reserve_ingestion(engine, id2, repo_id=repo_id)  # as the HTTP path does
    seen = {}

    def competitors_then_fail(self, *args, **kwargs):
        before = state()
        outcomes = {}
        for label, attempt in (
            ("ingest", lambda: reserve_ingestion(
                engine, uuid.uuid4(), repo_id=repo_id)),
            ("delete", lambda: reserve_repo_mutation(engine, repo_id)),
        ):
            try:
                attempt().close()
                outcomes[label] = "admitted"
            except (AdmissionBusy, RepositoryBusy) as exc:
                outcomes[label] = type(exc).__name__
        seen["outcomes"] = outcomes
        seen["unchanged"] = state() == before
        raise requests.Timeout("injected failure after the graph commit")

    original = HttpVectorStore._post_retag
    monkeypatch.setattr(HttpVectorStore, "_post_retag", competitors_then_fail)
    try:
        _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id2)
    finally:
        owner.close()

    assert _request_row(id2).status == "failed"
    assert seen["outcomes"] == {"ingest": "AdmissionBusy", "delete": "RepositoryBusy"}
    assert seen["unchanged"], "a refused competitor must leave no rows behind"
    for generation in (id1, id2):
        with pytest.raises(NavigationError) as exc:
            read_declarations(repo_id, str(generation), "Sample.java")
        assert exc.value.body["error_code"] == "GENERATION_UNAVAILABLE"

    # Ownership is released with the failed attempt: recovery is admitted.
    monkeypatch.setattr(HttpVectorStore, "_post_retag", original)
    id3 = uuid.uuid4()
    with reserve_ingestion(engine, id3, repo_id=repo_id):
        _run_ingestion(monkeypatch, vector_http_url, tmp_path, repo_id, id3)
    assert _request_row(id3).status == "completed"
    page = read_declarations(repo_id, str(id3), "Sample.java")
    assert [o["qualified_name"] for o in page["occurrences"]] == [
        "Sample", "Sample.a", "Sample.b",
    ]


# --- #548: secret screening on the repository path ---------------------------
# Here rather than in tests/screening because CI names its database test files.

SCREEN_SECRET = "Zq7xPlanted9"
SCREEN_MARKER = "MARKER_SCREEN_4c2e"


def _screening(monkeypatch, enabled: bool) -> None:
    monkeypatch.setattr(api.get_settings(), "SECRET_SCREENING_ENABLED", enabled)


def _write_screening_repo(root: Path, conf: str) -> None:
    (root / "keep.py").write_text("def keep():\n    return 1\n", encoding="utf-8")
    (root / "conf.py").write_text(conf, encoding="utf-8")
    (root / "use.py").write_text(
        "import conf\n\n\ndef go():\n    conf.apply()\n", encoding="utf-8",
    )


def _edges_from(repo_id: str, source: str) -> dict[tuple[str, str], dict]:
    sql = (
        "SELECT r.relation_type, b.canonical_id, r.relationship_metadata "
        "FROM ingestion_service.document_relationships AS r "
        "JOIN ingestion_service.document_nodes AS a "
        "ON a.document_id = r.from_document_id "
        "JOIN ingestion_service.document_nodes AS b "
        "ON b.document_id = r.to_document_id "
        "WHERE a.repo_id = :repo AND a.canonical_id LIKE :source"
    )
    with get_sessionmaker()() as s:
        rows = s.execute(text(sql), {"repo": repo_id, "source": f"{source}%"})
        return {(kind, target): metadata or {} for kind, target, metadata in rows}


_WITH_SECRET = (
    f'# {SCREEN_MARKER}\nPASSWORD = "{SCREEN_SECRET}"\n\n\n'
    "def configure():\n    return PASSWORD\n"
)


def _ingest(monkeypatch, url, path, repo_id, **kwargs):
    ingestion_id = uuid.uuid4()
    embedder, embedded = _counting_embedder()
    _run_ingestion(
        monkeypatch, url, path, repo_id, ingestion_id, embedder=embedder, **kwargs
    )
    return ingestion_id, embedded


def _holding(repo_id: str, needle: str) -> dict[str, int]:
    """Rows of this repository, in any generation, that hold ``needle``."""
    queries = {
        "nodes": "SELECT count(*) FROM ingestion_service.document_nodes "
        "WHERE repo_id = :repo AND (text ILIKE :needle OR canonical_id ILIKE :needle)",
        "vectors": "SELECT count(*) FROM ingestion_service.vector_chunks "
        "WHERE source_metadata->>'repo_id' = :repo AND "
        "(chunk_text ILIKE :needle OR source_metadata::text ILIKE :needle)",
        "requests": "SELECT count(*) FROM ingestion_service.ingestion_requests AS r "
        "WHERE repo_id = :repo AND row_to_json(r)::text ILIKE :needle",
    }
    with get_sessionmaker()() as s:
        return {
            name: s.execute(
                text(sql), {"repo": repo_id, "needle": f"%{needle}%"}
            ).scalar()
            for name, sql in queries.items()
        }


def _canonical_ids(repo_id: str) -> set[str]:
    with get_sessionmaker()() as s:
        rows = s.query(DocumentNode.canonical_id).filter_by(repo_id=repo_id)
        return {row[0] for row in rows}


def test_screening_keeps_a_withheld_file_out_of_every_generation(
    monkeypatch, tmp_path, vector_http_url, repo_id
):
    _write_screening_repo(tmp_path, _WITH_SECRET)

    # A generation from before screening stores the file, as today.
    _screening(monkeypatch, False)
    before, _ = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    assert _holding(repo_id, SCREEN_SECRET)["vectors"] > 0
    assert _request_row(before).screening_record is None

    # Unchanged files, screening on: nothing of conf.py survives, and nothing
    # is carried over from the unscreened generation.
    _screening(monkeypatch, True)
    first, embedded = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    row = _request_row(first)
    assert row.status == "completed", row.ingestion_metadata
    clean = {"nodes": 0, "vectors": 0, "requests": 0}
    for needle in (SCREEN_SECRET, SCREEN_MARKER, "configure"):
        assert _holding(repo_id, needle) == clean, needle
    assert any(cid.startswith("keep.py") for cid in embedded)
    record = row.screening_record
    served = api.db_utils.get_screening_snapshot(repo_id)
    assert served["record"] == record
    assert served["ingestion_id"] == str(first)
    assert record["status"] == "completed_with_exclusions"
    assert record["withheld"] == {"credential_detected": 1}
    assert (record["eligible"], record["screened"], record["reused"]) == (3, 3, 0)
    # The withheld module is still this repository's module.
    edges = _edges_from(repo_id, "use.py")
    assert ("IMPORTS", "conf.py") in edges
    assert not any(target.startswith("EXTERNAL_MODULE:") for _, target in edges)
    (call,) = [metadata for (kind, _), metadata in edges.items() if kind == "CALL"]
    assert call["target_withheld"] == "conf.py"
    gaps = [
        (g["path"], g["reason"])
        for g in row.structural_summary["gaps"]
        if g["category"] == "file_not_stored"
    ]
    assert gaps == [("conf.py", "credential_detected")]
    ids = _canonical_ids(repo_id)
    assert "conf.py" in ids and not any(i.startswith("conf.py#") for i in ids)

    # A screened generation can be reused from; a forced rebuild is equal.
    second, embedded = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    assert _request_row(second).screening_record["reused"] == 2
    assert not embedded
    assert _canonical_ids(repo_id) == ids
    forced, _ = _ingest(
        monkeypatch, vector_http_url, tmp_path, repo_id, force_full_rebuild=True
    )
    assert _request_row(forced).screening_record["reused"] == 0
    assert _canonical_ids(repo_id) == ids
    for needle in (SCREEN_SECRET, SCREEN_MARKER):
        assert _holding(repo_id, needle) == clean, needle


def test_screening_removes_vectors_when_a_file_gains_a_credential(
    monkeypatch, tmp_path, vector_http_url, repo_id
):
    _screening(monkeypatch, True)
    _write_screening_repo(tmp_path, f"# {SCREEN_MARKER}\ndef configure():\n    pass\n")
    first, _ = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    assert (
        _request_row(first).screening_record["status"]
        == "completed_without_detections"
    )
    assert _holding(repo_id, SCREEN_MARKER)["vectors"] > 0

    _write_screening_repo(tmp_path, _WITH_SECRET)
    second, _ = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    assert _request_row(second).status == "completed"
    assert _holding(repo_id, SCREEN_MARKER) == {
        "nodes": 0, "vectors": 0, "requests": 0,
    }


def test_screening_fails_the_run_when_old_vectors_cannot_be_removed(
    monkeypatch, tmp_path, vector_http_url, repo_id
):
    _screening(monkeypatch, False)
    _write_screening_repo(tmp_path, _WITH_SECRET)
    older, _ = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    delete = HttpVectorStore.delete_by_ingestion_id

    def refuse(self, ingestion_id):
        if str(ingestion_id) == str(older):
            raise RuntimeError("vector service unavailable")
        return delete(self, ingestion_id)

    monkeypatch.setattr(HttpVectorStore, "delete_by_ingestion_id", refuse)
    _screening(monkeypatch, True)
    failed, _ = _ingest(monkeypatch, vector_http_url, tmp_path, repo_id)
    row = _request_row(failed)
    assert row.status == "failed"
    assert row.screening_record["status"] == "incomplete"
    # The repository is not served rather than served with the old text in it.
    assert api.db_utils.resolve_current_generation(repo_id) is None


def test_screening_refuses_an_uploaded_document_without_leaving_rows(monkeypatch):
    from src.api.v1 import ingest

    _screening(monkeypatch, True)
    ingestion_id = uuid.uuid4()
    with get_sessionmaker()() as s:
        StatusManager(s).create_request(
            ingestion_id=ingestion_id, source_type="file", metadata={},
        )
    try:
        ingest.background_ingest_file(
            ingestion_id=ingestion_id,
            file_bytes=f"# Setup\n\nPASSWORD={SCREEN_SECRET}\n".encode(),
            filename="setup.md", content_type="text/markdown", metadata={},
        )
        row = _request_row(ingestion_id)
        assert row.status == "failed"
        assert row.ingestion_metadata["error"] == "credential_detected"
        assert row.screening_record["withheld"] == {"credential_detected": 1}
        with get_sessionmaker()() as s:
            for table, column in (
                ("document_nodes", "ingestion_id::text"),
                ("vector_chunks", "ingestion_id::text"),
            ):
                count = s.execute(
                    text(
                        f"SELECT count(*) FROM ingestion_service.{table} "
                        f"WHERE {column} = :id"
                    ),
                    {"id": str(ingestion_id)},
                ).scalar()
                assert count == 0, table
    finally:
        with get_sessionmaker()() as s:
            s.query(IngestionRequest).filter_by(ingestion_id=ingestion_id).delete()
            s.commit()
