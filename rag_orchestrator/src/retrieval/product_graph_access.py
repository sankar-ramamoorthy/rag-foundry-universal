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
  anything else is refused.
* Only ADMITTED graphs are served. The product cache is this module's own: a
  graph in the shared legacy cache (loaded with no size check) is never
  returned here, however it got there. It does count toward the memory budget
  below.
* Admission precedes materialisation: the size read (counts and byte volumes)
  is compared with explicit limits before any export is requested.
* One load per (repository, generation) is shared by every simultaneous
  caller, and cold loads of ALL repositories pass one global gate.
* Publication is ordered. Every generation lookup takes a ticket when it is
  issued, and only the newest ticket is recorded. A graph is cached only if the
  newest recorded observation still names its generation, and never over an
  entry published on a newer observation. A slow G1 load can therefore not
  replace a G2 graph published in the meantime.
* A caller waits a bounded time. If the load is not done it gets
  `unavailable` with a retry hint, and the load still finishes into the cache.

Memory accounting (one rule, two bounds). `estimate` is a conservative PEAK
figure. Each load reserves its estimate against `max_inflight_bytes` from
admission until it finishes. A published graph then counts its estimate against
`max_resident_bytes` together with every graph in the legacy cache (estimated
from its counts, never admitted); when the total is over, the legacy cache is
evicted first, then least-recently-used product graphs, never the graph just
published. In-flight and resident are separate budgets, so the process can hold
both at once. Legacy loads are not gated by this module: a legacy graph that
arrives after a product publication is counted at the next one.

