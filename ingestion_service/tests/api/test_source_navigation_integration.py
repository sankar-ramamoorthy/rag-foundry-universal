"""#379 HTTP contract and real PostgreSQL lifecycle/concurrency acceptance.

Only run against an explicitly local *_test database. Never write to production.
"""

import hashlib
import uuid
from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.parse import urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from shared.models.document_node import DocumentNode
from src.api.errors import register_error_handlers
from src.api.v1 import source_navigation as api
from src.core import db_utils
from src.core import source_navigation as source
from src.core.declaration_navigation import read_declarations
from src.core.codebase.ir import DeclarationOccurrence
from src.core.extractors.treesitter.java import JavaExtractor
from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
from src.core.codebase.repo_graph_builder import RepoGraphBuilder
from src.core.codebase.structural_inventory import (
    build_structural_inventory,
    inventory_to_graph_dicts,
)
from src.core.crud.crud_document_node import create_document_node
from src.core.config import get_settings
from src.core.database_session import get_sessionmaker
from src.core.models import IngestionRequest
from src.core.status_manager import StatusManager

pytestmark = [pytest.mark.integration, pytest.mark.docker]


@pytest.fixture
def repos():
    parsed = urlparse(get_settings().DATABASE_URL)
    assert parsed.path.endswith("_test"), "Refusing writes outside a test database"
    assert parsed.hostname in ("localhost", "127.0.0.1", "postgres")
    ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    yield ids
    factory = get_sessionmaker()
    assert factory is not None
    with factory() as session:
        for repo_id in ids:
            session.query(DocumentNode).filter_by(repo_id=repo_id).delete()
            session.query(IngestionRequest).filter_by(repo_id=repo_id).delete()
        session.commit()


@pytest.fixture
def app():
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(api.router, prefix="/v1")

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    return app


@pytest.fixture
def client(app):
    return TestClient(app)


def publish(repo, files, status="completed", ranges=None, occurrences=None):
    gen = uuid.uuid4()
    with get_sessionmaker()() as session:
        manager = StatusManager(session)
        manager.create_request(
            ingestion_id=gen, source_type="repo", metadata={}, repo_id=repo
        )
        manager.mark_running(gen)
        nodes = []
        for path, content, doc_type in files:
            nodes.append(
                {
                    "canonical_id": path,
                    "relative_path": path.split("#")[0],
                    "doc_type": doc_type,
                    "title": path,
                    "source": path,
                    "summary": "",
                    "text": content,
                    **(ranges or {}).get(path, {}),
                    "ingestion_id": str(gen),
                }
            )
        CodebaseGraphPersistence(session).persist_graph(repo, nodes, [], occurrences)
        if status == "completed":
            manager.mark_completed(gen)
        elif status == "failed":
            manager.mark_failed(gen)
    return str(gen)


def test_declaration_pages_and_generation_fence(repos, client):
    repo, _ = repos
    path = "Sample.java"
    methods = [f"  void f{i}() {{}}" for i in range(66)]
    content = "\n".join(["class Sample {", *methods, "}"])
    extracted = JavaExtractor(path).extract(content)
    files = [(path, content, "java source")]
    gen = publish(
        repo, files, occurrences={path: extracted.occurrences},
        ranges={path: {"occurrence_coverage": asdict(extracted.occurrence_coverage)}},
    )
    response = client.get(
        f"/v1/repos/{repo}/source/declarations",
        params={"generation_id": gen, "path": path, "limit": 63},
    )
    assert response.status_code == 200
    first = response.json()
    assert len(first["occurrences"]) == 63
    page = read_declarations(repo, gen, path, cursor=first["next_cursor"])
    assert [o["ordinal"] for o in page["occurrences"]] == [63, 64, 65, 66]
    assert page["occurrences"][-1]["owner_ordinal"] == 0
    assert page["occurrences"][-1]["end_line"] == 67
    assert page["coverage"] == "partial" and page["next_cursor"] is None
    with pytest.raises(source.NavigationError) as exc:
        read_declarations(repo, gen, "Other.java", cursor=first["next_cursor"])
    assert exc.value.status == 400
    new_gen = publish(repo, files + [("README.md", "# notes\n", "markdown")])
    unavailable = read_declarations(repo, new_gen, path)
    assert unavailable["coverage"] == "unavailable"
    assert unavailable["reason_code"] == "inventory_not_available"
    assert "legacy" not in unavailable["reason"].lower()
    unsupported = read_declarations(repo, new_gen, "README.md")
    assert unsupported["coverage"] == "unavailable"
    assert unsupported["reason_code"] == "unsupported_language"
    assert page["reason_code"] is None
    with pytest.raises(source.NavigationError) as missing:
        read_declarations(repo, new_gen, "Missing.java")
    assert missing.value.status == 404
    assert "not indexed in this generation" in missing.value.body["message"]
    with pytest.raises(source.NavigationError) as exc:
        read_declarations(repo, gen, path, cursor=first["next_cursor"])
    assert exc.value.status == 409


