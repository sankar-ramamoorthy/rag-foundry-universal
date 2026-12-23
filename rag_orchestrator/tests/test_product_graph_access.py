"""Spec 028 (#578) S0 (T008, T009): the admitted generation is exactly the
generation materialised (D1a), loads are shared and gated, and a caller never
waits unboundedly (D2, D2a)."""

import threading
import time
from uuid import uuid4

import pytest

from src.retrieval import codebase_utils
from src.retrieval.codebase_queries import CodebaseGraph, GraphSnapshotError, Node
from src.retrieval.product_graph_access import (
    AdmissionLimits,
    GraphSize,
    ProductGraphAccess,
    ProductGraphError,
)

pytestmark = pytest.mark.unit
G1, G2 = str(uuid4()), str(uuid4())


@pytest.fixture(autouse=True)
def _clean_cache():
    with codebase_utils._repo_graphs_lock:
        codebase_utils._repo_graphs.clear()
    yield
    with codebase_utils._repo_graphs_lock:
        codebase_utils._repo_graphs.clear()


def graph(repo, generation, tag="a"):
    g = CodebaseGraph()
    g.repo_id, g.ingestion_id = repo, generation
    g.add_node(Node(f"{tag}.py#f", f"{tag}.py", doc_type="python source"))
    return g


def size(nodes=10, rels=20, ident=1_000, meta=5_000):
    return {
        "node_count": nodes,
        "relationship_count": rels,
        "node_identity_bytes": ident,
        "relationship_metadata_bytes": meta,
    }


class World:
    """A scripted ingestion service: the current generation per repository,
    the size and load calls it has seen, and optional hooks."""

    def __init__(self):
        self.current = {}
        self.size_calls, self.load_calls, self.lookups = [], [], []
        self.size_body = size()
        self.size_hook = None
        self.load_hook = None
        self.lookup_hook = None
        self.serve_generation = None  # a loader that serves another generation

    def generation(self, repo):
        self.lookups.append(repo)
        if self.lookup_hook:
            self.lookup_hook(repo)
        gen = self.current.get(repo)
        return (gen, "ready") if gen else (None, "unknown")

    def size(self, repo, gen):
        self.size_calls.append((repo, gen))
        if self.size_hook:
            self.size_hook(repo, gen)
        if self.current.get(repo) != gen:
            raise GraphSnapshotError(409, "Repository generation changed")
        return dict(self.size_body)

    def load(self, repo, gen):
        self.load_calls.append((repo, gen))
        if self.load_hook:
            self.load_hook(repo, gen)
        return graph(repo, self.serve_generation or gen)


def access(world, **limits):
    base = {"cold_wait_seconds": 5.0, **limits}
    return ProductGraphAccess(
        AdmissionLimits(**base),
        generation_lookup=world.generation,
        size_lookup=world.size,
        loader=world.load,
    )


def world_with(repo="r1", gen=G1):
    w = World()
    w.current[repo] = gen
    return w


# --- D1a: the admitted generation is the materialised generation ---------------


def test_cold_then_warm_loads_once():
    w = world_with()
    a = access(w)
    first = a.acquire("r1", G1)
    second = a.acquire("r1", G1)
    assert first is second and first.ingestion_id == G1
    assert w.size_calls == [("r1", G1)] and w.load_calls == [("r1", G1)]


def test_turnover_between_readiness_and_size_never_serves_the_newer_graph():
    """The readiness check sees G1. Before the size read the repository turns
    over to G2. The size read names G1 and is refused as a conflict, so the
    answer is `stale` carrying G2 and no graph is loaded for either."""
    w = world_with()

    def turn(repo, gen):
        w.current[repo] = G2

    w.size_hook = turn
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G1)
    assert raised.value.code == "stale"
    assert raised.value.details == {"current_generation_id": G2}
    assert w.load_calls == []


def test_a_loader_that_serves_another_generation_is_refused_and_not_cached():
    """The loader resolves the current generation on its own (as the legacy
    wrapper does) and returns G2's graph for a request admitted as G1."""
    w = world_with()
    w.serve_generation = G2
    a = access(w)
    with pytest.raises(ProductGraphError) as raised:
        a.acquire("r1", G1)
    assert raised.value.code == "stale"
    assert "r1" not in codebase_utils._repo_graphs


