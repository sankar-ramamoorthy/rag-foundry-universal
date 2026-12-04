"""Measure bounded declaration reads on an ingested repository (#471).

Run after the `full` stage of a candidate trial, in the same dedicated
database. Reads the densest file's inventory page by page through the real
reader, recording query count, bytes scanned and latency for the first, middle
and last page, repeated warm reads for p95, and EXPLAIN (ANALYZE, BUFFERS) of
the block fetch and of the ready-generation query. Read-only.
"""

import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import time

from sqlalchemy import text

from occurrence_cost_lib import is_benchmark_database

BLOCK_SQL = (
    "SELECT block_no, entries FROM ingestion_service.declaration_blocks "
    "WHERE document_id = :doc AND block_no BETWEEN :first AND :last "
    "ORDER BY block_no"
)
READY_SQL = (
    "SELECT DISTINCT n.ingestion_id, i.status, i.commit_sha "
    "FROM ingestion_service.document_nodes n "
    "LEFT JOIN ingestion_service.ingestion_requests i "
    "ON n.ingestion_id = i.ingestion_id WHERE n.repo_id = :repo LIMIT 2"
)


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def explain(session, statement, params):
    rows = session.execute(
        text("EXPLAIN (ANALYZE, BUFFERS) " + statement), params
    ).scalars()
    return list(rows)


def timed_read(read, source, repo, generation, path, limit, cursor):
    budget = source.Budget()
    started = time.perf_counter()
    page = read(repo, generation, path, limit, cursor, budget=budget)
    return page, {
        "milliseconds": (time.perf_counter() - started) * 1000,
        "queries": budget.queries,
        "bytes_scanned": budget.scanned,
        "entries": len(page["occurrences"]),
        "first_ordinal": page["occurrences"][0]["ordinal"]
        if page["occurrences"]
        else None,
    }


def measure(args):
    root = args.implementation.resolve()
    os.chdir(root / "ingestion_service")
    sys.path[:0] = [
        str(root / "ingestion_service/tests/api"),
        str(root / "ingestion_service"),
        str(root),
    ]
    from test_incremental_ingest import build_repo_id, get_engine, get_sessionmaker

    from src.core import source_navigation as source
    from src.core.declaration_navigation import read_declarations

    url = get_engine().url
    if url.host not in ("localhost", "127.0.0.1", "::1") or not is_benchmark_database(
        url.database
    ):
        raise ValueError("Use a dedicated local occurrence benchmark database")
    repo = str(build_repo_id(str(args.corpus.resolve(strict=True))))
    with get_sessionmaker()() as session:
        generation = str(
            session.execute(
                text(
                    "SELECT ingestion_id FROM ingestion_service.ingestion_requests "
                    "WHERE repo_id = :repo AND status = 'completed' "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {"repo": repo},
            ).scalar_one()
        )
        file = session.execute(
            text(
                "SELECT document_id, relative_path, occurrence_count "
                "FROM ingestion_service.document_nodes "
                "WHERE repo_id = :repo AND occurrence_count IS NOT NULL "
                "ORDER BY occurrence_count DESC, relative_path LIMIT 1"
            ),
            {"repo": repo},
        ).one()
        last_block = (file.occurrence_count - 1) // 64
        plans = {
            "block_fetch_first": explain(
                session, BLOCK_SQL, {"doc": file.document_id, "first": 0, "last": 0}
            ),
            "block_fetch_last": explain(
                session,
                BLOCK_SQL,
                {"doc": file.document_id, "first": last_block, "last": last_block},
            ),
            "ready_generation": explain(session, READY_SQL, {"repo": repo}),
        }
    pages, cursor, cursors = [], None, []
    while True:
        cursors.append(cursor)
        page, stats = timed_read(
            read_declarations, source, repo, generation, file.relative_path, 64, cursor
        )
        pages.append(stats)
        cursor = page["next_cursor"]
        if cursor is None:
            break
    warm = {}
    for label, index in (
        ("first", 0),
        ("middle", len(pages) // 2),
        ("last", len(pages) - 1),
    ):
        samples = [
            timed_read(
                read_declarations,
                source,
                repo,
                generation,
                file.relative_path,
                64,
                cursors[index],
            )[1]["milliseconds"]
            for _ in range(args.warm_reads)
        ]
        warm[label] = {
            "p50_ms": statistics.median(samples),
            "p95_ms": percentile(samples, 0.95),
            "reads": len(samples),
        }
    return {
        "implementation": str(root),
        "database": url.database,
        "repo_id": repo,
        "generation_id": generation,
        "densest_file": file.relative_path,
        "occurrences": file.occurrence_count,
        "pages": len(pages),
        "first_page": pages[0],
        "middle_page": pages[len(pages) // 2],
        "last_page": pages[-1],
        "max_queries_any_page": max(p["queries"] for p in pages),
        "max_bytes_scanned_any_page": max(p["bytes_scanned"] for p in pages),
        "warm": warm,
        "explain": plans,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--implementation", required=True, type=Path)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--warm-reads", type=int, default=200)
    args = parser.parse_args()
    if not os.environ.get("DATABASE_URL"):
        parser.error("Set DATABASE_URL explicitly for the isolated database")
    print(json.dumps(measure(args), sort_keys=True))


if __name__ == "__main__":
    main()
