#!/usr/bin/env python
"""Spec 028 (#578) S0, T010 to T012: measure what a product graph operation costs.

SYNTHETIC DATA ONLY. No repository is read, no model or embedding is called,
and the only database touched is the one named by DATABASE_URL, which must be a
scratch database (never the development database). Output: one JSON object per
measurement point, and a markdown table with `--table`.

Two sides, because the orchestrator and ingestion packages are both named `src`
and cannot share a process:

  orchestrator side (no database); M is this script, D a scratch directory:
    M --side orchestrator --dir D --prepare --point 5000,10000,20,0
    M --side orchestrator --dir D --point 5000,10000,20,0 [--trace]
    M --side orchestrator --dir D --prepare --concurrent 4 --point 20000,40000,20,0
    M --side orchestrator --dir D --concurrent 4 --gate 2 --point 20000,40000,20,0

  ingestion side (scratch Postgres via DATABASE_URL):
    python scripts/measure_product_graph.py --side ingestion --point 5000,10000,20,0

A point is `nodes,relationships,call_sites_per_edge,bases_per_edge`. Memory is the
process's peak working set growth (Windows) or peak RSS growth (Linux) over the
point, measured in a fresh process per point by `--drive`; `--trace` additionally
reports tracemalloc's retained and peak Python allocations.
"""

import argparse
import gc
import json
import tracemalloc
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# process memory
# ---------------------------------------------------------------------------


def peak_bytes() -> int:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        return int(counters.PeakWorkingSetSize)
    import resource

    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024


# ---------------------------------------------------------------------------
# synthetic graph
# ---------------------------------------------------------------------------

PROVENANCE = {
    "role": {"value": "implementation", "basis": "doc_type:source_suffix"},
    "subject": {"value": "selected_repository", "basis": None},
    "derivation": {"status": "source"},
    "validity": {"declared_status": "unknown"},
    "classification": {
        "schema_version": "provenance-v1",
        "classifier_version": "role-subject-v2",
        "scope": "artifact",
    },
}