def test_turnover_during_the_load_is_stale_and_not_cached():
    w = world_with()

    def turn(repo, gen):
        w.current[repo] = G2  # the export for G1 completes after the turnover

    w.load_hook = turn
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G1)
    assert raised.value.code == "stale"
    assert raised.value.details == {"current_generation_id": G2}
    assert "r1" not in codebase_utils._repo_graphs


def test_a_newer_cached_graph_is_not_replaced_by_a_late_older_load():
    w = world_with()
    codebase_utils._repo_graphs["r1"] = (G2, graph("r1", G2))
    w.current["r1"] = G1  # a lagging lookup still says G1
    a = access(w)
    got = a.acquire("r1", G1)  # cache holds G2 != G1, so this loads G1 afresh
    assert got.ingestion_id == G1
    # the request was for G1 and was served G1; G2 was never returned for it
    assert w.load_calls == [("r1", G1)]


def test_a_cached_graph_of_another_generation_is_never_served():
    w = world_with(gen=G1)
    codebase_utils._repo_graphs["r1"] = (G2, graph("r1", G2))
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G2)  # G2 is not the ready generation
    assert raised.value.code == "stale"
    assert raised.value.details == {"current_generation_id": G1}


def test_stale_at_entry_makes_no_size_or_load_call():
    w = world_with(gen=G2)
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G1)
    assert raised.value.code == "stale"
    assert w.size_calls == [] and w.load_calls == []


def test_not_ready_is_unavailable_not_empty():
    w = World()  # no generation known
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G1)
    assert raised.value.code == "unavailable"


def test_ensure_current_is_the_final_recheck():
    w = world_with()
    a = access(w)
    a.ensure_current("r1", G1)
    w.current["r1"] = G2
    with pytest.raises(ProductGraphError) as raised:
        a.ensure_current("r1", G1)
    assert raised.value.code == "stale"


# --- D2: admission precedes materialisation ------------------------------------


@pytest.mark.parametrize(
    "body,name",
    [
        (size(nodes=11), "nodes"),
        (size(rels=21), "relationships"),
        (size(meta=10_001), "relationship_metadata_bytes"),
    ],
)
def test_oversized_graphs_are_refused_before_any_export(body, name):
    w = world_with()
    w.size_body = body
    a = access(w, max_nodes=10, max_relationships=20, max_metadata_bytes=10_000)
    with pytest.raises(ProductGraphError) as raised:
        a.acquire("r1", G1)
    assert raised.value.code == "resource_limit"
    assert raised.value.details["limit"] == name
    assert set(raised.value.details) == {"limit", "measured", "allowed"}
    assert w.load_calls == []


def test_metadata_heavy_graph_with_few_edges_is_refused_by_volume():
    """Few edges but very large per-edge metadata is as heavy as many edges."""
    w = world_with()
    w.size_body = size(nodes=5, rels=3, meta=900_000_000)
    with pytest.raises(ProductGraphError) as raised:
        access(w, max_graph_bytes=1_000_000_000).acquire("r1", G1)
    assert raised.value.code == "resource_limit"
    assert w.load_calls == []


def test_an_ingestion_failure_is_unavailable():
    w = world_with()
    w.size_hook = lambda r, g: (_ for _ in ()).throw(GraphSnapshotError(503, "x"))
    with pytest.raises(ProductGraphError) as raised:
        access(w).acquire("r1", G1)
    assert raised.value.code == "unavailable"


# --- single flight, bounded wait ----------------------------------------------


def test_simultaneous_misses_share_one_load():
    w = world_with()
    release = threading.Event()
    w.load_hook = lambda r, g: release.wait(5)
    a = access(w, max_concurrent_loads=2)
    results, errors = [], []

    def call():
        try:
            results.append(a.acquire("r1", G1))
        except ProductGraphError as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=call) for _ in range(8)]
    for t in threads:
        t.start()
    time.sleep(0.2)
    release.set()
    for t in threads:
        t.join(5)
    assert not errors and len(results) == 8
    assert len({id(g) for g in results}) == 1
    assert len(w.load_calls) == 1 and len(w.size_calls) == 1