@pytest.mark.parametrize(
    ("name_bytes", "error_code", "query_count"),
    [(source.MAX_SCAN + 1, "SCAN_LIMIT_EXCEEDED", 3),
     (source.MAX_RESPONSE + 1, "RESPONSE_TOO_LARGE", 4)],
)
def test_declaration_page_byte_limits(repos, name_bytes, error_code, query_count):
    repo, _ = repos
    path = "Large.java"
    profile = {"scope": "test methods", "reason": "synthetic", "status": "partial"}
    items = [DeclarationOccurrence("x" * name_bytes, "METHOD", None, None)]
    gen = publish(
        repo, [(path, "class Large {}", "java source")],
        occurrences={path: items}, ranges={path: {"occurrence_coverage": profile}},
    )
    budget = source.Budget()
    with pytest.raises(source.NavigationError) as exc:
        read_declarations(repo, gen, path, budget=budget)
    assert exc.value.status == 413
    assert exc.value.body["error_code"] == error_code
    # The scan-size rejection must precede selecting the JSONB payload.
    assert budget.queries == query_count


def test_dense_inventory_late_page_reads_one_block(repos):
    repo, _ = repos
    path = "Dense.java"
    profile = {"scope": "test methods", "reason": "synthetic", "status": "partial"}
    items = [DeclarationOccurrence(f"m{i}", "METHOD", None, None)
             for i in range(1025)]
    gen = publish(
        repo, [(path, "class Dense {}", "java source")],
        occurrences={path: items}, ranges={path: {"occurrence_coverage": profile}},
    )
    cursor = None
    for start in range(0, len(items), 64):
        budget = source.Budget()
        page = read_declarations(repo, gen, path, 64, cursor, budget=budget)
        assert page["occurrences"][0]["ordinal"] == start
        assert budget.queries == 4
        cursor = page["next_cursor"]
    assert cursor is None and len(page["occurrences"]) == 1
    assert 0 < budget.scanned < 64


@pytest.mark.parametrize("terminal_status", ["completed", "failed"])
def test_block_replacement_during_late_page_read(monkeypatch, repos, terminal_status):
    repo, other = repos
    path = "Worker.java"

    def inventory(target, label, count, status="completed"):
        items = [DeclarationOccurrence(f"{label}{i}", "METHOD", None, None)
                 for i in range(count)]
        profile = {"scope": "test methods", "reason": label, "status": "partial"}
        return publish(target, [(path, "class Worker {}", "java source")],
                       status=status, occurrences={path: items},
                       ranges={path: {"occurrence_coverage": profile}})

    old = inventory(repo, "old", 640)
    independent = inventory(other, "independent", 1)
    cursor = None
    for _ in range(9):
        cursor = read_declarations(repo, old, path, 64, cursor)["next_cursor"]
    assert cursor is not None
    entered, resume = Event(), Event()
    original = source.Budget.execute

    def pause_after_size(budget, session, statement):
        result = original(budget, session, statement)
        if "sum(payload_bytes)" in str(statement):
            entered.set()
            assert resume.wait(4)
        return result

    with monkeypatch.context() as patch, ThreadPoolExecutor() as executor:
        patch.setattr(source.Budget, "execute", pause_after_size)
        future = executor.submit(read_declarations, repo, old, path, 64, cursor)
        try:
            assert entered.wait(4)
            current = inventory(repo, "new", 512, terminal_status)
        finally:
            resume.set()
        page = future.result(timeout=5)
    assert page["generation_id"] == old and page["reason"] == "old"
    assert [o["qualified_name"] for o in page["occurrences"]] == [
        f"old{i}" for i in range(576, 640)
    ]
    with pytest.raises(source.NavigationError) as exc:
        read_declarations(repo, old, path, 64, cursor)
    assert exc.value.status == (409 if terminal_status == "completed" else 404)
    if terminal_status == "completed":
        assert read_declarations(repo, current, path)["reason"] == "new"
    else:
        with pytest.raises(source.NavigationError) as exc:
            read_declarations(repo, current, path)
        assert exc.value.body["error_code"] == "GENERATION_UNAVAILABLE"
    assert read_declarations(other, independent, path)["reason"] == "independent"
    with get_sessionmaker()() as session:
        blocks = session.execute(text("""
            SELECT b.block_no FROM ingestion_service.declaration_blocks b
            JOIN ingestion_service.document_nodes n USING (document_id)
            WHERE n.repo_id = :repo AND n.canonical_id = :path ORDER BY b.block_no
        """), {"repo": repo, "path": path}).scalars().all()
        assert blocks == list(range(8))