All limits are DEVELOPMENT DEFAULTS, configurable through `PRODUCT_GRAPH_*`
environment variables (`AdmissionLimits.from_environ`). They come from
synthetic measurements on a Windows workstation
(DOCS/test_results/2026-12-23-578-s0-foundations.md) and are not a product
statement about repository size; production sizing is set separately on the
Linux deployment host.
"""

import logging
import os
import threading
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from time import monotonic
from typing import Callable, Mapping, Optional

from src.retrieval import codebase_queries, codebase_utils, product_graph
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


_ENV_FIELDS = {
    "max_nodes": ("PRODUCT_GRAPH_MAX_NODES", int),
    "max_relationships": ("PRODUCT_GRAPH_MAX_RELATIONSHIPS", int),
    "max_metadata_bytes": ("PRODUCT_GRAPH_MAX_METADATA_BYTES", int),
    "max_graph_bytes": ("PRODUCT_GRAPH_MAX_GRAPH_BYTES", int),
    "max_inflight_bytes": ("PRODUCT_GRAPH_MAX_INFLIGHT_BYTES", int),
    "max_resident_bytes": ("PRODUCT_GRAPH_MAX_RESIDENT_BYTES", int),
    "max_concurrent_loads": ("PRODUCT_GRAPH_MAX_CONCURRENT_LOADS", int),
    "max_queued_loads": ("PRODUCT_GRAPH_MAX_QUEUED_LOADS", int),
    "cold_wait_seconds": ("PRODUCT_GRAPH_COLD_WAIT_SECONDS", float),
}


@dataclass(frozen=True)
class AdmissionLimits:
    """Development defaults, all overridable (see `from_environ`)."""

    # Defaults from the reviewed S0 measurements: the largest graph measured was
    # 100,000 nodes and 200,000 relationships (about 786 MB peak growth, 3.9 s
    # cold build on a Windows workstation). They are starting points for
    # development, not product limits.
    max_nodes: int = 100_000
    max_relationships: int = 200_000
    max_metadata_bytes: int = 110 * 1024 * 1024
    max_graph_bytes: int = 1024 * 1024 * 1024  # estimated peak, one graph
    max_inflight_bytes: int = 1024 * 1024 * 1024  # loads running together
    max_resident_bytes: int = 1024 * 1024 * 1024  # cached graphs, both caches
    max_concurrent_loads: int = 1
    max_queued_loads: int = 4
    cold_wait_seconds: float = 12.0
    # Estimator of peak process growth in bytes, fitted to nine measured
    # points. It is 1% to 8% ABOVE the measurement on eight of them, 95% above
    # on a base-name-heavy one and about 13% BELOW on the smallest (about 1 MB,
    # where fixed interpreter overhead dominates). It is not a bound at small
    # sizes; the limits above are what bound large ones. The node figure is the
    # fitted 2,500 plus 400 for the symbol index (S1: 40.2 MB retained for
    # 99,995 nodes whose names are all distinct, the worst case).
    bytes_per_node: int = 2_900
    bytes_per_relationship: int = 1_400
    metadata_factor: float = 8.0
    identity_factor: float = 8.0
    # Legacy graphs carry no byte volumes; each stored list element (a call
    # site, a base name) is estimated at 8 x about 5 serialized bytes.
    bytes_per_metadata_element: int = 40

    def __post_init__(self) -> None:
        positive = (
            "max_nodes",
            "max_relationships",
            "max_metadata_bytes",
            "max_graph_bytes",
            "max_inflight_bytes",
            "max_resident_bytes",
            "max_concurrent_loads",
        )
        for name in positive:
            if getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 1")
        if self.max_queued_loads < 0:
            raise ValueError("max_queued_loads must not be negative")
        if self.cold_wait_seconds <= 0:
            raise ValueError("cold_wait_seconds must be positive")
        # A graph the per-graph bound admits must fit both budgets, or it could
        # never be loaded or never be kept.
        if self.max_graph_bytes > self.max_inflight_bytes:
            raise ValueError("max_graph_bytes must not exceed max_inflight_bytes")
        if self.max_graph_bytes > self.max_resident_bytes:
            raise ValueError("max_graph_bytes must not exceed max_resident_bytes")

    @classmethod
    def from_environ(
        cls, environ: Optional[Mapping[str, str]] = None
    ) -> "AdmissionLimits":
        """Defaults overridden by `PRODUCT_GRAPH_*`; a malformed or
        inconsistent value raises `ValueError` naming the variable, so a
        misconfiguration fails at start-up instead of silently using a default."""
        env = os.environ if environ is None else environ
        values: dict = {}
        for field, (variable, kind) in _ENV_FIELDS.items():
            raw = env.get(variable)
            if raw is None or raw == "":
                continue
            try:
                values[field] = kind(raw)
            except ValueError:
                raise ValueError(f"{variable} must be a number, got {raw!r}") from None
        try:
            return cls(**values)
        except ValueError as exc:
            raise ValueError(f"invalid product graph limits: {exc}") from None

    def estimate(self, size: GraphSize) -> int:
        return int(
            self.bytes_per_node * size.node_count
            + self.bytes_per_relationship * size.relationship_count
            + self.metadata_factor * size.relationship_metadata_bytes
            + self.identity_factor * size.node_identity_bytes
        )

    def estimate_graph(self, graph: CodebaseGraph) -> int:
        """Cost of a graph already in memory: the figure it was admitted under,
        or, for a legacy-loaded one, an estimate from its counts (memoised)."""
        if graph.admitted_cost is not None:
            return graph.admitted_cost
        if graph.estimated_cost is None:
            edges = sum(
                len(targets)
                for node in graph.nodes.values()
                for targets in node.out_edges.values()
            )
            elements = sum(
                len(value) if isinstance(value, (list, tuple)) else 1
                for metadata in graph.edge_metadata.values()
                for value in metadata.values()
            )
            identity = sum(
                len(node.canonical_id) + len(node.file_path or "")
                for node in graph.nodes.values()
            )
            graph.estimated_cost = int(
                self.bytes_per_node * len(graph.nodes)
                + self.bytes_per_relationship * edges
                + self.bytes_per_metadata_element * elements
                + self.identity_factor * identity
            )
        return graph.estimated_cost


GenerationLookup = Callable[[str], "tuple[Optional[str], str]"]
SizeLookup = Callable[[str, str], dict]
Loader = Callable[..., CodebaseGraph]


@dataclass
class _Entry:
    generation_id: str
    graph: CodebaseGraph
    ticket: int  # the observation that justified publishing this graph


class ProductGraphAccess:
    def __init__(
        self,
        limits: Optional[AdmissionLimits] = None,
        *,
        generation_lookup: Optional[GenerationLookup] = None,
        size_lookup: Optional[SizeLookup] = None,
        loader: Optional[Loader] = None,
        indexer: Optional[Callable[[CodebaseGraph], object]] = None,
    ):
        self.limits = limits or AdmissionLimits()
        # Built once per admitted graph, before it is published, so a request
        # never pays for it (and never scans the graph to answer a name query).
        self._index = indexer or product_graph.ensure_symbol_index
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
        # Load bookkeeping (single flight, reservations, queue depth).
        self._lock = threading.Lock()
        self._inflight: dict[tuple[str, str], Future] = {}
        self._reserved_bytes = 0
        self._pending = 0  # running + queued loader jobs
        # The product cache: admitted graphs only, one generation per repository,
        # least recently used first. Lock order: _cache_lock, then the legacy
        # cache lock, then _obs_lock (never the reverse).
        self._cache: "OrderedDict[str, _Entry]" = OrderedDict()
        self._cache_lock = threading.Lock()
        # Ordered generation observations (see `_observe`).
        self._obs_lock = threading.Lock()
        self._ticket = 0
        self._obs: dict[str, tuple[int, Optional[str], str]] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=self.limits.max_concurrent_loads,
            thread_name_prefix="product-graph-load",
        )

    # ---- public ----------------------------------------------------------

    def ensure_current(self, repo_id: str, generation_id: str) -> None:
        """Raise unless `generation_id` is the repository's ready generation.
        Used at entry and again before any result is returned (FR-060)."""
        current, status, _ = self._observe(repo_id)
        if current is None or status != "ready":
            raise ProductGraphError(UNAVAILABLE, f"repository graph is {status}")
        if current != generation_id:
            raise ProductGraphError(
                STALE,
                "repository generation is not the requested generation",
                {"current_generation_id": current},
            )

    def acquire(
        self,
        repo_id: str,
        generation_id: str,
        wait_seconds: Optional[float] = None,
    ) -> CodebaseGraph:
        """The validated graph of exactly `generation_id`, or a product error.
        A cold load is waited for at most `wait_seconds` (default: the
        configured cold wait; a caller with less request time left passes less)."""
        wait = self.limits.cold_wait_seconds
        if wait_seconds is not None:
            wait = min(wait, wait_seconds)
        deadline = monotonic() + wait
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

    def cached_generation(self, repo_id: str) -> Optional[str]:
        """The generation this module has cached for a repository, if any."""
        with self._cache_lock:
            entry = self._cache.get(repo_id)
            return entry.generation_id if entry else None

    # ---- ordered observations --------------------------------------------

    def _observe(self, repo_id: str) -> tuple[Optional[str], str, int]:
        """Read the repository's current generation under a ticket taken when
        the read is ISSUED. Only the observation with the newest ticket is
        recorded, so a slow read that returns an older answer after a newer
        read has already been recorded cannot move the record backwards."""
        with self._obs_lock:
            self._ticket += 1
            ticket = self._ticket
        current, status = self._generation(repo_id)
        with self._obs_lock:
            recorded = self._obs.get(repo_id)
            if recorded is None or ticket > recorded[0]:
                self._obs[repo_id] = (ticket, current, status)
        return current, status, ticket

    # ---- the product cache -----------------------------------------------

    def _cached(self, repo_id: str, generation_id: str) -> Optional[CodebaseGraph]:
        with self._cache_lock:
            entry = self._cache.get(repo_id)
            if entry is None or entry.generation_id != generation_id:
                return None
            if entry.graph.ingestion_id != generation_id:
                return None
            self._cache.move_to_end(repo_id)
            return entry.graph

    def _publish(
        self, repo_id: str, generation_id: str, graph: CodebaseGraph, ticket: int
    ) -> None:
        """Cache an admitted graph if, and only if, it is still the newest
        thing known. Raises `stale` otherwise (the caller is not served it)."""
        with self._cache_lock:
            with self._obs_lock:
                recorded = self._obs.get(repo_id)
            if (
                recorded is None
                or recorded[1] != generation_id
                or recorded[2] != "ready"
            ):
                current = recorded[1] if recorded else None
                raise ProductGraphError(
                    STALE,
                    "repository generation changed during the load",
                    {"current_generation_id": current} if current else {},
                )
            existing = self._cache.get(repo_id)
            if existing is not None and existing.ticket > ticket:
                raise ProductGraphError(
                    STALE, "a newer graph was published for this repository"
                )
            self._cache[repo_id] = _Entry(generation_id, graph, ticket)
            self._cache.move_to_end(repo_id)
            self._enforce_resident(keep=repo_id)

    def _enforce_resident(self, keep: str) -> None:
        """Hold the resident bound over both caches. Caller holds _cache_lock."""
        limits = self.limits
        legacy_lock = codebase_utils._repo_graphs_lock
        legacy = codebase_utils._repo_graphs
        with legacy_lock:
            total = sum(limits.estimate_graph(g) for _, g in legacy.values())
            total += sum(limits.estimate_graph(e.graph) for e in self._cache.values())
            while total > limits.max_resident_bytes and legacy:
                _, (_, graph) = legacy.popitem(last=False)
                total -= limits.estimate_graph(graph)
        for repo in list(self._cache):
            if total <= limits.max_resident_bytes:
                break
            if repo == keep:
                continue
            total -= limits.estimate_graph(self._cache.pop(repo).graph)

    def resident_estimate(self) -> int:
        """Estimated bytes held by both caches (diagnostics and tests)."""
        with self._cache_lock:
            with codebase_utils._repo_graphs_lock:
                legacy = sum(
                    self.limits.estimate_graph(g)
                    for _, g in codebase_utils._repo_graphs.values()
                )
            return legacy + sum(
                self.limits.estimate_graph(e.graph) for e in self._cache.values()
            )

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
            # The final observation, then ordered publication: a turnover during
            # the load, or a newer graph published meanwhile, ends `stale`.
            self._index(graph)
            _, _, ticket = self._observe(repo_id)
            graph.admitted_cost = cost
            self._publish(repo_id, generation_id, graph, ticket)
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
            current, _, _ = self._observe(repo_id)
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
            _default = ProductGraphAccess(AdmissionLimits.from_environ())
        return _default
