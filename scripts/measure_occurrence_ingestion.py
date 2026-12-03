"""Measure one Phase 6 ingestion stage in a fresh Linux process (#471)."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from urllib.parse import urlparse
from uuid import uuid4

import pytest
from sqlalchemy import text


def corpus_digest(corpus):
    """Fingerprint the exported corpus, including file paths and uncommitted edits."""
    digest = hashlib.sha256()
    for folder, directories, files in os.walk(corpus):
        directories[:] = sorted(d for d in directories if d != ".git")
        for name in sorted(files):
            path = Path(folder) / name
            relative = path.relative_to(corpus).as_posix().encode()
            digest.update(relative + b"\x00")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def relation_sizes(session):
    # pg_total_relation_size includes each table's indexes and TOAST once.
    rows = session.execute(
        text("""
        SELECT relname, pg_total_relation_size(c.oid)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'ingestion_service' AND c.relkind = 'r'
        ORDER BY relname
    """)
    )
    return dict(rows.all())


def worker_stage(args):
    import resource

    root = args.implementation.resolve()
    corpus = args.corpus.resolve(strict=True)
    if not corpus.is_dir():
        raise ValueError("Expected an exported corpus directory")
    os.chdir(root / "ingestion_service")
    sys.path[:0] = [
        str(root / "ingestion_service/tests/api"),
        str(root / "ingestion_service"),
        str(root),
    ]
    from test_incremental_ingest import (
        _counting_embedder,
        _request_row,
        _run_ingestion,
        build_repo_id,
        get_engine,
        get_sessionmaker,
    )

    url = get_engine().url
    if url.host not in ("localhost", "127.0.0.1", "::1") or url.database not in (
        "occurrence_baseline_test",
        "occurrence_candidate_test",
    ):
        raise ValueError("Use a dedicated local occurrence benchmark database")
    fingerprint = corpus_digest(corpus)
    repository = build_repo_id(str(corpus))
    generation = uuid4()
    factory = get_sessionmaker()
    with factory() as session:
        owners = (
            session.execute(
                text(
                    "SELECT DISTINCT repo_id FROM ingestion_service.ingestion_requests"
                )
            )
            .scalars()
            .all()
        )
        expected = [] if args.stage == "full" else [repository]
        if [str(owner) for owner in owners] != expected:
            raise ValueError("Database lineage does not match the requested stage")
        version = session.execute(text("SHOW server_version")).scalar_one()
        before = relation_sizes(session)
        lsn = session.execute(text("SELECT pg_current_wal_insert_lsn()")).scalar_one()
    embedder, embedded = _counting_embedder()
    started = time.perf_counter()
    with pytest.MonkeyPatch.context() as patch:
        _run_ingestion(
            patch, args.vector_url, corpus, repository, generation, embedder=embedder
        )
    seconds = time.perf_counter() - started
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    if _request_row(generation).status != "completed":
        raise RuntimeError("Ingestion failed; reject sample")
    with factory() as session:
        wal = session.execute(
            text("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), :before)"),
            {"before": lsn},
        ).scalar_one()
        after = relation_sizes(session)
        languages = session.execute(
            text("""
            SELECT doc_type, count(*) FROM ingestion_service.document_nodes
            WHERE repo_id = :repo AND canonical_id = relative_path GROUP BY doc_type
        """),
            {"repo": repository},
        ).all()
        count = None
        if "declaration_blocks" in after:
            count = session.execute(
                text("""
                SELECT sum(occurrence_count) FROM ingestion_service.document_nodes
                WHERE repo_id = :repo
            """),
                {"repo": repository},
            ).scalar_one()
    return {
        "implementation": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "stage": args.stage,
        "postgres": version,
        "database": url.database,
        "corpus_sha256": fingerprint,
        "repo_id": str(repository),
        "generation_id": str(generation),
        "elapsed_seconds": seconds,
        "worker_peak_rss_bytes": peak,
        "wal_bytes": int(wal),
        "relations_before": before,
        "relations_after": after,
        "file_types": dict(languages),
        "occurrences": count,
        "embedded_artifacts": len(embedded),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--implementation", required=True, type=Path)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument(
        "--stage", required=True, choices=["full", "unchanged", "edited"]
    )
    parser.add_argument("--vector-url", required=True)
    args = parser.parse_args()
    if platform.system() != "Linux":
        parser.error("Peak RSS is measured with Linux ru_maxrss")
    if urlparse(args.vector_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("Use a local isolated vector service")
    if not os.environ.get("DATABASE_URL"):
        parser.error("Set DATABASE_URL explicitly for the isolated database")
    print(json.dumps(worker_stage(args), sort_keys=True))


if __name__ == "__main__":
    main()