def read(client, repo, gen, path="a.py", **params):
    return client.get(
        f"/v1/repos/{repo}/source/read",
        params={
            "generation_id": gen,
            "path": path,
            **params,
        },
    )


def files(client, repo, gen, **params):
    return client.get(
        f"/v1/repos/{repo}/source/files",
        params={
            "generation_id": gen,
            **params,
        },
    )


def test_source_identity_empty_structural_symbols_and_repository_isolation(
    client, repos
):
    a, b = repos
    ga = publish(
        a,
        [
            ("a.py", "def f():\n    return 'é'\n", "python source"),
            ("a.py#f", "not a module", "python source"),
            ("empty.py", "", "python source"),
            ("null.py", None, "python source"),
            ("Dockerfile", "", "file"),
            ("legacy.py", "unknown representation", "unknown"),
        ],
    )
    gb = publish(b, [("a.py", "other repository", "python source")])
    response = files(client, a, ga)
    assert response.status_code == 200
    rows = {f["path"]: f for f in response.json()["files"]}
    assert "a.py#f" not in rows
    assert rows["a.py"]["source_status"] == "available"
    assert rows["empty.py"]["source_status"] == "available"
    assert rows["empty.py"]["total_lines"] == 0
    assert rows["a.py"]["total_lines"] is None  # legacy row without a range
    for name in ("null.py", "Dockerfile", "legacy.py"):
        assert rows[name]["source_status"] == "unavailable"
        assert rows[name]["total_lines"] is None
        assert read(client, a, ga, name).status_code == 422
    body = read(client, a, ga).json()
    assert body["text"] == "def f():\n    return 'é'\n"
    assert body["text_sha256"] == hashlib.sha256(body["text"].encode()).hexdigest()
    assert body["total_lines"] == 2 and body["complete_file"]
    assert read(client, b, gb).json()["text"] == "other repository"
    assert read(client, a, gb).status_code == 409
    assert read(client, a, ga, "a.py#f").status_code == 404
    assert read(client, a, ga, "missing.py").status_code == 404
    empty = read(client, a, ga, "empty.py").json()
    assert (
        empty["text"],
        empty["start_line"],
        empty["end_line"],
        empty["total_lines"],
        empty["complete_file"],
    ) == ("", 0, 0, 0, True)
    assert read(client, a, ga, "empty.py", start_line=1).status_code == 416


def test_repository_markdown_reads_and_everything_else_stays_closed(repos, client):
    repo, _ = repos
    content = "# Title\n\nInstall with `uv sync`.\n"
    gen = publish(
        repo,
        [
            ("README.md", content, "markdown_module"),
            ("README.md#title", content, "markdown_section"),
            ("empty.md", "", "markdown_module"),
            ("pyproject.toml", "", "manifest"),
            ("notes.txt", "", "file"),
            ("a.py", "x = 1\n", "python source"),
        ],
        ranges={"README.md": {"start_line": 1, "end_line": 3}},
    )
    rows = {f["path"]: f for f in files(client, repo, gen).json()["files"]}
    assert rows["README.md"]["source_status"] == "available"
    assert rows["README.md"]["total_lines"] == 3
    assert rows["empty.md"]["total_lines"] == 0

    body = read(client, repo, gen, "README.md").json()
    assert body["text"] == content and body["complete_file"]
    assert body["source_kind"] == "documentation"
    assert body["text_sha256"] == hashlib.sha256(content.encode()).hexdigest()
    part = read(client, repo, gen, "README.md", start_line=3, end_line=3).json()
    assert part["text"] == "Install with `uv sync`.\n"
    assert read(client, repo, gen, "a.py").json()["source_kind"] == "code"

    for name in ("pyproject.toml", "notes.txt"):
        assert rows[name]["source_status"] == "unavailable"
        assert read(client, repo, gen, name).status_code == 422
    assert read(client, repo, gen, "README.md#title").status_code == 404

    declarations = read_declarations(repo, gen, "README.md")
    assert declarations["reason_code"] == "unsupported_language"

    newer = publish(repo, [("README.md", "# Changed\n", "markdown_module")])
    assert read(client, repo, gen, "README.md").status_code == 409
    assert read(client, repo, newer, "README.md").json()["text"] == "# Changed\n"