def node_ids(count: int):
    """Realistic identities: ~40 character paths, 6 symbols per file, one file
    node per file."""
    files = max(1, count // 7)
    out = []
    for f in range(files):
        path = f"pkg{f % 40}/sub{f % 9}/module_{f}.py"
        out.append((path, path, None))
        for s in range(6):
            if len(out) >= count:
                break
            out.append((f"{path}#Class{s}.method_{s}", path, (s * 10 + 3, s * 10 + 9)))
    return out[:count]


def synthetic_export(
    repo_id: str, generation: str, nodes: int, rels: int, sites: int, bases: int
) -> dict:
    ids = node_ids(nodes)
    node_list = [
        {
            "canonical_id": cid,
            "document_id": str(uuid.uuid5(uuid.NAMESPACE_URL, cid)),
            "relative_path": path,
            "title": cid.rsplit("#", 1)[-1].rsplit(".", 1)[-1],
            "doc_type": "python source",
            "provenance": PROVENANCE,
            "start_line": span[0] if span else None,
            "end_line": span[1] if span else None,
        }
        for cid, path, span in ids
    ]
    relationships: dict = {}
    n = len(ids)
    for i in range(rels):
        a, b = ids[i % n][0], ids[(i * 7 + 3) % n][0]
        if a == b:
            b = ids[(i + 1) % n][0]
        meta = {
            "confidence": 1.0,
            "call_sites": [(i * 13 + k) % 5000 + 1 for k in range(sites)],
            "count": sites,
        }
        if bases:
            meta["bases"] = [f"module.path.BaseClassName{k}" for k in range(bases)]
        relationships.setdefault(a, []).append(
            {
                "to_canonical_id": b,
                "relation_type": ("CALL", "INHERITS", "IMPORTS")[i % 3],
                "relationship_metadata": meta,
            }
        )
    return {
        "repo_id": repo_id,
        "ingestion_id": generation,
        "generation_status": "ready",
        "nodes": node_list,
        "relationships": relationships,
        "total_nodes": len(node_list),
    }


# ---------------------------------------------------------------------------
# orchestrator side
# ---------------------------------------------------------------------------


def prepare_payloads(point, count: int, directory: Path) -> None:
    """Write `count` synthetic export bodies (one per repository) and a size
    summary to `directory`, in a process of their own, so building them cannot
    inflate the process-peak baseline of the measurement that reads them."""
    nodes, rels, sites, bases = point
    directory.mkdir(parents=True, exist_ok=True)
    generation = str(uuid.uuid4())
    summary = {"generation": generation, "repos": []}
    for i in range(max(1, count)):
        repo = f"repo-{i}"
        export = synthetic_export(repo, generation, nodes, rels, sites, bases)
        text = json.dumps(export)
        (directory / f"{repo}.json").write_text(text, encoding="utf-8")
        if i == 0:
            summary["payload_bytes"] = len(text.encode())
            summary["relationship_metadata_bytes"] = sum(
                len(json.dumps(e["relationship_metadata"]))
                for edges in export["relationships"].values()
                for e in edges
            )
            summary["node_identity_bytes"] = sum(
                len(n["canonical_id"]) + len(n["relative_path"]) + len(n["title"])
                for n in export["nodes"]
            )
        summary["repos"].append(repo)
        del export, text
        gc.collect()
    (directory / "summary.json").write_text(json.dumps(summary), encoding="utf-8")


def orchestrator_point(  # noqa: C901 - one linear measurement, kept readable
    point, trace: bool, concurrent: int, gate: int, directory: Path
) -> dict:
    # The service settings read a `.env` from the working directory; run from
    # the service directory (as its tests do), never from the repository root.
    os.chdir(ROOT / "rag_orchestrator")
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "rag_orchestrator"))
    os.environ.setdefault("INGESTION_SERVICE_URL", "http://ingestion.invalid")
    from src.retrieval import codebase_queries as queries
    from src.retrieval.product_graph_access import (
        AdmissionLimits,
        ProductGraphAccess,
    )

    nodes, rels, sites, bases = point
    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    generation = summary["generation"]
    repos = summary["repos"][: max(1, concurrent)]
    payload = summary["payload_bytes"]
    rel_meta_bytes = summary["relationship_metadata_bytes"]
    ident_bytes = summary["node_identity_bytes"]

    def read_text(repo):
        return (directory / f"{repo}.json").read_text(encoding="utf-8")

    def load(repo, gen):
        body = json.loads(read_text(repo))
        queries.get_full_graph_from_api = lambda *a, **k: body
        return queries.load_graph_for_repo(repo, expected_generation_id=gen)

    if trace:
        tracemalloc.start()
    before_peak = peak_bytes()
    traced_before = tracemalloc.get_traced_memory()[0] if trace else 0
    if trace:
        tracemalloc.reset_peak()
    started = time.perf_counter()
    result = {
        "side": "orchestrator",
        "nodes": nodes,
        "relationships": rels,
        "call_sites_per_edge": sites,
        "bases_per_edge": bases,
        "payload_bytes": payload,
        "relationship_metadata_bytes": rel_meta_bytes,
        "node_identity_bytes": ident_bytes,
        "concurrent": concurrent,
        "gate": gate,
    }
    if concurrent <= 1:
        text = read_text(repos[0])  # held while parsed, as an HTTP body is
        t0 = time.perf_counter()
        body = json.loads(text)
        parse_s = time.perf_counter() - t0
        queries.get_full_graph_from_api = lambda *a, **k: body
        t0 = time.perf_counter()
        graph = queries.load_graph_for_repo(repos[0], expected_generation_id=generation)
        build_s = time.perf_counter() - t0
        result.update(
            parse_seconds=round(parse_s, 3), validate_build_seconds=round(build_s, 3)
        )
        result["cold_total_seconds"] = round(parse_s + build_s, 3)
        del body, text
        gc.collect()
        # warm lookup through the accessor (cache hit), generation lookup stubbed
        access = ProductGraphAccess(
            AdmissionLimits(
                max_nodes=10**9,
                max_relationships=10**9,
                max_metadata_bytes=10**12,
                max_graph_bytes=10**13,
                max_inflight_bytes=10**13,
                max_resident_bytes=10**13,
            ),
            generation_lookup=lambda r: (generation, "ready"),
            size_lookup=lambda r, g: {
                "node_count": nodes,
                "relationship_count": rels,
                "node_identity_bytes": ident_bytes,
                "relationship_metadata_bytes": rel_meta_bytes,
            },
            loader=lambda r, g: graph,
        )
        access.acquire(repos[0], generation)
        t0 = time.perf_counter()
        for _ in range(1000):
            access.acquire(repos[0], generation)
        result["warm_acquire_microseconds"] = round(
            (time.perf_counter() - t0) * 1000, 1
        )
    else:
        big = 10**13
        access = ProductGraphAccess(
            AdmissionLimits(
                max_nodes=10**9,
                max_relationships=10**9,
                max_metadata_bytes=10**12,
                max_graph_bytes=big,
                max_inflight_bytes=big,
                max_resident_bytes=big,
                max_concurrent_loads=gate,
                max_queued_loads=concurrent,
                cold_wait_seconds=600.0,
            ),
            generation_lookup=lambda r: (generation, "ready"),
            size_lookup=lambda r, g: {
                "node_count": nodes,
                "relationship_count": rels,
                "node_identity_bytes": ident_bytes,
                "relationship_metadata_bytes": rel_meta_bytes,
            },
            loader=load,
        )
        import threading

        latencies, lock = [], threading.Lock()

        def call(repo):
            t0 = time.perf_counter()
            access.acquire(repo, generation)
            with lock:
                latencies.append(time.perf_counter() - t0)

        threads = [threading.Thread(target=call, args=(r,)) for r in repos]
        t0 = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        result["wall_seconds"] = round(time.perf_counter() - t0, 3)
        result["latency_seconds_max"] = round(max(latencies), 3)
        result["latency_seconds_min"] = round(min(latencies), 3)
    result["peak_process_growth_bytes"] = max(0, peak_bytes() - before_peak)
    if trace:
        retained, traced_peak = tracemalloc.get_traced_memory()
        result["tracemalloc_retained_bytes"] = retained - traced_before
        result["tracemalloc_peak_bytes"] = traced_peak - traced_before
    result["started"] = started
    return result


