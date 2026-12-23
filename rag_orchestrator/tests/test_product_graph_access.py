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
    _Entry,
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
    big = 1 << 30
    # A test that shrinks a budget must shrink the per-graph bound with it, as
    # AdmissionLimits requires (one admitted graph has to fit both budgets).
    graph_bound = min(
        limits.get("max_graph_bytes", big),
        limits.get("max_inflight_bytes", big),
        limits.get("max_resident_bytes", big),
    )
    base = {"cold_wait_seconds": 5.0, "max_graph_bytes": graph_bound, **limits}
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
    assert a.cached_generation("r1") is None


def test_turnover_during_the_load_is_stale_and_not_cached():
    w = world_with()

    def turn(repo, gen):
        w.current[repo] = G2  # the export for G1 completes after the turnover

    w.load_hook = turn
    a = access(w)
    with pytest.raises(ProductGraphError) as raised:
        a.acquire("r1", G1)
    assert raised.value.code == "stale"
    assert raised.value.details == {"current_generation_id": G2}
    assert a.cached_generation("r1") is None


def test_a_cached_graph_of_another_generation_is_never_served():
    w = world_with(gen=G1)
    a = access(w)
    a._cache["r1"] = _Entry(G2, graph("r1", G2), ticket=1)
    with pytest.raises(ProductGraphError) as raised:
        a.acquire("r1", G2)  # G2 is not the ready generation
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
    while time.monotonic() < deadline and a.cached_generation("r1") is None:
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
    assert list(a._cache) == ["b", "c"]


def test_the_legacy_wrapper_is_not_used_for_product_loads(monkeypatch):
    """The product accessor never calls the legacy cache wrapper that resolves
    the current generation by itself (research E13)."""

    def boom(*a, **k):
        raise AssertionError("legacy wrapper called")

    monkeypatch.setattr(codebase_utils, "get_cached_graph_with_generation", boom)
    monkeypatch.setattr(codebase_utils, "get_cached_graph", boom)
    w = world_with()
    assert access(w).acquire("r1", G1).ingestion_id == G1


# --- review findings on 78cd9d7 --------------------------------------------------


def test_a_graph_in_the_legacy_cache_is_never_served_without_admission():
    """Finding 1: an oversized graph is refused `resource_limit` on a cold
    request; the same graph preloaded into the shared legacy cache must not
    turn that refusal into a success."""
    w = world_with()
    w.size_body = size(nodes=11)
    a = access(w, max_nodes=10)
    with pytest.raises(ProductGraphError) as cold:
        a.acquire("r1", G1)
    assert cold.value.code == "resource_limit"

    codebase_utils._repo_graphs["r1"] = (G1, graph("r1", G1))
    with pytest.raises(ProductGraphError) as warm:
        a.acquire("r1", G1)
    assert warm.value.code == "resource_limit"
    assert warm.value.details == cold.value.details
    assert w.load_calls == []


def test_an_admissible_legacy_graph_is_replaced_not_reused():
    w = world_with()
    legacy = graph("r1", G1)
    codebase_utils._repo_graphs["r1"] = (G1, legacy)
    a = access(w)
    got = a.acquire("r1", G1)
    assert got is not legacy and got.admitted_cost is not None
    assert w.size_calls == [("r1", G1)]  # it was admitted, not assumed


def _g1_final_lookup_returns_late(w, a_gen_g1_started, release):
    """A lookup whose FIRST call after `armed` returns G1 only after `release`,
    having read the answer before the turnover."""
    state = {"armed": False, "blocked": False}

    def lookup(repo):
        value = w.current.get(repo)
        if state["armed"] and not state["blocked"] and value == G1:
            state["blocked"] = True
            a_gen_g1_started.set()
            release.wait(5)
        return (value, "ready") if value else (None, "unknown")

    return lookup, state