def test_markdown_from_a_real_repository_walk_is_readable(repos, client, tmp_path):
    repo, _ = repos
    # CRLF on disk: ingestion stores universal newlines, as it does for code.
    (tmp_path / "README.md").write_bytes(b"# Title\r\n\r\nWhat it does.\r\n")
    gen = uuid.uuid4()
    graph = RepoGraphBuilder(repo_root=tmp_path, ingestion_id=str(gen)).build()
    with get_sessionmaker()() as session:
        manager = StatusManager(session)
        manager.create_request(
            ingestion_id=gen, source_type="repo", metadata={}, repo_id=repo
        )
        manager.mark_running(gen)
        CodebaseGraphPersistence(session).persist_graph(
            repo, graph.all_entities(), graph.relationships, graph.occurrences
        )
        manager.mark_completed(gen)
    rows = files(client, repo, str(gen)).json()["files"]
    assert [(r["path"], r["source_status"], r["total_lines"]) for r in rows] == [
        ("README.md", "available", 3)
    ]
    body = read(client, repo, str(gen), "README.md").json()
    assert body["text"] == "# Title\n\nWhat it does.\n"
    assert (body["start_line"], body["end_line"]) == (1, 3)


def test_case_insensitive_discovery_keeps_the_stored_path_for_reading(client, repos):
    """#559: a lower-case query finds README.md; reading uses the exact path."""
    repo = repos[0]
    gen = publish(
        repo,
        [
            ("README.md", "# Title\n", "markdown_module"),
            ("docs/Readme.md", "x\n", "markdown_module"),
            ("svc/dockerfile", "FROM x\n", "configuration"),
            ("LICENSE", "", "file"),
        ],
    )
    lower = files(client, repo, gen, pattern="**/readme.md").json()["files"]
    upper = files(client, repo, gen, pattern="**/README.md").json()["files"]
    assert [r["path"] for r in lower] == [r["path"] for r in upper]
    assert [r["path"] for r in lower] == ["README.md", "docs/Readme.md"]
    assert read(client, repo, gen, "README.md").json()["text"] == "# Title\n"
    assert read(client, repo, gen, "readme.md").status_code == 404
    found = {r["path"]: r for r in files(client, repo, gen).json()["files"]}
    assert found["svc/dockerfile"]["source_status"] == "available"
    assert found["LICENSE"]["unavailable_reason"] == "type_not_readable"
    refused = read(client, repo, gen, "LICENSE")
    assert refused.status_code == 422
    assert refused.json()["details"] == {"reason": "type_not_readable"}