# ---------------------------------------------------------------------------
# ingestion side
# ---------------------------------------------------------------------------


def ingestion_point(point) -> dict:
    os.chdir(ROOT / "ingestion_service")
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "ingestion_service"))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import src.core.models  # noqa: F401
    from shared.models.document_node import DocumentNode
    from src.api.v1 import graph as graph_module
    from src.core import db_utils
    from src.core.codebase.codebase_persistence import CodebaseGraphPersistence
    from src.core.database_session import get_sessionmaker
    from src.core.models import IngestionRequest
    from src.core.status_manager import StatusManager

    nodes, rels, sites, bases = point
    repo_id, generation = str(uuid.uuid4()), str(uuid.uuid4())
    export = synthetic_export(repo_id, generation, nodes, rels, sites, bases)
    Session = get_sessionmaker()
    with Session() as s:
        manager = StatusManager(s)
        manager.create_request(
            ingestion_id=uuid.UUID(generation),
            source_type="repo",
            metadata={},
            repo_id=repo_id,
        )
        manager.mark_running(uuid.UUID(generation))
        manager.mark_completed(uuid.UUID(generation))
        rows = [
            {
                "canonical_id": n["canonical_id"],
                "relative_path": n["relative_path"],
                "title": n["title"],
                "doc_type": n["doc_type"],
                "source": n["relative_path"],
                "summary": "",
                "text": "",
                "ingestion_id": generation,
                "start_line": n["start_line"],
                "end_line": n["end_line"],
            }
            for n in export["nodes"]
        ]
        relationships = [
            {
                "from_canonical_id": frm,
                "to_canonical_id": e["to_canonical_id"],
                "relation_type": e["relation_type"],
                "relationship_metadata": e["relationship_metadata"],
            }
            for frm, edges in export["relationships"].items()
            for e in edges
        ]
        CodebaseGraphPersistence(session=s).persist_graph(
            repo_id=repo_id, nodes=rows, relationships=relationships
        )
    del export, rows, relationships
    gc.collect()
    app = FastAPI()
    app.include_router(graph_module.router)
    client = TestClient(app)
    result = {
        "side": "ingestion",
        "nodes": nodes,
        "relationships": rels,
        "call_sites_per_edge": sites,
        "bases_per_edge": bases,
    }
    try:
        before = peak_bytes()
        t0 = time.perf_counter()
        size = db_utils.get_graph_size_for_repo(repo_id, generation)
        result["size_query_seconds"] = round(time.perf_counter() - t0, 3)
        result.update(
            {
                k: v
                for k, v in size.items()
                if k.endswith("_count") or k.endswith("_bytes")
            }
        )
        t0 = time.perf_counter()
        response = client.get(
            f"/graph/repos/{repo_id}", params={"expected_generation_id": generation}
        )
        result["export_http_seconds"] = round(time.perf_counter() - t0, 3)
        result["export_status"] = response.status_code
        result["export_bytes"] = len(response.content)
        result["export_peak_process_growth_bytes"] = max(0, peak_bytes() - before)
    finally:
        with Session() as s:
            s.query(DocumentNode).filter_by(repo_id=repo_id).delete(
                synchronize_session=False
            )
            s.commit()
        with Session() as s:
            s.query(IngestionRequest).filter_by(repo_id=repo_id).delete(
                synchronize_session=False
            )
            s.commit()
    return result


# ---------------------------------------------------------------------------
# entry points
# ---------------------------------------------------------------------------


def parse_point(text: str):
    nodes, rels, sites, bases = (int(x) for x in text.split(","))
    return nodes, rels, sites, bases


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--side", choices=["orchestrator", "ingestion"], required=True)
    parser.add_argument(
        "--point", required=True, help="nodes,relationships,call_sites,bases"
    )
    parser.add_argument(
        "--trace", action="store_true", help="also report tracemalloc retained and peak"
    )
    parser.add_argument(
        "--concurrent", type=int, default=1, help="distinct repositories loaded at once"
    )
    parser.add_argument(
        "--gate", type=int, default=2, help="global concurrent load limit"
    )
    parser.add_argument(
        "--dir", help="directory for prepared payloads (orchestrator side)"
    )
    parser.add_argument(
        "--prepare", action="store_true", help="write payloads to --dir and exit"
    )
    args = parser.parse_args()
    point = parse_point(args.point)
    if args.side == "orchestrator":
        if not args.dir:
            print("--dir is required on the orchestrator side", file=sys.stderr)
            return 2
        if args.prepare:
            prepare_payloads(point, args.concurrent, Path(args.dir))
            return 0
        out = orchestrator_point(
            point, args.trace, args.concurrent, args.gate, Path(args.dir)
        )
    else:
        if "DATABASE_URL" not in os.environ:
            print("DATABASE_URL must name a scratch database", file=sys.stderr)
            return 2
        out = ingestion_point(point)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