def test_a_late_g1_load_cannot_overwrite_a_newer_cached_g2():
    """Finding 2, the reproduced interleaving. G1's load finishes; its final
    generation lookup has read G1 but has not returned. The repository turns
    over, a G2 request loads and publishes G2, and only then does G1's lookup
    return. G1 must end `stale` and the cache must still hold G2."""
    w = world_with()
    started, release = threading.Event(), threading.Event()
    lookup, state = _g1_final_lookup_returns_late(w, started, release)
    a = ProductGraphAccess(
        AdmissionLimits(cold_wait_seconds=10.0, max_concurrent_loads=2),
        generation_lookup=lookup,
        size_lookup=w.size,
        loader=w.load,
    )

    def arm(repo, gen):  # runs inside the G1 loader, before it returns
        state["armed"] = True

    w.load_hook = arm
    outcome = {}

    def g1_request():
        try:
            outcome["g1"] = a.acquire("r1", G1)
        except ProductGraphError as exc:
            outcome["g1"] = exc

    t = threading.Thread(target=g1_request)
    t.start()
    assert started.wait(5), "G1's final lookup never started"
    w.current["r1"] = G2
    w.load_hook = None
    g2 = a.acquire("r1", G2)  # completes entirely while G1's lookup is parked
    assert a.cached_generation("r1") == G2
    release.set()
    t.join(5)

    assert isinstance(outcome["g1"], ProductGraphError)
    assert outcome["g1"].code == "stale"
    assert outcome["g1"].details == {"current_generation_id": G2}
    assert a.cached_generation("r1") == G2
    assert a._cache["r1"].graph is g2


def test_publication_never_replaces_an_entry_from_a_newer_observation():
    """The second rule, in isolation: even if the newest observation is the
    older generation's, an entry published on a newer ticket is kept."""
    w = world_with()
    a = access(w)
    newer = graph("r1", G2)
    a._cache["r1"] = _Entry(G2, newer, ticket=50)
    a._obs["r1"] = (60, G1, "ready")
    with pytest.raises(ProductGraphError) as raised:
        a._publish("r1", G1, graph("r1", G1), ticket=40)
    assert raised.value.code == "stale"
    assert a._cache["r1"].graph is newer


def test_an_older_lookup_cannot_move_the_recorded_observation_backwards():
    w = world_with()
    gate, entered = threading.Event(), threading.Event()
    order = []

    def lookup(repo):
        value = w.current[repo]
        order.append(value)
        if len(order) == 1:
            entered.set()
            gate.wait(5)  # the first-issued lookup returns last
        return value, "ready"

    a = ProductGraphAccess(
        AdmissionLimits(), generation_lookup=lookup, size_lookup=w.size, loader=w.load
    )
    t = threading.Thread(target=lambda: a._observe("r1"))
    t.start()
    assert entered.wait(5)
    w.current["r1"] = G2
    a._observe("r1")  # newer ticket, records G2
    gate.set()
    t.join(5)
    assert a._obs["r1"][1] == G2


def test_the_memory_budget_counts_the_legacy_cache_and_evicts_it_first():
    w = World()
    for r in ("legacy", "p1", "p2"):
        w.current[r] = G1
    w.size_body = size(nodes=100, rels=0, ident=0, meta=0)
    limits = AdmissionLimits()
    per = limits.estimate(GraphSize(100, 0, 0, 0))
    legacy_graph = graph("legacy", G1)
    for i in range(100):
        legacy_graph.add_node(Node(f"l{i}.py#f", f"l{i}.py"))
    codebase_utils._repo_graphs["legacy"] = (G1, legacy_graph)
    legacy_cost = limits.estimate_graph(legacy_graph)
    assert legacy_cost > 0 and legacy_graph.estimated_cost == legacy_cost  # memoised

    a = access(w, max_resident_bytes=legacy_cost + per + 1)
    a.acquire("p1", G1)  # fits beside the legacy graph
    assert "legacy" in codebase_utils._repo_graphs
    a.acquire("p2", G1)  # over budget: the legacy graph goes first
    assert "legacy" not in codebase_utils._repo_graphs
    assert list(a._cache) == ["p1", "p2"]
    assert a.resident_estimate() <= a.limits.max_resident_bytes


