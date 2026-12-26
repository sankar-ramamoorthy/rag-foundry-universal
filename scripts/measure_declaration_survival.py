"""Run #464 on an isolated migrated PostgreSQL test database."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "ingestion_service"
sys.path[:0] = [str(SERVICE), str(ROOT)]


def run():
    target = urlparse(os.environ["DATABASE_URL"])
    if (
        target.hostname not in {"localhost", "127.0.0.1"}
        or target.path != "/ingestion_test"
    ):
        raise ValueError("Requires the isolated local ingestion_test database")
    os.chdir(SERVICE)
    from shared.models.document_node import DocumentNode
    from shared.models.document_relationship import DocumentRelationship
    from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
    from src.core.codebase.repo_graph_builder import RepoGraphBuilder
    from src.core.database_session import get_sessionmaker
    from src.core.status_manager import StatusManager

    cases = json.loads(
        (ROOT / "DOCS/evaluations/declaration-survival/fixture.json").read_text()
    )
    gen, repo = uuid4(), str(uuid4())
    with TemporaryDirectory() as tmp, get_sessionmaker()() as session:
        builder = RepoGraphBuilder(Path(tmp), str(gen))
        evidence = {}
        for name, case in cases.items():
            path = Path(tmp) / name
            source = "\n".join(case["lines"]) + "\n"
            path.write_text(source, encoding="utf8")
            symbols = builder._select_extractor(path).extract(source).symbols
            evidence[name] = {
                "ir": [
                    [s.symbol_path, s.parent_symbol_path, s.kind, s.span, s.metadata]
                    for s in symbols
                    if s.symbol_path
                ]
            }
            if name.endswith(".py"):
                reference = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        "import json,sys; "
                        "from src.core.execution_policy import inventory; "
                        "print(json.dumps(inventory(sys.stdin.read())))",
                    ],
                    input=source,
                    text=True,
                    capture_output=True,
                    cwd=ROOT / "rag_orchestrator",
                    env={**os.environ, "PYTHONPATH": str(ROOT)},
                )
                if reference.returncode and "SyntaxError:" not in reference.stderr:
                    raise RuntimeError(reference.stderr)
                evidence[name]["inventory"] = (
                    "SyntaxError"
                    if reference.returncode
                    else json.loads(reference.stdout)
                )
        graph = builder.build()
        StatusManager(session).create_request(
            ingestion_id=gen, source_type="repo", metadata={}, repo_id=repo
        )
        CodebaseGraphPersistence(session=session).persist_graph(
            repo, graph.all_entities(), graph.relationships
        )
        rows = session.query(DocumentNode).filter_by(repo_id=repo).all()
        ids = {n.document_id: n.canonical_id for n in rows}
        for name, case in cases.items():
            evidence[name]["graph"] = [
                [
                    n["canonical_id"],
                    n.get("parent_id"),
                    n.get("artifact_type"),
                    n.get("start_line"),
                    n.get("end_line"),
                ]
                for n in graph.all_entities()
                if n.get("relative_path") == name
            ]
            module = next((n for n in rows if n.canonical_id == name), None)
            if module:
                assert module.text == "\n".join(case["lines"]) + "\n"
            evidence[name]["db"] = [
                [
                    n.canonical_id,
                    n.symbol_path,
                    n.doc_type,
                    n.start_line,
                    n.end_line,
                    n.text
                    in "\n".join(case["lines"][n.start_line - 1 : n.end_line]) + "\n"
                    if n.start_line and n.text
                    else None,
                ]
                for n in rows
                if n.relative_path == name
            ]
        edges = session.query(DocumentRelationship).filter_by(
            repo_id=repo, relation_type="DEFINES"
        )
        print("SURVIVAL " + json.dumps(evidence, default=str))
        print(
            "OWNERS "
            + json.dumps(
                sorted((ids[e.from_document_id], ids[e.to_document_id]) for e in edges)
            )
        )


if __name__ == "__main__":
    run()