def test_configuration_from_a_real_repository_walk(repos, client, tmp_path):
    """Spec 025: stored files read back exactly; withheld ones say why; a
    planted credential reaches no database row or response."""
    repo, _ = repos
    planted = "Zq7xPlanted9"
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / "pyproject.toml").write_bytes(b'[project]\r\nname = "x"\r\n')
    (checkout / "requirements.txt").write_bytes(b"")
    (checkout / "docker-compose.yml").write_text(
        f"services:\n  db:\n    environment:\n      DB_PASSWORD: {planted}\n"
        f"    command: run --password {planted}\n",
        "utf-8",
    )
    (checkout / "secrets.yml").write_text(f"a: {planted}\n", "utf-8")
    (checkout / "notes.txt").write_text("plain\n", "utf-8")

    def ingest():
        gen = uuid.uuid4()
        inventory = build_structural_inventory(checkout, indexed_paths=set())
        nodes, relationships = inventory_to_graph_dicts(
            str(gen), inventory, set(), checkout
        )
        with get_sessionmaker()() as session:
            manager = StatusManager(session)
            manager.create_request(
                ingestion_id=gen, source_type="repo", metadata={}, repo_id=repo
            )
            manager.mark_running(gen)
            CodebaseGraphPersistence(session).persist_graph(
                repo, nodes, relationships, {}
            )
            manager.mark_completed(gen)
        db_utils.record_structural_summary(gen, inventory.summary_dict())
        return str(gen)

    gen = ingest()
    listed = files(client, repo, gen)
    rows = {
        r["path"]: r
        for r in listed.json()["files"]
        if r["doc_type"] != "service"
    }
    assert (rows["pyproject.toml"]["source_status"],
            rows["pyproject.toml"]["total_lines"]) == ("available", 2)
    assert "unavailable_reason" not in rows["pyproject.toml"]
    assert rows["requirements.txt"]["total_lines"] == 0
    assert rows["docker-compose.yml"]["unavailable_reason"] == "credential_detected"
    assert rows["secrets.yml"]["unavailable_reason"] == "secret_file_name"
    assert rows["notes.txt"]["unavailable_reason"] == "type_not_readable"

    body = read(client, repo, gen, "pyproject.toml").json()
    assert body["text"] == '[project]\nname = "x"\n'
    assert body["source_kind"] == "configuration"
    assert read(client, repo, gen, "requirements.txt").json()["text"] == ""

    refused = read(client, repo, gen, "docker-compose.yml")
    assert refused.status_code == 422
    assert refused.json()["error_code"] == "SOURCE_UNAVAILABLE"
    assert refused.json()["details"] == {"reason": "credential_detected"}
    assert "credential" in refused.json()["message"]
    plain = read(client, repo, gen, "notes.txt").json()
    assert plain["details"] == {"reason": "type_not_readable"}

    with get_sessionmaker()() as session:
        stored = session.execute(
            text(
                "SELECT coalesce(string_agg(concat_ws(' ', text, summary, "
                "provenance::text), ' '), '') FROM ingestion_service.document_nodes "
                "WHERE repo_id = :repo"
            ),
            {"repo": repo},
        ).scalar_one()
        summaries = session.execute(
            select(IngestionRequest.structural_summary).where(
                IngestionRequest.repo_id == repo
            )
        ).scalars().all()
    everything = stored + repr(summaries) + listed.text + refused.text
    assert "name = " in stored and planted not in everything

    # A credential added later replaces the stored text on the next ingestion.
    (checkout / "pyproject.toml").write_text(
        f'[tool.x]\npassword = "{planted}"\n', "utf-8"
    )
    newer = ingest()
    gone = read(client, repo, newer, "pyproject.toml").json()
    assert gone["details"] == {"reason": "credential_detected"}


def test_uploaded_document_typed_as_markdown_stays_unreadable(repos, client):
    # Uploads share the Markdown doc type but store no file text.
    repo, _ = repos
    gen = uuid.uuid4()
    with get_sessionmaker()() as session:
        manager = StatusManager(session)
        manager.create_request(
            ingestion_id=gen, source_type="file", metadata={}, repo_id=repo
        )
        manager.mark_running(gen)
        create_document_node(
            session,
            document_id=uuid.uuid4(),
            title="report.pdf",
            summary="upload",
            source="report.pdf",
            ingestion_id=gen,
            doc_type="markdown_module",
            canonical_id="report.pdf",
            relative_path="report.pdf",
            repo_id=repo,
        )
        session.commit()
        manager.mark_completed(gen)
    rows = files(client, repo, str(gen)).json()["files"]
    assert [r["source_status"] for r in rows] == ["unavailable"]
    assert read(client, repo, str(gen), "report.pdf").status_code == 422


