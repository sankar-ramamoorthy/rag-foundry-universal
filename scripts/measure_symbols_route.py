#!/usr/bin/env python
"""Spec 028 (#578) S1: measure the REAL `symbols` route under a CPU-heavy cold load.

SYNTHETIC DATA ONLY. No repository is read, no database, model or embedding is
touched; the ingestion service is replaced by a scripted stand-in. What is real is
the FastAPI application, its router, the event loop (uvicorn, a separate process),
the admission and single-flight accessor, the graph build, the symbol index, and the
route's deadlines. Two processes, because the heartbeat must not share a loop with
the server:

  prepare payloads (own process):
    python scripts/measure_symbols_route.py --prepare DIR --point 100000,200000,20,0
  serve + drive (this script starts the server itself and stops it):
    python scripts/measure_symbols_route.py --run DIR --point 100000,200000,20,0 \\
        [--scenario cold|slow_load|slow_inventory|worst_case|reviewer_case]

Scenarios:
  cold            one cold `symbols` call against the full-size graph while an
                  async heartbeat route is polled every 50 ms: reports the longest
                  heartbeat gap (event-loop responsiveness) and the call's status
                  and seconds. A second call reports the warm path.
  slow_load       the graph loader takes longer than the cold wait: the call must
                  answer 503 `unavailable` with a retry hint at about the wait,
                  not hang, and the load must still finish into the cache.
  slow_inventory  the declaration service never answers: the call must return a
                  complete, honest answer inside the request deadline.
  reviewer_case   every step slow at once: a load of about 10 s, a 4.5 s inventory
                  read, a 4 s commit lookup and a 2 s generation check after the
                  load (the case that took 20.5 s before the budget covered every
                  step). The answer must end inside the route deadline, with no
                  freshness check omitted.
  worst_case      a load that takes most of the cold wait (SLOW_LOAD_SECONDS, plus
                  the real build) AND a declaration service that never answers: the
                  slowest successful path, which must still end inside the deadline.
"""

import argparse
import asyncio
import gc
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

REPO = "00000000-0000-4000-8000-000000000001"


