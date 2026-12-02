"""Issue #462: read-only generation coverage and bounded page comparison."""

import argparse
import json
import statistics
import time

from source_range_assessment_379 import connect


TYPES = [
    "python source",
    "rust source",
    "java source",
    "javascript source",
    "typescript source",
]
FILES = """
FROM ingestion_service.document_nodes
WHERE repo_id=%s AND ingestion_id=%s AND canonical_id=relative_path
  AND length(relative_path)<=1024
"""


def measure(conn):
    cur = conn.cursor()
    cur.execute("""
        SELECT n.repo_id, i.ingestion_id
        FROM (SELECT DISTINCT repo_id, ingestion_id
              FROM ingestion_service.document_nodes WHERE repo_id IS NOT NULL) n
        JOIN ingestion_service.ingestion_requests i USING (ingestion_id)
        WHERE i.status='completed' AND NOT EXISTS (
            SELECT 1 FROM ingestion_service.document_nodes other
            WHERE other.repo_id=n.repo_id
            AND other.ingestion_id IS DISTINCT FROM n.ingestion_id)
        ORDER BY n.repo_id LIMIT 10
    """)
    owners = cur.fetchall()
    for owner in owners:
        params = (owner["repo_id"], owner["ingestion_id"])
        cur.execute(
            """
            SELECT count(*) FILTER (WHERE readable) AS readable,
              count(*) FILTER (WHERE readable AND bytes>0 AND start_line=1
                               AND end_line>=1) AS verified,
              count(*) FILTER (WHERE readable AND bytes=0) AS empty,
              count(*) FILTER (WHERE readable AND bytes>0 AND
                (start_line=1 AND end_line>=1) IS NOT TRUE) AS unknown,
              count(*) FILTER (WHERE NOT readable) AS unavailable
            FROM (SELECT doc_type=ANY(%s) AND text IS NOT NULL AS readable,
              octet_length(text) AS bytes, start_line, end_line
        """
            + FILES
            + ") f",
            (TYPES, *params),
        )
        counts = cur.fetchone()
        # Check a deterministic sample inside the database, returning no text.
        cur.execute(
            """
            SELECT count(*) AS checked, count(*) FILTER (WHERE end_line <>
                length(text)-length(replace(text,chr(10),''))+
                (right(text,1)<>chr(10))::int) AS mismatches
            FROM (SELECT text,end_line
        """
            + FILES
            + """
            AND doc_type=ANY(%s) AND start_line=1 AND end_line>=1
            AND octet_length(text) BETWEEN 1 AND 65536
            ORDER BY relative_path COLLATE "C" LIMIT 20) sample
        """,
            (*params, TYPES),
        )
        validation = cur.fetchone()
        timings = {"baseline": [], "projection": []}
        for _ in range(5):
            for mode in timings:
                extra = (
                    "octet_length(text) IS NOT NULL"
                    if mode == "baseline"
                    else "octet_length(text), start_line, end_line"
                )
                query = (
                    "SELECT relative_path, canonical_id, document_id, doc_type, "
                    + extra
                    + FILES
                    + """ AND relative_path COLLATE "C" ~ '^.*$'
                         ORDER BY relative_path COLLATE "C" LIMIT 51"""
                )
                start = time.perf_counter()
                cur.execute(query, params)
                cur.fetchall()
                timings[mode].append((time.perf_counter() - start) * 1000)
        print(
            json.dumps(
                {
                    **owner,
                    **counts,
                    **validation,
                    "median_ms": {
                        k: round(statistics.median(v), 2) for k, v in timings.items()
                    },
                },
                default=str,
            ),
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-env", help="environment variable holding a read DSN")
    with connect(parser.parse_args()) as connection:
        measure(connection)