def test_discovery_paging_globs_case_literal_metacharacters_and_bound_cursors(
    client, repos
):
    repo = repos[0]
    paths = ["a.py", "A.py", "src/a.py", "src/é.py", "src/deep/z.py", "[1]%.py"]
    gen = publish(repo, [(path, path, "python source") for path in paths])
    seen, cursor = [], None
    while True:
        response = files(
            client,
            repo,
            gen,
            pattern="**/*.py",
            limit=2,
            **({"cursor": cursor} if cursor else {}),
        )
        assert response.status_code == 200
        body = response.json()
        seen.extend(row["path"] for row in body["files"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == sorted(paths, key=lambda s: s.encode())
    assert [
        r["path"] for r in files(client, repo, gen, pattern="[1]%.py").json()["files"]
    ] == ["[1]%.py"]
    assert len(files(client, repo, gen, pattern="*.py").json()["files"]) == 3
    # Case is ignored: the same query in any case lists both files that differ
    # only by case, with their stored capitalization.
    for pattern in ("**/a.py", "**/A.PY", "SRC/A.py"):
        listed = files(client, repo, gen, pattern=pattern).json()["files"]
        expected = ["A.py", "a.py", "src/a.py"]
        if pattern.startswith("SRC"):
            expected = ["src/a.py"]
        assert [r["path"] for r in listed] == expected
    cursor = files(client, repo, gen, limit=1).json()["next_cursor"]
    assert files(client, repo, gen, cursor=cursor, pattern="*.py").status_code == 400
    next_gen = publish(repo, [("new.py", "new", "python source")])
    assert files(client, repo, gen, cursor=cursor).status_code == 409
    assert files(client, repo, next_gen, cursor=cursor).status_code == 400


@pytest.mark.parametrize(
    "content", ["\n\né\n中\n", "a\r\nb\nlast", "a\vb\u2028c\nlast"]
)
def test_exact_ranges_preserve_characters_and_hashes(client, repos, content):
    repo = repos[0]
    line_count = content.count("\n") + (not content.endswith("\n"))
    gen = publish(
        repo,
        [("a.py", content, "python source")],
        ranges={"a.py": {"start_line": 1, "end_line": line_count}},
    )
    listed = files(client, repo, gen).json()["files"][0]["total_lines"]
    assert listed == read(client, repo, gen).json()["total_lines"] == line_count
    pieces = [
        read(client, repo, gen, start_line=i, end_line=i).json()["text"]
        for i in range(1, line_count + 1)
    ]
    assert "".join(pieces) == content
    partial = read(client, repo, gen, start_line=1, end_line=1).json()
    assert partial["text_sha256"] is None and partial["total_lines"] is None
    assert partial["next_start_line"] == 2
    assert (
        partial["returned_text_sha256"]
        == hashlib.sha256(pieces[0].encode()).hexdigest()
    )
    assert (
        read(client, repo, gen, start_line=line_count, end_line=500).json()["end_line"]
        == line_count
    )
    assert read(client, repo, gen, start_line=500).status_code == 416
    assert read(client, repo, gen, start_line=0).status_code == 416
    assert read(client, repo, gen, start_line=1, end_line=501).status_code == 413


@pytest.mark.parametrize("status", ["running", "failed"])
def test_incomplete_replacement_never_falls_back_to_old_source(client, repos, status):
    repo = repos[0]
    old = publish(repo, [("a.py", "old", "python source")])
    new = publish(repo, [("a.py", "incomplete", "python source")], status=status)
    for gen in (old, new):
        response = read(client, repo, gen)
        assert response.status_code == 404
        assert response.json()["error_code"] == "GENERATION_UNAVAILABLE"
        assert "text" not in response.json()


def test_5_mib_file_early_read_succeeds_late_read_explicitly_exhausts(client, repos):
    repo = repos[0]
    content = ("x" * 63 + "\n") * 81921
    assert len(content.encode()) > 5 * 1024 * 1024
    gen = publish(repo, [("a.py", content, "python source")])
    early = read(client, repo, gen, start_line=1, end_line=10)
    assert early.status_code == 200 and early.json()["text"] == content[:640]
    late = read(client, repo, gen, start_line=81900)
    assert late.status_code == 413
    assert late.json()["error_code"] == "SCAN_LIMIT_EXCEEDED"
    assert late.json()["details"]["limit_type"] in {"scan_bytes", "queries"}
    assert files(client, repo, gen).json()["files"][0]["total_lines"] is None
    assert "text" not in late.json()
    assert read(client, repo, gen).json()["error_code"] == "READ_TOO_LARGE"


def test_full_read_line_text_and_serialized_response_caps(client, repos):
    repo = repos[0]
    gen = publish(
        repo,
        [
            ("a.py", "\x01" * 50000, "python source"),
            ("lines.py", "x\n" * 501, "python source"),
            ("giant.py", "é" * 65537, "python source"),
            ("boundary.py", "x" * 131071 + "\n", "python source"),
        ],
    )
    response_limit = read(client, repo, gen).json()
    assert response_limit["error_code"] == "RESPONSE_TOO_LARGE"
    assert response_limit["details"] == {
        "limit_type": "response_bytes",
        "max_response_bytes": 256 * 1024,
    }
    for params in ({}, {"start_line": 1, "end_line": 501}):
        error = read(client, repo, gen, "lines.py", **params).json()
        assert error["error_code"] == "READ_TOO_LARGE" and "500" in error["message"]
        expected = {"limit_type": "returned_lines", "max_lines": 500}
        if params:
            expected["requested_lines"] = 501
        assert error["details"] == expected
    assert read(client, repo, gen, "lines.py", start_line=1).json()["end_line"] == 500
    for params in ({}, {"start_line": 1, "end_line": 1}):
        error = read(client, repo, gen, "giant.py", **params).json()
        assert error["error_code"] == "READ_TOO_LARGE"
        expected = {"limit_type": "text_bytes", "max_text_bytes": 131072}
        if not params:
            expected["requested_bytes"] = 131074
        assert error["details"] == expected
    boundary = read(client, repo, gen, "boundary.py")
    assert (
        boundary.status_code == 200 and len(boundary.json()["text"].encode()) == 131072
    )


@pytest.mark.parametrize("mutation", ["rebuild", "delete"])
@pytest.mark.parametrize("boundary", ["owner", "window"])
def test_committed_writer_cannot_mix_inflight_source_snapshot(
    monkeypatch, client, repos, mutation, boundary
):
    repo = repos[0]
    old = publish(repo, [("a.py", "old\n" * 15000, "python source")])
    entered, resume = Event(), Event()
    original = source.ready_generation

    def pause(session, rid, expected, budget):
        value = original(session, rid, expected, budget)
        if boundary == "owner":
            entered.set()
            assert resume.wait(3)
        return value

    monkeypatch.setattr(source, "ready_generation", pause)
    original_execute = source.Budget.execute

    def execute(budget, session, statement):
        result = original_execute(budget, session, statement)
        if boundary == "window" and "substr(" in str(statement):
            entered.set()
            assert resume.wait(3)
        return result

    monkeypatch.setattr(source.Budget, "execute", execute)
    with ThreadPoolExecutor() as executor:
        future = executor.submit(read, client, repo, old, start_line=14900)
        assert entered.wait(3)
        if mutation == "rebuild":
            publish(repo, [("a.py", "new", "python source")])
        else:
            with get_sessionmaker()() as session:
                session.query(DocumentNode).filter_by(repo_id=repo).delete()
                session.query(IngestionRequest).filter_by(repo_id=repo).delete()
                session.commit()
        resume.set()
        response = future.result(timeout=5)
    assert response.status_code == 200 and response.json()["text"] == "old\n" * 101
    assert response.json()["generation_id"] == old
    monkeypatch.setattr(source, "ready_generation", original)
    assert read(client, repo, old).status_code == (
        409 if mutation == "rebuild" else 404
    )


@pytest.mark.asyncio
async def test_slow_database_read_has_live_timeout_and_does_not_block_ping(
    monkeypatch, app, repos
):
    import asyncio

    repo = repos[0]
    gen = publish(repo, [("a.py", "source", "python source")])
    original = source.ready_generation

    def slow(session, rid, expected, budget):
        budget.execute(session, select(func_pg_sleep()))
        return original(session, rid, expected, budget)

    monkeypatch.setattr(source, "SECONDS", 0.15)
    monkeypatch.setattr(source, "ready_generation", slow)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        request = asyncio.create_task(
            client.get(
                f"/v1/repos/{repo}/source/read",
                params={"generation_id": gen, "path": "a.py"},
            )
        )
        await asyncio.sleep(0.03)
        ping = await asyncio.wait_for(client.get("/ping"), timeout=0.1)
        assert ping.json() == {"ok": True}
        response = await asyncio.wait_for(request, timeout=1)
    assert response.status_code == 503
    assert response.json()["error_code"] == "DEADLINE_EXCEEDED"
    assert response.json()["details"] == {"limit_type": "deadline", "max_seconds": 0.15}


def func_pg_sleep():
    return text("pg_sleep(0.6)")


def test_source_pool_uses_readonly_repeatable_read_and_cannot_write(repos):
    with pytest.raises(DBAPIError) as error:
        with source.snapshot() as session:
            settings = session.execute(
                text(
                    "SELECT current_setting('transaction_read_only'), "
                    "current_setting('transaction_isolation')"
                )
            ).one()
            assert tuple(settings) == ("on", "repeatable read")
            session.execute(
                text(
                    "UPDATE ingestion_service.document_nodes SET text=text WHERE false"
                )
            )
    assert getattr(error.value.orig, "pgcode", None) == "25006"


def test_new_and_missing_repositories_have_distinct_explicit_failures(client, repos):
    repo = repos[0]
    gen = uuid.uuid4()
    assert read(client, repo, str(gen)).json()["error_code"] == "REPOSITORY_NOT_FOUND"
    with get_sessionmaker()() as session:
        StatusManager(session).create_request(
            ingestion_id=gen,
            source_type="repo",
            metadata={},
            repo_id=repo,
        )
    pending = read(client, repo, str(gen))
    assert pending.status_code == 404
    assert pending.json()["error_code"] == "GENERATION_UNAVAILABLE"
    assert pending.json()["details"]["generation_status"] == "building"


def _java_inventory(path, content):
    extracted = JavaExtractor(path).extract(content)
    return {
        "files": [(path, content, "java source")],
        "occurrences": {path: extracted.occurrences},
        "ranges": {
            path: {"occurrence_coverage": asdict(extracted.occurrence_coverage)}
        },
    }


def _block_counts(session, repo):
    rows = session.execute(
        text(
            "SELECT count(*) FROM ingestion_service.declaration_blocks b "
            "JOIN ingestion_service.document_nodes d USING (document_id) "
            "WHERE d.repo_id = :repo"
        ),
        {"repo": repo},
    ).scalar_one()
    orphans = session.execute(
        text(
            "SELECT count(*) FROM ingestion_service.declaration_blocks b "
            "LEFT JOIN ingestion_service.document_nodes d USING (document_id) "
            "WHERE d.document_id IS NULL"
        )
    ).scalar_one()
    return rows, orphans


def test_repository_deletion_removes_its_declaration_blocks_and_nothing_else(repos):
    """WP1b: deleting a repository leaves no orphan block and spares a sibling
    repository that has the same file path."""
    doomed, survivor = repos
    inventory = _java_inventory(
        "Sample.java", "class Sample {\n  void a() {}\n  void b() {}\n}\n"
    )
    doomed_gen = publish(doomed, **inventory)
    survivor_gen = publish(survivor, **inventory)
    with get_sessionmaker()() as session:
        assert _block_counts(session, doomed)[0] == 1
        assert _block_counts(session, survivor)[0] == 1
        deleted = CodebaseGraphPersistence(session).delete_repo_nodes(doomed)
        assert deleted > 0
        assert _block_counts(session, doomed)[0] == 0
        assert _block_counts(session, survivor)[0] == 1
        assert _block_counts(session, survivor)[1] == 0
    page = read_declarations(survivor, survivor_gen, "Sample.java")
    assert [o["qualified_name"] for o in page["occurrences"]] == [
        "Sample", "Sample.a", "Sample.b",
    ]
    with pytest.raises(source.NavigationError) as exc:
        read_declarations(doomed, doomed_gen, "Sample.java")
    assert exc.value.status == 404


def test_verified_empty_inventory_survives_persistence_and_the_http_api(repos, client):
    """WP1b: a positively verified empty inventory is stored as such (count 0,
    no block) and read back as verified_empty, distinct from an unavailable one."""
    repo, _ = repos
    inventory = _java_inventory("Empty.java", "// no declarations\n")
    assert inventory["occurrences"]["Empty.java"] == []
    gen = publish(
        repo,
        inventory["files"] + [("Legacy.java", "class Legacy {}", "java source")],
        occurrences=inventory["occurrences"],
        ranges=inventory["ranges"],
    )
    with get_sessionmaker()() as session:
        row = session.execute(
            select(DocumentNode.occurrence_count, DocumentNode.occurrence_coverage)
            .where(
                DocumentNode.repo_id == repo,
                DocumentNode.canonical_id == "Empty.java",
            )
        ).one()
        assert row.occurrence_count == 0
        assert row.occurrence_coverage["status"] == "verified_empty"
        assert _block_counts(session, repo)[0] == 0
    empty = client.get(
        f"/v1/repos/{repo}/source/declarations",
        params={"generation_id": gen, "path": "Empty.java"},
    )
    assert empty.status_code == 200
    body = empty.json()
    assert body["coverage"] == "verified_empty"
    assert body["occurrences"] == [] and body["next_cursor"] is None
    assert body["reason_code"] is None
    unavailable = client.get(
        f"/v1/repos/{repo}/source/declarations",
        params={"generation_id": gen, "path": "Legacy.java"},
    ).json()
    assert unavailable["coverage"] == "unavailable"
    assert unavailable["reason_code"] == "inventory_not_available"
