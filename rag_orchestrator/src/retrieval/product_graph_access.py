# rag_orchestrator/src/retrieval/product_graph_access.py
"""
Spec 028 (MCP-2, #578) S0: how a product graph operation obtains the graph of
one named generation.

Separate from the legacy `codebase_utils.get_cached_graph*` on purpose (those
callers are unchanged). Differences that matter:

* The caller's generation is the only generation. The legacy wrapper resolves
  the repository's *current* generation itself and loads that, so a turnover
  between a caller's own check and the call yields the newer graph under the
  newer label (research E13). Here the requested generation is passed to the
  size read and to the export as the expected generation, a cached graph is
  used only if its generation equals it, and a loaded graph whose identity is
  anything else is refused. The size that was admitted is therefore the size
  of the graph that is served, or the request ends `stale`.
* Admission precedes materialisation: the size read (counts and byte volumes)
  is compared with explicit limits before any export is requested.
* One load per (repository, generation) is shared by every simultaneous
  caller, and cold loads of ALL repositories pass one global gate: a fixed
  number of loader threads, a bounded queue, and a bound on the combined
  estimated size of graphs being loaded, so many repositories cannot be
  materialised at once.
* A caller waits a bounded time. If the load is not done it gets
  `unavailable` with a retry hint, and the load still finishes into the cache.

All values in `AdmissionLimits` are PROPOSED from the S0 measurements and stay
provisional until that report is reviewed (tasks T011 to T013). Nothing here
promises large-repository support.
"""

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from time import monotonic
from typing import Callable, Optional

from src.retrieval import codebase_queries, codebase_utils
from src.retrieval.codebase_queries import CodebaseGraph, GraphSnapshotError

logger = logging.getLogger(__name__)

STALE = "stale"
UNAVAILABLE = "unavailable"
RESOURCE_LIMIT = "resource_limit"


class ProductGraphError(Exception):
    """A product-vocabulary outcome (`stale`, `unavailable`, `resource_limit`).

    `details` holds only allow-listed, non-identifying keys (a current
    generation id, a retry hint, a limit name and two integers).
    """

    def __init__(self, code: str, message: str, details: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True)
class GraphSize:
    node_count: int
    relationship_count: int
    node_identity_bytes: int
    relationship_metadata_bytes: int


@dataclass(frozen=True)
class AdmissionLimits:
    """Proposed defaults; the reviewed S0 report may replace them."""

    # Provisional limits proposed from the S0 measurements
    # (DOCS/test_results/2026-12-23-578-s0-foundations.md). The largest graph
    # measured was 100,000 nodes and 200,000 relationships (about 786 MB peak
    # process growth, 3.9 s cold build) and the largest metadata volume 110 MB
    # (about 855 MB). Nothing larger has been measured, so nothing larger is
    # admitted.
    max_nodes: int = 100_000
    max_relationships: int = 200_000
    max_metadata_bytes: int = 128 * 1024 * 1024
    max_graph_bytes: int = 1024 * 1024 * 1024  # estimated peak, one graph
    max_inflight_bytes: int = 1536 * 1024 * 1024  # all loads running together
    max_resident_bytes: int = 2048 * 1024 * 1024  # all cached graphs
    max_concurrent_loads: int = 2
    max_queued_loads: int = 4
    cold_wait_seconds: float = 12.0
    # Estimator of peak process growth in bytes, fitted conservatively to nine
    # measured points (within 10% below to 70% above each measurement).
    bytes_per_node: int = 2_500
    bytes_per_relationship: int = 1_400
    metadata_factor: float = 8.0
    identity_factor: float = 8.0

    def estimate(self, size: GraphSize) -> int:
        return int(
            self.bytes_per_node * size.node_count
            + self.bytes_per_relationship * size.relationship_count
            + self.metadata_factor * size.relationship_metadata_bytes
            + self.identity_factor * size.node_identity_bytes
        )

    def estimate_resident(self, graph: CodebaseGraph) -> int:
        """Cost of a graph already in the cache: the figure it was admitted
        under, or (loaded by a legacy path) a count-based estimate."""
        if graph.admitted_cost is not None:
            return graph.admitted_cost
        edges = sum(
            len(n.out_edges[t]) for n in graph.nodes.values() for t in n.out_edges
        )
        return (
            self.bytes_per_node * len(graph.nodes) + self.bytes_per_relationship * edges
        )