def test_the_graph_just_published_is_never_evicted_by_its_own_publication():
    w = world_with()
    w.size_body = size(nodes=100, rels=0, ident=0, meta=0)
    per = AdmissionLimits().estimate(GraphSize(100, 0, 0, 0))
    a = access(w, max_resident_bytes=per)  # room for exactly one
    a.acquire("r1", G1)
    assert a.cached_generation("r1") == G1


# --- configurable limits ------------------------------------------------------


def test_the_reviewed_development_defaults():
    d = AdmissionLimits()
    assert (d.max_concurrent_loads, d.max_queued_loads) == (1, 4)
    assert (d.max_nodes, d.max_relationships) == (100_000, 200_000)
    assert d.max_graph_bytes == 1 << 30
    assert d.max_metadata_bytes == 110 * 1024 * 1024
    assert d.max_inflight_bytes == 1 << 30 and d.max_resident_bytes == 1 << 30
    assert d.cold_wait_seconds == 12.0


def test_limits_are_configurable_from_the_environment():
    limits = AdmissionLimits.from_environ(
        {
            "PRODUCT_GRAPH_MAX_NODES": "500000",
            "PRODUCT_GRAPH_MAX_GRAPH_BYTES": "2147483648",
            "PRODUCT_GRAPH_MAX_INFLIGHT_BYTES": "4294967296",
            "PRODUCT_GRAPH_MAX_RESIDENT_BYTES": "8589934592",
            "PRODUCT_GRAPH_MAX_CONCURRENT_LOADS": "3",
            "PRODUCT_GRAPH_COLD_WAIT_SECONDS": "20.5",
            "UNRELATED": "x",
        }
    )
    assert limits.max_nodes == 500_000 and limits.max_concurrent_loads == 3
    assert limits.max_graph_bytes == 2 << 30 and limits.cold_wait_seconds == 20.5
    assert limits.max_queued_loads == 4  # untouched variables keep the default
    assert AdmissionLimits.from_environ({}) == AdmissionLimits()


@pytest.mark.parametrize(
    "env,needle",
    [
        ({"PRODUCT_GRAPH_MAX_NODES": "many"}, "PRODUCT_GRAPH_MAX_NODES"),
        ({"PRODUCT_GRAPH_MAX_NODES": "0"}, "max_nodes"),
        ({"PRODUCT_GRAPH_MAX_QUEUED_LOADS": "-1"}, "max_queued_loads"),
        ({"PRODUCT_GRAPH_COLD_WAIT_SECONDS": "0"}, "cold_wait_seconds"),
        ({"PRODUCT_GRAPH_MAX_RESIDENT_BYTES": "1000"}, "max_resident_bytes"),
        ({"PRODUCT_GRAPH_MAX_INFLIGHT_BYTES": "1000"}, "max_inflight_bytes"),
    ],
)
def test_a_bad_or_inconsistent_limit_fails_loudly(env, needle):
    with pytest.raises(ValueError) as raised:
        AdmissionLimits.from_environ(env)
    assert needle in str(raised.value)


def test_publication_requires_the_newest_observation_to_name_the_generation():
    """The first rule, in isolation: with no cached entry at all, a graph for
    a generation that is no longer the newest observation is not published."""
    w = world_with()
    a = access(w)
    a._obs["r1"] = (9, G2, "ready")
    with pytest.raises(ProductGraphError) as raised:
        a._publish("r1", G1, graph("r1", G1), ticket=5)
    assert raised.value.code == "stale"
    assert raised.value.details == {"current_generation_id": G2}
    assert a.cached_generation("r1") is None