def test_a_caller_waits_a_bounded_time_and_the_load_still_finishes():
    w = world_with()
    release = threading.Event()
    w.load_hook = lambda r, g: release.wait(5)
    a = access(w, cold_wait_seconds=0.2)
    started = time.monotonic()
    with pytest.raises(ProductGraphError) as raised:
        a.acquire("r1", G1)
    assert time.monotonic() - started < 2
    assert raised.value.code == "unavailable"
    assert raised.value.details["retry_after_seconds"] >= 1
    release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and "r1" not in codebase_utils._repo_graphs:
        time.sleep(0.02)
    assert a.acquire("r1", G1).ingestion_id == G1  # now warm
    assert len(w.load_calls) == 1


# --- D2a: concurrent cold loads across repositories ----------------------------


def test_loads_across_repositories_respect_the_global_concurrency_limit():
    w = World()
    repos = [f"r{i}" for i in range(6)]
    for r in repos:
        w.current[r] = G1
    running, peak, lock = 0, 0, threading.Lock()
    release = threading.Event()

    def slow(repo, gen):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        release.wait(5)
        with lock:
            running -= 1

    w.load_hook = slow
    a = access(w, max_concurrent_loads=2, max_queued_loads=10)
    done = []
    threads = [
        threading.Thread(target=lambda r=r: done.append(a.acquire(r, G1)))
        for r in repos
    ]
    for t in threads:
        t.start()
    time.sleep(0.3)
    with lock:
        assert peak <= 2
    release.set()
    for t in threads:
        t.join(10)
    assert len(done) == 6 and peak == 2


def test_beyond_running_plus_queued_capacity_a_load_is_refused_not_stacked():
    w = World()
    repos = [f"r{i}" for i in range(5)]
    for r in repos:
        w.current[r] = G1
    release = threading.Event()
    w.load_hook = lambda r, g: release.wait(5)
    a = access(w, max_concurrent_loads=1, max_queued_loads=1, cold_wait_seconds=0.3)
    outcomes = []

    def call(r):
        try:
            a.acquire(r, G1)
            outcomes.append("ok")
        except ProductGraphError as exc:
            outcomes.append(exc.message)

    threads = [threading.Thread(target=call, args=(r,)) for r in repos]
    for t in threads:
        t.start()
        time.sleep(0.05)
    for t in threads:
        t.join(3)
    release.set()
    assert outcomes.count("too many repository graphs are loading") >= 3


def test_combined_inflight_size_is_bounded_across_repositories():
    w = World()
    for r in ("big1", "big2"):
        w.current[r] = G1
    w.size_body = size(nodes=1_000, rels=1_000, meta=1_000_000)
    release = threading.Event()
    w.load_hook = lambda r, g: release.wait(5)
    one = AdmissionLimits().estimate(GraphSize(**w.size_body))
    a = access(
        w,
        max_concurrent_loads=2,
        max_queued_loads=2,
        max_inflight_bytes=one + one // 2,  # room for one, not two
        cold_wait_seconds=0.5,
    )
    outcomes = []

    def call(r):
        try:
            a.acquire(r, G1)
            outcomes.append("ok")
        except ProductGraphError as exc:
            outcomes.append(exc.message)

    t1 = threading.Thread(target=call, args=("big1",))
    t1.start()
    time.sleep(0.2)
    t2 = threading.Thread(target=call, args=("big2",))
    t2.start()
    t2.join(3)
    release.set()
    t1.join(3)
    assert "too much repository graph data is loading" in outcomes


def test_resident_bound_evicts_least_recently_used_graphs():
    w = World()
    for r in ("a", "b", "c"):
        w.current[r] = G1
    w.size_body = size(nodes=100, rels=0, ident=0, meta=0)
    per = AdmissionLimits().estimate(GraphSize(100, 0, 0, 0))
    a = access(w, max_resident_bytes=per * 2 + 1)
    a.acquire("a", G1)
    a.acquire("b", G1)
    a.acquire("c", G1)
    assert list(codebase_utils._repo_graphs) == ["b", "c"]


def test_the_legacy_wrapper_is_not_used_for_product_loads(monkeypatch):
    """The product accessor never calls the legacy cache wrapper that resolves
    the current generation by itself (research E13)."""

    def boom(*a, **k):
        raise AssertionError("legacy wrapper called")

    monkeypatch.setattr(codebase_utils, "get_cached_graph_with_generation", boom)
    monkeypatch.setattr(codebase_utils, "get_cached_graph", boom)
    w = world_with()
    assert access(w).acquire("r1", G1).ingestion_id == G1