def serve(  # noqa: C901 - one linear stand-in, kept readable
    directory: Path, scenario: str, port: int
) -> None:
    """Run the app with the scripted ingestion stand-in (a child process)."""
    os.chdir(ROOT / "rag_orchestrator")
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "rag_orchestrator"))
    os.environ.setdefault("INGESTION_SERVICE_URL", "http://ingestion.invalid")
    import httpx
    import uvicorn
    from src.api.v1 import product_graph_routes as routes
    from src.api.v1.main import app
    from src.core import envelope
    from src.retrieval import codebase_queries as queries
    from src.retrieval.product_graph_access import AdmissionLimits, ProductGraphAccess

    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    generation = summary["generation"]
    loads = {"count": 0, "done": 0, "phases": []}

    def phase(name, started):
        loads["phases"].append([name, round(started, 3), round(time.monotonic(), 3)])

    def load(repo, gen):
        try:
            return load_once(repo, gen)
        except BaseException:
            import traceback

            traceback.print_exc()
            raise

    def load_once(repo, gen):
        loads["count"] += 1
        if scenario in ("slow_load", "worst_case", "reviewer_case"):
            time.sleep(float(os.environ.get("SLOW_LOAD_SECONDS", "20")))
        t = time.monotonic()
        text = (directory / "repo-0.json").read_text(encoding="utf-8")
        phase("read_file", t)
        t = time.monotonic()
        body = json.loads(text)
        phase("json_parse", t)
        queries.get_full_graph_from_api = lambda *a, **k: body
        t = time.monotonic()
        graph = queries.load_graph_for_repo(repo, expected_generation_id=gen)
        phase("validate_and_build", t)
        loads["done"] += 1
        return graph

    from src.retrieval import product_graph as pg

    real_index = pg.ensure_symbol_index

    def timed_index(graph):
        t = time.monotonic()
        try:
            return real_index(graph)
        finally:
            phase("symbol_index", t)

    def generation_lookup(repo):
        # After the load, every generation check is slow (the final recheck).
        if scenario == "reviewer_case" and loads["done"]:
            time.sleep(float(os.environ.get("SLOW_FRESHNESS_SECONDS", "2")))
        return generation, "ready"

    access = ProductGraphAccess(
        AdmissionLimits.from_environ(),
        generation_lookup=generation_lookup,
        size_lookup=lambda r, g: {
            "node_count": summary["nodes"],
            "relationship_count": summary["relationships"],
            "node_identity_bytes": summary["node_identity_bytes"],
            "relationship_metadata_bytes": summary["relationship_metadata_bytes"],
        },
        loader=load,
        indexer=timed_index,
    )
    routes.get_access = lambda: access

    async def ingestion_get(repo, suffix, params):
        if scenario in ("slow_inventory", "worst_case"):
            await asyncio.sleep(120)
        if scenario == "reviewer_case":
            await asyncio.sleep(float(os.environ.get("SLOW_INVENTORY_SECONDS", "4.5")))
        return httpx.Response(
            200,
            json={
                "repo_id": repo,
                "generation_id": generation,
                "commit_sha": None,
                "path": params["path"],
                "coverage": "unavailable",
                "scope": "file",
                "reason": "synthetic",
                "occurrences": [],
                "next_cursor": None,
            },
        )

    routes.source_routes._ingestion_get = ingestion_get

    async def commit(repo, gen):
        if scenario == "reviewer_case":
            await asyncio.sleep(float(os.environ.get("SLOW_COMMIT_SECONDS", "4")))
        return None, []

    envelope.fetch_commit_sha = commit

    @app.get("/__beat")
    async def beat():  # async: it runs ON the event loop, which is the point
        return {"t": time.monotonic()}

    @app.get("/__clock")
    async def clock():
        return {"t": time.monotonic()}

    @app.get("/__loads")
    async def loads_state():
        return {**loads, "cached": access.cached_generation(REPO)}

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def synthetic_summary(point, directory: Path) -> None:
    import measure_product_graph as m

    nodes, rels, sites, bases = point
    directory.mkdir(parents=True, exist_ok=True)
    generation = str(uuid.uuid4())
    export = m.synthetic_export(REPO, generation, nodes, rels, sites, bases)
    text = json.dumps(export)
    (directory / "repo-0.json").write_text(text, encoding="utf-8")
    summary = {
        "generation": generation,
        "nodes": nodes,
        "relationships": rels,
        "payload_bytes": len(text.encode()),
        "relationship_metadata_bytes": sum(
            len(json.dumps(e["relationship_metadata"]))
            for edges in export["relationships"].values()
            for e in edges
        ),
        "node_identity_bytes": sum(
            len(n["canonical_id"]) + len(n["relative_path"]) + len(n["title"])
            for n in export["nodes"]
        ),
        "sample_symbol": next(
            n["canonical_id"] for n in export["nodes"] if "#" in n["canonical_id"]
        ),
    }
    (directory / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    del export, text
    gc.collect()


async def drive(directory: Path, scenario: str, port: int) -> dict:
    import httpx

    summary = json.loads((directory / "summary.json").read_text(encoding="utf-8"))
    base = f"http://127.0.0.1:{port}"
    url = f"{base}/v1/product/repos/{REPO}/symbols"
    # a bare name that exists many times, so the answer is not trivially small
    params = {
        "generation_id": summary["generation"],
        "query": os.environ.get("SYMBOL_QUERY", summary["sample_symbol"]),
        "limit": 10,
    }
    gaps: list[float] = []
    stamps: list[tuple[float, float]] = []
    stop = asyncio.Event()

    async with httpx.AsyncClient(timeout=120) as client:

        async def heartbeat():
            while not stop.is_set():
                t0 = time.perf_counter()
                m0 = time.monotonic()
                await client.get(f"{base}/__beat")
                gaps.append(time.perf_counter() - t0)
                stamps.append((m0, gaps[-1]))
                await asyncio.sleep(0.05)

        beat = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.5)
        quiet = max(gaps) if gaps else None
        gaps.clear()
        t0 = time.perf_counter()
        first = await client.get(url, params=params)
        first_seconds = time.perf_counter() - t0
        first_gaps = list(gaps)
        out = {
            "scenario": scenario,
            "nodes": summary["nodes"],
            "relationships": summary["relationships"],
            "quiet_heartbeat_max_seconds": round(quiet, 4) if quiet else None,
            "first_status": first.status_code,
            "first_seconds": round(first_seconds, 3),
            "heartbeat_max_during_first_seconds": round(max(first_gaps), 4)
            if first_gaps
            else None,
            "heartbeat_samples_during_first": len(first_gaps),
        }
        if first.status_code == 200:
            body = first.json()
            out["candidate_count"] = body["candidate_count"]
            out["coverage"] = body["envelope"]["coverage"]
            out["limitations"] = body["envelope"]["limitations"]
        else:
            out["error"] = first.json().get("error")
        state = (await client.get(f"{base}/__loads")).json()
        out["phases"] = state["phases"]
        out["worst_beats"] = [
            [round(a, 3), round(g, 3)]
            for a, g in sorted(stamps, key=lambda x: -x[1])[:3]
        ]
        if scenario == "slow_load":
            deadline = time.monotonic() + 60
            state = (await client.get(f"{base}/__loads")).json()
            while time.monotonic() < deadline and not state["cached"]:
                await asyncio.sleep(0.5)
                state = (await client.get(f"{base}/__loads")).json()
            out["loads_after"] = state
        gaps.clear()
        t0 = time.perf_counter()
        second = await client.get(url, params=params)
        out["second_status"] = second.status_code
        out["second_seconds"] = round(time.perf_counter() - t0, 3)
        out["heartbeat_max_during_second_seconds"] = (
            round(max(gaps), 4) if gaps else None
        )
        stop.set()
        await beat
    return out


def run(directory: Path, scenario: str, port: int) -> dict:
    env = dict(os.environ)
    child = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--serve",
            str(directory),
            "--scenario",
            scenario,
            "--port",
            str(port),
        ],
        env=env,
    )
    try:
        import httpx

        for _ in range(120):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/__beat", timeout=1).is_success:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            raise SystemExit("server did not start")
        return asyncio.run(drive(directory, scenario, port))
    finally:
        child.terminate()
        try:
            child.wait(15)
        except subprocess.TimeoutExpired:
            child.kill()


def parse_point(text: str):
    values = tuple(int(x) for x in text.split(","))
    assert len(values) == 4, "point is nodes,relationships,call_sites,bases"
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--serve", type=Path)
    parser.add_argument("--point", default="5000,10000,20,0")
    parser.add_argument(
        "--scenario",
        default="cold",
        choices=["cold", "slow_load", "slow_inventory", "worst_case", "reviewer_case"],
    )
    parser.add_argument("--port", type=int, default=18734)
    args = parser.parse_args()
    if args.prepare:
        synthetic_summary(parse_point(args.point), args.prepare)
        return 0
    if args.serve:
        serve(args.serve, args.scenario, args.port)
        return 0
    if args.run:
        print(json.dumps(run(args.run, args.scenario, args.port), indent=2))
        return 0
    parser.error("one of --prepare, --run, --serve")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
