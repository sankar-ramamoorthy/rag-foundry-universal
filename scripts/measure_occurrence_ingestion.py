"""Measure one Phase 6 ingestion stage in a fresh Linux process (#471).

One invocation is one stage of one trial: a fresh process, so peak RSS is
independent per trial and per stage. It covers the worker only: the vector
service and PostgreSQL are separate processes and are not in `ru_maxrss`.
"""

import argparse
import functools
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

from occurrence_cost_lib import (
    corpus_digest,
    document_id_survival,
    is_benchmark_database,
    identity_summary,
    require_isolated_vector_store,
    wal_stat_delta,
)

SETTINGS = (
    "shared_buffers",
    "wal_level",
    "full_page_writes",
    "synchronous_commit",
    "max_wal_size",
    "checkpoint_timeout",
    "autovacuum",
    "wal_compression",
    "block_size",
)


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


def autocommit(engine, statement):
    """Run a statement that cannot sit inside a transaction block."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(statement))


def take_checkpoint(engine):
    """Flush dirty pages so full-page-image WAL is comparable between stages."""
    try:
        autocommit(engine, "CHECKPOINT")
    except Exception:  # needs superuser or pg_checkpoint; recorded, not fatal
        return False
    return True


def wal_counters(session):
    try:
        row = session.execute(
            text("SELECT wal_records, wal_fpi, wal_bytes FROM pg_stat_wal")
        ).one()
    except Exception:
        session.rollback()
        return None
    return {"records": int(row[0]), "fpi": int(row[1]), "bytes": int(row[2])}


def cluster_facts(session):
    """Evidence that the instance is dedicated and identically configured."""
    settings = dict(
        session.execute(
            text("SELECT name, setting FROM pg_settings WHERE name = ANY(:names)"),
            {"names": list(SETTINGS)},
        ).all()
    )
    try:
        identifier = str(
            session.execute(
                text("SELECT system_identifier FROM pg_control_system()")
            ).scalar_one()
        )
    except Exception:
        session.rollback()
        identifier = None
    clients = dict(
        session.execute(
            text("""
            SELECT coalesce(datname, ''), count(*) FROM pg_stat_activity
            WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()
            GROUP BY 1
        """)
        ).all()
    )
    return {
        "settings": settings,
        "system_identifier": identifier,
        "client_backends_by_database": clients,
    }


def host_facts():
    memory = cpu = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                memory = int(line.split()[1]) * 1024
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    return {
        "cpu_model": cpu,
        "cpu_count": os.cpu_count(),
        "memory_total_bytes": memory,
        "kernel": platform.release(),
        "python": platform.python_version(),
    }


def storage_breakdown(session):
    """Allocated heap, index and TOAST bytes plus live payload, per table."""
    rows = session.execute(
        text("""
        SELECT c.relname, pg_relation_size(c.oid), pg_indexes_size(c.oid),
               pg_total_relation_size(c.oid) - pg_relation_size(c.oid)
                   - pg_indexes_size(c.oid), s.n_live_tup, s.n_dead_tup
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
        WHERE n.nspname = 'ingestion_service' AND c.relkind = 'r'
          AND c.relname IN ('declaration_blocks', 'document_nodes')
    """)
    ).all()
    return {
        name: {
            "heap_bytes": int(heap),
            "index_bytes": int(indexes),
            "toast_bytes": int(toast),
            "live_tuples": live,
            "dead_tuples": dead,
        }
        for name, heap, indexes, toast, live, dead in rows
    }


def live_payload(session, repository):
    """Sum of block payload bytes and block count for the repository."""
    row = session.execute(
        text("""
        SELECT coalesce(sum(b.payload_bytes), 0), count(*)
        FROM ingestion_service.declaration_blocks b
        JOIN ingestion_service.document_nodes d USING (document_id)
        WHERE d.repo_id = :repo
    """),
        {"repo": repository},
    ).one()
    return {"payload_bytes": int(row[0]), "blocks": int(row[1])}


def database_identity(session, repository):
    """Canonical IDs, UUIDs, edges and vectors of the repository, as a digest."""
    nodes = [
        (c, str(d))
        for c, d in session.execute(
            text("""
            SELECT canonical_id, document_id FROM ingestion_service.document_nodes
            WHERE repo_id = :repo
        """),
            {"repo": repository},
        ).all()
    ]
    edges = [
        tuple(r)
        for r in session.execute(
            text("""
            SELECT f.canonical_id, t.canonical_id, r.relation_type
            FROM ingestion_service.document_relationships r
            JOIN ingestion_service.document_nodes f
                ON f.document_id = r.from_document_id
            JOIN ingestion_service.document_nodes t
                ON t.document_id = r.to_document_id
            WHERE r.repo_id = :repo
        """),
            {"repo": repository},
        ).all()
    ]
    vectors = [
        tuple(r)
        for r in session.execute(
            text("""
            SELECT d.canonical_id, v.chunk_index, md5(v.chunk_text)
            FROM ingestion_service.vector_chunks v
            JOIN ingestion_service.document_nodes d ON d.document_id = v.document_id
            WHERE d.repo_id = :repo
        """),
            {"repo": repository},
        ).all()
    ]
    return nodes, identity_summary(nodes, edges, vectors)


def stage_timers(patch):
    """Wrap the three worker phases; both implementations expose all three."""
    seconds = {"graph_build": 0.0, "graph_persist": 0.0, "embed": 0.0}

    def timed(key, original):
        @functools.wraps(original)
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                seconds[key] += time.perf_counter() - started

        return wrapper

    from src.api.v1 import codebase_ingest as api
    from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
    from src.core.codebase.repo_graph_builder import RepoGraphBuilder

    patch.setattr(
        RepoGraphBuilder, "build", timed("graph_build", RepoGraphBuilder.build)
    )
    patch.setattr(
        CodebaseGraphPersistence,
        "persist_graph",
        timed("graph_persist", CodebaseGraphPersistence.persist_graph),
    )
    patch.setattr(
        api, "_embed_repo_artifacts", timed("embed", api._embed_repo_artifacts)
    )
    return seconds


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

    engine = get_engine()
    url = engine.url
    if url.host not in ("localhost", "127.0.0.1", "::1") or not is_benchmark_database(
        url.database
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
    checkpointed = take_checkpoint(engine) if not args.no_checkpoint else False
    with factory() as session:
        facts = cluster_facts(session)
        before = relation_sizes(session)
        wal_before = wal_counters(session)
        lsn = session.execute(text("SELECT pg_current_wal_insert_lsn()")).scalar_one()
    embedder, embedded = _counting_embedder()
    rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    from src.api.v1 import codebase_ingest as ingest_api

    with pytest.MonkeyPatch.context() as patch:
        # The injected pipeline covers embedding writes only; the stale-vector
        # cleanup builds its own store from settings (codebase_ingest.py, #166).
        settings = ingest_api.get_settings()
        patch.setattr(settings, "VECTOR_STORE_SERVICE_URL", args.vector_url)
        require_isolated_vector_store(
            settings.VECTOR_STORE_SERVICE_URL, args.vector_url
        )
        phases = stage_timers(patch)
        started = time.perf_counter()
        _run_ingestion(
            patch, args.vector_url, corpus, repository, generation, embedder=embedder
        )
        seconds = time.perf_counter() - started
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    if _request_row(generation).status != "completed":
        raise RuntimeError("Ingestion failed; reject sample")
    phases["other"] = max(0.0, seconds - sum(phases.values()))
    with factory() as session:
        wal = session.execute(
            text("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), :before)"),
            {"before": lsn},
        ).scalar_one()
        wal_after = wal_counters(session)
        after = relation_sizes(session)
        languages = session.execute(
            text("""
            SELECT doc_type, count(*) FROM ingestion_service.document_nodes
            WHERE repo_id = :repo AND canonical_id = relative_path GROUP BY doc_type
        """),
            {"repo": repository},
        ).all()
        count = payload = None
        if "declaration_blocks" in after:
            count = session.execute(
                text("""
                SELECT sum(occurrence_count) FROM ingestion_service.document_nodes
                WHERE repo_id = :repo
            """),
                {"repo": repository},
            ).scalar_one()
            payload = live_payload(session, repository)
        nodes, identity = database_identity(session, repository)
        breakdown = storage_breakdown(session)
    survival = None
    if args.identity_state:
        state = Path(args.identity_state)
        if state.exists():
            survival = document_id_survival(json.loads(state.read_text()), nodes)
        state.write_text(json.dumps(nodes))
    vacuumed = None
    if args.vacuum and "declaration_blocks" in after:
        autocommit(
            engine,
            "VACUUM (ANALYZE) ingestion_service.declaration_blocks, "
            "ingestion_service.document_nodes",
        )
        with factory() as session:
            vacuumed = relation_sizes(session)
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
        "phase_seconds": phases,
        "worker_peak_rss_bytes": peak,
        "worker_rss_before_stage_bytes": rss_before,
        "wal_bytes": int(wal),
        "wal_stat": wal_stat_delta(wal_before, wal_after),
        "checkpoint_before_stage": checkpointed,
        "relations_before": before,
        "relations_after": after,
        "relations_after_vacuum": vacuumed,
        "storage_breakdown": breakdown,
        "live_payload": payload,
        "file_types": dict(languages),
        "occurrences": count,
        "embedded_artifacts": len(embedded),
        "identity": identity,
        "document_id_survival": survival,
        "cluster": facts,
        "host": host_facts(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--implementation", required=True, type=Path)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument(
        "--stage", required=True, choices=["full", "unchanged", "edited"]
    )
    parser.add_argument("--vector-url", required=True)
    parser.add_argument(
        "--identity-state",
        help="JSON file holding the previous stage's canonical ID -> UUID map; "
        "enables the within-database UUID survival check and is rewritten",
    )
    parser.add_argument(
        "--vacuum",
        action="store_true",
        help="VACUUM the occurrence tables after the stage and record the sizes",
    )
    parser.add_argument(
        "--no-checkpoint",
        action="store_true",
        help="skip the CHECKPOINT that normally precedes the measured stage",
    )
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
