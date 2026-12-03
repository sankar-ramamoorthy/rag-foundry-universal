"""Run on an isolated local PostgreSQL occurrence_bench database. Uses psycopg 3."""

import json
import os
from statistics import median
from time import perf_counter
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb


BLOCK = 64
PAGE = 50
SIZES = [8] * 128 + [128] * 16 + [2000] * 4 + [10000]
FILES = {}
for file_no, size in enumerate(SIZES, 1):
    items = []
    for i in range(size):
        parent = i - i % 8
        name = f"Service{parent}" if parent == i else f"Service{parent}.handle_{i % 8}"
        known = i % 17 != 0
        items.append(
            [
                name,
                None if parent == i else parent,
                "class" if parent == i else "method",
                i * 3 + 1 if known else None,
                i * 3 + 3 if known else None,
            ]
        )
    FILES[UUID(int=file_no)] = items


def write(conn, layout, files):
    with conn.cursor() as cur, cur.copy(f"COPY {layout} FROM STDIN") as copy:
        for file, items in files.items():
            if layout == "rows":
                for ordinal, item in enumerate(items):
                    copy.write_row((file, ordinal, *item))
            else:
                step = len(items) if layout == "whole" else BLOCK
                for start in range(0, len(items), step):
                    copy.write_row(
                        (file, start // step, Jsonb(items[start : start + step]))
                    )


def page(conn, layout, file, gen, start):
    base = f" FROM {layout} d JOIN files f ON f.id=d.file_id WHERE f.id=%s AND f.gen=%s"
    args = (file, gen)
    if layout == "rows":
        query = (
            "SELECT name,owner,kind,lo,hi" + base + " AND n >= %s ORDER BY n LIMIT %s"
        )
        return [list(r) for r in conn.execute(query, (*args, start, PAGE))]
    first = start // BLOCK if layout == "blocks" else 0
    last = (start + PAGE - 1) // BLOCK if layout == "blocks" else 0
    query = "SELECT body" + base + " AND n BETWEEN %s AND %s ORDER BY n"
    items = [
        item for (block,) in conn.execute(query, (*args, first, last)) for item in block
    ]
    offset = start - first * BLOCK
    return items[offset : offset + PAGE]


def measure_write(conn, operation):
    lsn = conn.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
    begin = perf_counter()
    with conn.transaction():
        operation()
    elapsed = (perf_counter() - begin) * 1000
    wal = conn.execute(
        "SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s)", (lsn,)
    ).fetchone()[0]
    return round(elapsed, 2), int(wal)


def trial(conn, layout):
    columns = "name text,owner integer,kind text,lo integer,hi integer"
    if layout != "rows":
        columns = "body jsonb"
    conn.execute(
        f"CREATE TABLE {layout} (file_id uuid REFERENCES files(id), n integer,"
        f"{columns}, PRIMARY KEY(file_id,n))"
    )
    full = measure_write(conn, lambda: write(conn, layout, FILES))
    conn.execute(f"ANALYZE {layout}")
    size = conn.execute(
        "SELECT pg_total_relation_size(%s::regclass)", (layout,)
    ).fetchone()[0]
    dense = UUID(int=len(FILES))
    items = FILES[dense]
    timings = {}
    for start in (0, len(items) - PAGE):
        samples = []
        for _ in range(26):
            begin = perf_counter()
            result = page(conn, layout, dense, 1, start)
            samples.append((perf_counter() - begin) * 1000)
            assert result == items[start : start + PAGE]
        timings[start] = round(median(samples[1:]), 3)
    changed = [*items[:-1], ["renamed", *items[-1][1:]]]

    def refresh():
        conn.execute(f"DELETE FROM {layout} WHERE file_id=%s", (dense,))
        write(conn, layout, {dense: changed})
        conn.execute("UPDATE files SET gen=2 WHERE id=%s", (dense,))

    edit = measure_write(conn, refresh)
    assert page(conn, layout, dense, 1, 9950) == []
    assert page(conn, layout, dense, 2, 9950) == changed[-PAGE:]
    conn.execute("UPDATE files SET gen=1 WHERE id=%s", (dense,))
    conn.execute(f"DROP TABLE {layout}")
    return {
        "bytes": size,
        "load_ms": full[0],
        "load_wal": full[1],
        "edit_ms": edit[0],
        "edit_wal": edit[1],
        "page_ms": timings,
    }


def main():
    with psycopg.connect(os.environ["OCCURRENCE_BENCH_DSN"], autocommit=True) as conn:
        if conn.info.dbname != "occurrence_bench" or conn.info.host != "127.0.0.1":
            raise ValueError("Use the dedicated local occurrence_bench database")
        schema = "occurrence_" + uuid4().hex
        conn.execute(f"CREATE SCHEMA {schema}")
        try:
            conn.execute(f"SET search_path TO {schema}")
            conn.execute("CREATE TABLE files(id uuid PRIMARY KEY, gen integer)")
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO files VALUES (%s,1)", [(file,) for file in FILES]
                )
            conn.execute("ANALYZE files")
            print(
                "PG",
                conn.info.server_version,
                "files",
                len(FILES),
                "occurrences",
                sum(SIZES),
            )
            layouts = ["rows", "whole", "blocks"]
            for i in range(3):
                for layout in layouts[i:] + layouts[:i]:
                    print(i + 1, layout, json.dumps(trial(conn, layout)), flush=True)
        finally:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


if __name__ == "__main__":
    main()