GenerationLookup = Callable[[str], "tuple[Optional[str], str]"]
SizeLookup = Callable[[str, str], dict]
Loader = Callable[..., CodebaseGraph]


class ProductGraphAccess:
    def __init__(
        self,
        limits: Optional[AdmissionLimits] = None,
        *,
        generation_lookup: Optional[GenerationLookup] = None,
        size_lookup: Optional[SizeLookup] = None,
        loader: Optional[Loader] = None,
    ):
        self.limits = limits or AdmissionLimits()
        self._generation = generation_lookup or (
            lambda repo: codebase_utils.get_repo_generation(repo)
        )
        self._size = size_lookup or (
            lambda repo, gen: codebase_queries.get_graph_size_from_api(repo, gen)
        )
        self._load = loader or (
            lambda repo, gen: codebase_queries.load_graph_for_repo(
                repo, expected_generation_id=gen
            )
        )
        self._lock = threading.Lock()
        self._inflight: dict[tuple[str, str], Future] = {}
        self._reserved_bytes = 0
        self._pending = 0  # running + queued loader jobs
        self._executor = ThreadPoolExecutor(
            max_workers=self.limits.max_concurrent_loads,
            thread_name_prefix="product-graph-load",
        )

    # ---- public ----------------------------------------------------------

    def ensure_current(self, repo_id: str, generation_id: str) -> None:
        """Raise unless `generation_id` is the repository's ready generation.
        Used at entry and again before any result is returned (FR-060)."""
        current, status = self._generation(repo_id)
        if current is None or status != "ready":
            raise ProductGraphError(UNAVAILABLE, f"repository graph is {status}")
        if current != generation_id:
            raise ProductGraphError(
                STALE,
                "repository generation is not the requested generation",
                {"current_generation_id": current},
            )

    def acquire(self, repo_id: str, generation_id: str) -> CodebaseGraph:
        """The validated graph of exactly `generation_id`, or a product error."""
        deadline = monotonic() + self.limits.cold_wait_seconds
        self.ensure_current(repo_id, generation_id)
        graph = self._cached(repo_id, generation_id)
        if graph is not None:
            return graph
        future = self._join_or_start(repo_id, generation_id)
        try:
            graph = future.result(timeout=max(0.0, deadline - monotonic()))
        except FutureTimeout:
            raise ProductGraphError(
                UNAVAILABLE,
                "repository graph is still loading",
                {"retry_after_seconds": self._retry_after()},
            ) from None
        return graph

    # ---- cache (the legacy cache, read and written by generation) --------

    def _cached(self, repo_id: str, generation_id: str) -> Optional[CodebaseGraph]:
        with codebase_utils._repo_graphs_lock:
            entry = codebase_utils._repo_graphs.get(repo_id)
            if entry is None or entry[0] != generation_id:
                return None
            if entry[1].ingestion_id != generation_id:
                return None
            codebase_utils._repo_graphs.move_to_end(repo_id)
            return entry[1]

    def _store(self, repo_id: str, generation_id: str, graph: CodebaseGraph) -> None:
        cache = codebase_utils._repo_graphs
        with codebase_utils._repo_graphs_lock:
            cache[repo_id] = (generation_id, graph)
            cache.move_to_end(repo_id)
            while len(cache) > codebase_utils._CACHE_MAX_REPOS:
                cache.popitem(last=False)
            # The resident bound: evict least-recently-used graphs (never the
            # one just stored) until the cached estimates fit.
            total = sum(self.limits.estimate_resident(g) for _, g in cache.values())
            for key in list(cache):
                if total <= self.limits.max_resident_bytes or key == repo_id:
                    continue
                total -= self.limits.estimate_resident(cache.pop(key)[1])

    # ---- single flight and the global gate -------------------------------

    def _retry_after(self) -> int:
        return max(1, int(round(self.limits.cold_wait_seconds)))

    def _join_or_start(self, repo_id: str, generation_id: str) -> Future:
        key = (repo_id, generation_id)
        with self._lock:
            existing = self._inflight.get(key)
            if existing is not None:
                return existing
            future: Future = Future()
            capacity = self.limits.max_concurrent_loads + self.limits.max_queued_loads
            if self._pending >= capacity:
                future.set_exception(
                    ProductGraphError(
                        UNAVAILABLE,
                        "too many repository graphs are loading",
                        {"retry_after_seconds": self._retry_after()},
                    )
                )
                return future  # not registered: the next caller may retry
            self._inflight[key] = future
            self._pending += 1
        self._executor.submit(self._job, key, future)
        return future

    def _finish(self, key, future: Future, *, reserved: int) -> None:
        with self._lock:
            self._inflight.pop(key, None)
            self._reserved_bytes -= reserved
            self._pending -= 1

    def _job(self, key: tuple[str, str], future: Future) -> None:
        repo_id, generation_id = key
        reserved = 0
        try:
            size = self._admit(repo_id, generation_id)
            cost = self.limits.estimate(size)
            with self._lock:
                if self._reserved_bytes + cost > self.limits.max_inflight_bytes:
                    raise ProductGraphError(
                        UNAVAILABLE,
                        "too much repository graph data is loading",
                        {"retry_after_seconds": self._retry_after()},
                    )
                self._reserved_bytes += cost
                reserved = cost
            graph = self._load(repo_id, generation_id)
            if graph.ingestion_id != generation_id or graph.repo_id != repo_id:
                # The loader served another generation than the one admitted.
                raise ProductGraphError(
                    STALE, "repository generation changed during the load"
                )
            # A turnover during the load: do not cache a graph that is no longer
            # the ready one (it could replace a newer cached graph) and do not
            # serve it.
            current, _ = self._generation(repo_id)
            if current != generation_id:
                raise ProductGraphError(
                    STALE,
                    "repository generation changed during the load",
                    {"current_generation_id": current} if current else {},
                )
            graph.admitted_cost = cost
            self._store(repo_id, generation_id, graph)
            self._finish(key, future, reserved=reserved)
            future.set_result(graph)
        except ProductGraphError as exc:
            self._finish(key, future, reserved=reserved)
            future.set_exception(exc)
        except GraphSnapshotError as exc:
            self._finish(key, future, reserved=reserved)
            future.set_exception(self._from_snapshot_error(repo_id, exc))
        except Exception:  # never leave a waiter hanging
            logger.exception("product graph load failed")
            self._finish(key, future, reserved=reserved)
            future.set_exception(
                ProductGraphError(UNAVAILABLE, "repository graph unavailable")
            )

    def _from_snapshot_error(
        self, repo_id: str, exc: GraphSnapshotError
    ) -> ProductGraphError:
        if exc.status_code == 409:
            current, status = self._generation(repo_id)
            details = {"current_generation_id": current} if current else {}
            return ProductGraphError(STALE, "repository generation changed", details)
        return ProductGraphError(UNAVAILABLE, "repository graph unavailable")

    def _admit(self, repo_id: str, generation_id: str) -> GraphSize:
        body = self._size(repo_id, generation_id)
        size = GraphSize(
            node_count=body["node_count"],
            relationship_count=body["relationship_count"],
            node_identity_bytes=body["node_identity_bytes"],
            relationship_metadata_bytes=body["relationship_metadata_bytes"],
        )
        limits = self.limits
        checks = (
            ("nodes", size.node_count, limits.max_nodes),
            ("relationships", size.relationship_count, limits.max_relationships),
            (
                "relationship_metadata_bytes",
                size.relationship_metadata_bytes,
                limits.max_metadata_bytes,
            ),
            ("estimated_graph_bytes", limits.estimate(size), limits.max_graph_bytes),
        )
        for name, measured, allowed in checks:
            if measured > allowed:
                raise ProductGraphError(
                    RESOURCE_LIMIT,
                    "repository graph exceeds the supported size",
                    {"limit": name, "measured": measured, "allowed": allowed},
                )
        return size


_default: Optional[ProductGraphAccess] = None
_default_lock = threading.Lock()


def default_access() -> ProductGraphAccess:
    global _default
    with _default_lock:
        if _default is None:
            _default = ProductGraphAccess()
        return _default
