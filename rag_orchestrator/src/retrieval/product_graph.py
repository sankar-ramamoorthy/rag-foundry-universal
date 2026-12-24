# rag_orchestrator/src/retrieval/product_graph.py
"""
Spec 028 (MCP-2, #578): the product graph operations' view of a stored node.

Pure functions over `CodebaseGraph` / `Node` (no I/O). S0 holds the identity
and visibility rules every operation depends on; S1 adds the name index and the
exact candidate search behind `symbols`; edge enumeration and the trace come in
later slices.

Why the symbol path is derived, not read (research E8, D11). The persisted
`symbol_path` column is NULL for every node the current assembler writes, so it
cannot be used. A canonical identity is *defined* as `path` for a file and
`path#symbol_path` for a symbol (ADR-031), so the symbol path is recoverable
from the stored relative path and the identity. A derivation is accepted only
if rebuilding the identity from the derived parts reproduces the stored one;
anything else is not a code symbol and is outside the visible class (fail
closed). This works for every generation, including those written before the
export carried ranges, with no re-ingestion.
"""

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional

from shared.source_kind import CODE_DOC_TYPES

from src.retrieval.codebase_queries import CodebaseGraph, Node

PLACEHOLDER_DOC_TYPE = "external"
SYMBOL_PLACEHOLDER_PREFIX = "EXTERNAL_SYMBOL:"
MODULE_PLACEHOLDER_PREFIX = "EXTERNAL_MODULE:"
IMPORT_SYMBOL_PREFIX = "import:"


class NodeClass(str, Enum):
    CODE_SYMBOL = "code_symbol"
    FILE = "file"
    IMPORT_RECORD = "import_record"
    PLACEHOLDER_SYMBOL = "placeholder_symbol"
    PLACEHOLDER_MODULE = "placeholder_module"
    # Markdown, configuration, anything with an unknown document type, and any
    # node whose identity cannot be reconstructed from its stored path.
    OTHER = "other"


class Role(str, Enum):
    """How a node is being used by an operation, for the visibility rule."""

    ANCHOR = "anchor"  # what the caller names; must be a code symbol or file
    ENDPOINT = "endpoint"  # either end of a returned edge
    TARGET = "target"  # the far end of an edge walked away from the anchor


@dataclass(frozen=True)
class Classified:
    kind: NodeClass
    # The derived, reconstruction-verified symbol path; None for a file node,
    # a placeholder and any OTHER node.
    symbol_path: str | None = None


def _normalise_path(path: str) -> str:
    # The same cleaning `build_canonical_id` applies (ADR-031). Duplicated, not
    # imported: the orchestrator does not import ingestion code.
    return path.replace("\\", "/").strip("/")


def derive_symbol_path(canonical_id: str, relative_path: str) -> str | None | bool:
    """The symbol path of an identity under its stored path.

    Returns the symbol path, `None` for a file identity (identity equals the
    path), or `False` when the identity cannot be reconstructed from the path
    (not a code identity). Never splits on the first `#`: a path may contain
    one, and the stored path decides.
    """
    path = _normalise_path(relative_path)
    if not path:
        return False
    if canonical_id == path:
        return None
    prefix = path + "#"
    if not canonical_id.startswith(prefix):
        return False
    symbol = canonical_id[len(prefix) :]
    if not symbol or symbol != symbol.strip():
        return False
    rebuilt = f"{path}#{symbol}"  # build_canonical_id(path, symbol)
    return symbol if rebuilt == canonical_id else False


def classify(node: Node) -> Classified:
    """Classify a stored node from stored facts only."""
    cid, doc_type = node.canonical_id, node.doc_type
    if doc_type == PLACEHOLDER_DOC_TYPE:
        if cid.startswith(SYMBOL_PLACEHOLDER_PREFIX):
            return Classified(NodeClass.PLACEHOLDER_SYMBOL)
        if cid.startswith(MODULE_PLACEHOLDER_PREFIX):
            return Classified(NodeClass.PLACEHOLDER_MODULE)
        return Classified(NodeClass.OTHER)
    if doc_type not in CODE_DOC_TYPES:
        return Classified(NodeClass.OTHER)
    symbol = derive_symbol_path(cid, node.file_path)
    if symbol is False:
        return Classified(NodeClass.OTHER)
    if symbol is None:
        return Classified(NodeClass.FILE)
    assert isinstance(symbol, str)
    if symbol.startswith(IMPORT_SYMBOL_PREFIX):
        return Classified(NodeClass.IMPORT_RECORD, symbol)
    return Classified(NodeClass.CODE_SYMBOL, symbol)


VisibilityPredicate = Callable[[Classified, Role], bool]


def default_visibility(classified: Classified, role: Role) -> bool:
    """The visible class (spec 028 FR-081): code symbols and file nodes of code
    files; import records and the defined placeholders only as the far end of an
    edge (never as an anchor); nothing else.

    Import records are source structure (a file DEFINES them) so they are
    ordinary edge endpoints, but they are not something a caller can anchor a
    query on. Placeholders are targets only (research D3).

    One function on purpose: a future restriction (for example files withheld
    by credential screening, #548) is added here and takes effect for every
    operation, anchor and endpoint. Everything not listed is withheld.
    """
    kind = classified.kind
    if kind in (NodeClass.CODE_SYMBOL, NodeClass.FILE):
        return True
    if kind in (
        NodeClass.IMPORT_RECORD,
        NodeClass.PLACEHOLDER_SYMBOL,
        NodeClass.PLACEHOLDER_MODULE,
    ):
        return role is not Role.ANCHOR
    return False  # Markdown, configuration, unreconstructible identities


# The one place visibility is decided. Operations call `visible`, never
# `default_visibility` directly, so replacing this predicate (tests do, and a
# future screening restriction will) takes effect everywhere.
VISIBILITY: VisibilityPredicate = default_visibility


def visible(classified: Classified, role: Role) -> bool:
    return VISIBILITY(classified, role)


# --- S1: the name index and exact candidate search ------------------------------

# The largest candidate set one query may produce. A name shared by more
# entities than this is a limit, never a truncated list presented as complete.
MAX_MATCHES = 10_000


@dataclass(frozen=True)
class SymbolEntry:
    canonical_id: str
    path: str  # the stored relative path
    symbol_path: str  # derived and verified (D11)
    start_line: Optional[int]  # the stored range, if any (verified at ingestion)
    end_line: Optional[int]


class SymbolIndex:
    """Visible code symbols of one generation, keyed for exact lookup. Built once
    when the graph is admitted; lookups are O(matches), never a graph scan."""

    def __init__(self) -> None:
        self.by_canonical: dict[str, SymbolEntry] = {}
        self.by_qualified: dict[str, list[SymbolEntry]] = {}
        self.by_bare: dict[str, list[SymbolEntry]] = {}

    @property
    def symbol_count(self) -> int:
        return len(self.by_canonical)


def bare_name(symbol_path: str) -> str:
    return symbol_path.rsplit(".", 1)[-1]


def build_symbol_index(graph: CodebaseGraph) -> SymbolIndex:
    index = SymbolIndex()
    for canonical_id in sorted(graph.nodes):  # sorted: every list below is ordered
        node = graph.nodes[canonical_id]
        classified = classify(node)
        if classified.kind is not NodeClass.CODE_SYMBOL:
            continue
        if not visible(classified, Role.ANCHOR):
            continue
        symbol = classified.symbol_path
        assert symbol is not None
        entry = SymbolEntry(
            canonical_id, node.file_path, symbol, node.start_line, node.end_line
        )
        index.by_canonical[canonical_id] = entry
        index.by_qualified.setdefault(symbol, []).append(entry)
        index.by_bare.setdefault(bare_name(symbol), []).append(entry)
    return index


def ensure_symbol_index(graph: CodebaseGraph) -> SymbolIndex:
    index = graph.symbol_index
    if not isinstance(index, SymbolIndex):
        index = build_symbol_index(graph)
        graph.symbol_index = index
    return index


class TooManyMatches(Exception):
    def __init__(self, measured: int):
        super().__init__("too many matches")
        self.measured = measured


@dataclass(frozen=True)
class SymbolMatches:
    """Every match for one query, in canonical-identity order. `entries` is the
    whole set (the count is exact); a page is a slice of it."""

    entries: list[SymbolEntry]

    @property
    def count(self) -> int:
        return len(self.entries)

    @property
    def resolution(self) -> str:
        return (
            "none"
            if not self.entries
            else "unique"
            if len(self.entries) == 1
            else "ambiguous"
        )

    def page(self, after: Optional[str], limit: int) -> list[SymbolEntry]:
        """Up to `limit` entries whose identity sorts after `after` (a stable
        key, not an offset)."""
        ids = [e.canonical_id for e in self.entries]
        start = 0 if after is None else bisect_right(ids, after)
        return self.entries[start : start + limit]


def search_symbols(
    index: SymbolIndex, query: str, path: Optional[str] = None
) -> SymbolMatches:
    """Entities whose canonical identity, graph-qualified name or bare name is
    exactly `query` (case-sensitive), optionally only in the stored file `path`.
    Raises `TooManyMatches` instead of building an oversized set."""
    direct = index.by_canonical.get(query)
    if direct is not None:
        found = [direct]
    else:
        merged = {e.canonical_id: e for e in index.by_qualified.get(query, [])}
        merged.update((e.canonical_id, e) for e in index.by_bare.get(query, []))
        found = [merged[k] for k in sorted(merged)]
    if path is not None:
        found = [e for e in found if e.path == path]
    if len(found) > MAX_MATCHES:
        raise TooManyMatches(len(found))
    return SymbolMatches(found)


# --- S2: direct relationships ---------------------------------------------------
#
# Direct adjacency: every stored edge around one anchor for the selected types,
# in the stored orientation. Unlike the legacy trace walk (a first-discovery
# tree, characterized by #572) nothing is attributed to a first parent, so a
# diamond keeps both inbound edges, a self-loop is kept, and several types
# between one pair are separate records.

RELATIONSHIP_TYPES = ("CALL", "DEFINES", "IMPORTS", "INHERITS", "OVERRIDES")
DEFAULT_RELATIONSHIP_TYPES = ("CALL",)

# Evidence lists (call sites, imported names, bases) are bounded by declaration:
# at most this many are returned, with the exact recorded count and a flag
# (spec FR-025). The cap is the one deliberate exception to "refuse, never clip".
EVIDENCE_LIST_CAP = 64

# The most stored edges one request will enumerate for one anchor and selection.
# A hub with more is a limit, never a truncated list presented as complete.
MAX_EDGE_SCAN = 20_000

# Resolution of an edge target (FR-050). No state means "external dependency".
INDEXED_TARGET = "indexed_target"
UNRESOLVED_NAME = "unresolved_name"
UNRESOLVED_IMPORT_ROOT = "unresolved_import_root"

# Machine-readable limitation codes the route turns into envelope limitations.
NOTE_COUNT_MISMATCH = "call_site_count_disagrees_with_list"
NOTE_EVIDENCE_MALFORMED = "edge_evidence_malformed"
NOTE_DUPLICATE_RECORDS = "duplicate_stored_records"


class TooManyEdges(Exception):
    def __init__(self, measured: int):
        super().__init__("too many edges")
        self.measured = measured


@dataclass(frozen=True)
class AnchorInfo:
    canonical_id: str
    path: str
    symbol_path: Optional[str]  # None for a file node


@dataclass(frozen=True, order=True)
class EdgeKey:
    """The sort key of a stored edge and its stored orientation. Field order is
    the contract's ordering: (relation type, from identity, to identity)."""

    relation_type: str
    from_id: str
    to_id: str


@dataclass(frozen=True)
class EdgeRecord:
    from_id: str
    relation_type: str
    to_id: str
    from_path: Optional[str]
    to_path: Optional[str]
    target_resolution: str
    symbolic_label: Optional[str]
    stored_record_count: int
    evidence: dict


@dataclass(frozen=True)
class RelationshipSet:
    """The whole filtered, visible edge set around an anchor. `keys` is exact
    and sorted; evidence is built only for the page returned."""

    anchor: AnchorInfo
    direction: str
    relation_types: tuple[str, ...]
    keys: list[EdgeKey]
    # True when at least one edge was removed because an endpoint is withheld.
    # Carries no count and no identity (FR-081).
    limited_visibility: bool

    @property
    def count(self) -> int:
        return len(self.keys)

    def page(self, after: Optional[EdgeKey], limit: int) -> list[EdgeKey]:
        start = 0 if after is None else bisect_right(self.keys, after)
        return self.keys[start : start + limit]


def resolve_anchor(graph: CodebaseGraph, canonical_id: str) -> Optional[AnchorInfo]:
    """The anchor for an exact identity, or None. Absent, placeholder, import
    record, Markdown, configuration and withheld nodes all give None, so the
    caller cannot tell them apart (FR-081, E3a)."""
    node = graph.nodes.get(canonical_id)
    if node is None:
        return None
    classified = classify(node)
    if classified.kind not in (NodeClass.CODE_SYMBOL, NodeClass.FILE):
        return None
    if not visible(classified, Role.ANCHOR):
        return None
    return AnchorInfo(canonical_id, node.file_path, classified.symbol_path)


def enumerate_relationships(
    graph: CodebaseGraph,
    anchor: AnchorInfo,
    direction: str,
    relation_types: tuple[str, ...],
) -> RelationshipSet:
    """Every stored edge of the selected types around `anchor`, in the stored
    orientation, ordered by (relation type, from identity, to identity).

    An edge whose other endpoint is withheld is removed whole, before counting
    and paging, so nothing of a withheld node (its identity, path or evidence)
    can appear, including through an incoming query. Raises `TooManyEdges` when
    the VISIBLE selection holds more than `MAX_EDGE_SCAN` (the measured figure
    never includes an edge that is withheld). The work is bounded by the graph
    admission limit on relationships, so classifying every stored edge first is
    cheap; nothing is ever sorted or described past the bound.
    """
    node = graph.nodes[anchor.canonical_id]
    table = node.out_edges if direction == "outgoing" else node.in_edges
    selected = sorted(set(relation_types))
    keys: list[EdgeKey] = []
    limited = False
    for rel in selected:
        for other in table.get(rel, ()):
            if not visible(classify(other), Role.ENDPOINT):
                limited = True
                continue
            if direction == "outgoing":
                keys.append(EdgeKey(rel, anchor.canonical_id, other.canonical_id))
            else:
                keys.append(EdgeKey(rel, other.canonical_id, anchor.canonical_id))
    if len(keys) > MAX_EDGE_SCAN:
        raise TooManyEdges(len(keys))
    keys.sort()
    return RelationshipSet(anchor, direction, tuple(selected), keys, limited)


def _placeholder_label(canonical_id: str) -> str:
    for prefix in (SYMBOL_PLACEHOLDER_PREFIX, MODULE_PLACEHOLDER_PREFIX):
        if canonical_id.startswith(prefix):
            return canonical_id[len(prefix) :]
    return canonical_id


def _resolution(node: Node) -> tuple[str, Optional[str]]:
    """(resolution state, symbolic label) of an edge target, from the stored
    node facts; never from a confidence value (FR-050)."""
    kind = classify(node).kind
    if kind is NodeClass.PLACEHOLDER_SYMBOL:
        return UNRESOLVED_NAME, _placeholder_label(node.canonical_id)
    if kind is NodeClass.PLACEHOLDER_MODULE:
        return UNRESOLVED_IMPORT_ROOT, _placeholder_label(node.canonical_id)
    return INDEXED_TARGET, None


def _path_of(node: Node) -> Optional[str]:
    if classify(node).kind in (
        NodeClass.PLACEHOLDER_SYMBOL,
        NodeClass.PLACEHOLDER_MODULE,
    ):
        return None
    return node.file_path


def _is_line(value: object) -> bool:
    return type(value) is int and value >= 1


def _confidence(meta: dict, notes: set[str]) -> Optional[float]:
    if "confidence" not in meta:
        return None
    value = meta["confidence"]
    if type(value) in (int, float) and 0 <= value <= 1 and value == value:
        return float(value)
    notes.add(NOTE_EVIDENCE_MALFORMED)
    return None


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


# Work per edge is bounded by the cap, not by what was stored: a stored list may
# hold any number of items (call sites of a hub), so only the part that can be
# returned is inspected. The exact count is the stored list's length (O(1)); an
# item past the cap is neither returned nor examined.


def _call_evidence(meta: dict, notes: set[str]) -> dict:
    evidence: dict = {}
    sites = meta.get("call_sites")
    if sites is not None:
        if isinstance(sites, list) and all(
            _is_line(s) for s in sites[:EVIDENCE_LIST_CAP]
        ):
            # The exact count is the length of the recorded list; a stored
            # `count` that disagrees is reported and not trusted.
            if "count" in meta and meta["count"] != len(sites):
                notes.add(NOTE_COUNT_MISMATCH)
            evidence["call_sites"] = sites[:EVIDENCE_LIST_CAP]
            evidence["call_site_count"] = len(sites)
            evidence["call_sites_truncated"] = len(sites) > EVIDENCE_LIST_CAP
        else:
            notes.add(NOTE_EVIDENCE_MALFORMED)
    confidence = _confidence(meta, notes)
    if confidence is not None:
        evidence["confidence"] = confidence
    return evidence


def _import_evidence(meta: dict, notes: set[str]) -> dict:
    pairs = meta.get("imports")
    if pairs is None:
        return {}
    ok = isinstance(pairs, list) and all(
        isinstance(p, (list, tuple))
        and len(p) == 2
        and _text(p[0])
        and (p[1] is None or _text(p[1]))
        for p in pairs[:EVIDENCE_LIST_CAP]
    )
    if not ok:
        notes.add(NOTE_EVIDENCE_MALFORMED)
        return {}
    shown = [{"name": p[0], "alias": p[1]} for p in pairs[:EVIDENCE_LIST_CAP]]
    return {
        "imports": shown,
        "import_count": len(pairs),
        "imports_truncated": len(pairs) > EVIDENCE_LIST_CAP,
    }


def _inherit_evidence(meta: dict, notes: set[str]) -> dict:
    evidence: dict = {}
    bases = meta.get("bases")
    if bases is not None:
        if isinstance(bases, list) and all(_text(b) for b in bases[:EVIDENCE_LIST_CAP]):
            evidence["bases"] = bases[:EVIDENCE_LIST_CAP]
            evidence["base_count"] = len(bases)
            evidence["bases_truncated"] = len(bases) > EVIDENCE_LIST_CAP
        else:
            notes.add(NOTE_EVIDENCE_MALFORMED)
    confidence = _confidence(meta, notes)
    if confidence is not None:
        evidence["confidence"] = confidence
    return evidence


def _override_evidence(meta: dict, notes: set[str]) -> dict:
    name = meta.get("method_name")
    if name is None:
        return {}
    if _text(name):
        return {"method_name": name}
    notes.add(NOTE_EVIDENCE_MALFORMED)
    return {}


# The fixed per-type allow-list (FR-022). A type absent here (DEFINES) has no
# evidence; nothing outside these builders is ever returned from the stored
# metadata, so a planted key never reaches a result.
_EVIDENCE = {
    "CALL": _call_evidence,
    "IMPORTS": _import_evidence,
    "INHERITS": _inherit_evidence,
    "OVERRIDES": _override_evidence,
}


def describe_edges(
    graph: CodebaseGraph, keys: list[EdgeKey]
) -> tuple[list[EdgeRecord], set[str]]:
    """Records for the given keys (one page) and the limitation codes they raise."""
    records: list[EdgeRecord] = []
    notes: set[str] = set()
    for key in keys:
        source, target = graph.nodes[key.from_id], graph.nodes[key.to_id]
        triple = (key.from_id, key.to_id, key.relation_type)
        resolution, label = _resolution(target)
        stored = graph.duplicate_counts.get(triple, 1)
        if stored > 1:
            notes.add(NOTE_DUPLICATE_RECORDS)
        build = _EVIDENCE.get(key.relation_type)
        meta = graph.get_edge_metadata(*triple)
        evidence = build(meta, notes) if build and isinstance(meta, dict) else {}
        records.append(
            EdgeRecord(
                key.from_id,
                key.relation_type,
                key.to_id,
                _path_of(source),
                _path_of(target),
                resolution,
                label,
                stored,
                evidence,
            )
        )
    return records, notes


# --- S3: bounded trace -----------------------------------------------------------
#
# A breadth-first FIRST-DISCOVERY tree from one anchor: each node is attributed to
# the first edge that reaches it, so it is not the set of edges (use `relationships`
# for those). Written separately from the legacy `trace_impact.traced_path`, which is
# left untouched; the differential test (C4) pins that the two agree wherever their
# rules overlap. Differences by design: the order is independent of storage (relation
# types alphabetical, neighbours by identity), placeholders are gaps outside the node
# allowance and never traversed, withheld nodes are removed and only flagged.

TRACE_DEFAULT_DEPTH, TRACE_MAX_DEPTH = 2, 6
TRACE_DEFAULT_NODES, TRACE_MAX_NODES = 12, 30
TRACE_MAX_GAPS = 50
# The most visible edges one trace will examine in total (a work bound, not a result
# bound: reaching it is a `resource_limit`, never a shortened tree).
MAX_TRACE_SCAN = 100_000


@dataclass(frozen=True)
class TraceHop:
    depth: int
    parent_id: str
    node: AnchorInfo
    edge: EdgeRecord


@dataclass(frozen=True)
class TraceGap:
    """An edge whose target the index could not bind: not a node, not traversed."""

    parent_id: str
    relation_type: str
    reason: str  # a ResolutionState other than indexed_target
    symbolic_label: Optional[str]
    evidence: dict  # the FR-025 call-site fields for CALL, otherwise empty


@dataclass(frozen=True)
class TraceResult:
    start: AnchorInfo
    direction: str
    relation_types: tuple[str, ...]
    max_depth: int
    max_nodes: int
    max_gaps: int
    hops: list[TraceHop]
    gaps: list[TraceGap]
    depth_limited: bool
    truncated: bool
    gaps_truncated: bool
    limited_visibility: bool
    notes: set[str]


def _node_info(node: Node) -> AnchorInfo:
    return AnchorInfo(node.canonical_id, node.file_path, classify(node).symbol_path)


_PLACEHOLDERS = (NodeClass.PLACEHOLDER_SYMBOL, NodeClass.PLACEHOLDER_MODULE)


class _Walk:
    """The state of one trace; each step is a small method so the rules read
    one at a time."""

    def __init__(self, graph, start, direction, types, max_depth, max_nodes, max_gaps):
        self.graph, self.start = graph, start
        self.outgoing = direction == "outgoing"
        self.direction, self.types = direction, types
        self.max_depth, self.max_nodes, self.max_gaps = max_depth, max_nodes, max_gaps
        self.visited = {start.canonical_id}
        self.hops: list[TraceHop] = []
        self.gaps: list[TraceGap] = []
        self.notes: set[str] = set()
        self.scanned = 0
        self.depth_limited = self.truncated = False
        self.gaps_truncated = self.limited = False

    def neighbours(self, node: Node) -> list[tuple[str, Node, NodeClass]]:
        table = node.out_edges if self.outgoing else node.in_edges
        found: list[tuple[str, Node, NodeClass]] = []
        for rel in self.types:
            for other in sorted(table.get(rel, ()), key=lambda n: n.canonical_id):
                classified = classify(other)
                if not visible(classified, Role.ENDPOINT):
                    self.limited = True  # removed whole: no count, no identity
                    continue
                found.append((rel, other, classified.kind))
        if len(found) > MAX_EDGE_SCAN:
            raise TooManyEdges(len(found))
        self.scanned += len(found)
        if self.scanned > MAX_TRACE_SCAN:
            raise TooManyEdges(self.scanned)
        return found

    def has_frontier(self, node: Node) -> bool:
        """An unexplored matching edge the depth limit cut off: a visible edge to
        anything not yet reached. An unresolved name counts (it is unexplored); it
        is never marked visited, so no separate test is needed for it."""
        return any(
            other.canonical_id not in self.visited
            for _rel, other, _kind in self.neighbours(node)
        )

    def key(self, node: Node, rel: str, other: Node) -> EdgeKey:
        if self.outgoing:
            return EdgeKey(rel, node.canonical_id, other.canonical_id)
        return EdgeKey(rel, other.canonical_id, node.canonical_id)

    def record(self, key: EdgeKey) -> EdgeRecord:
        [record], found = describe_edges(self.graph, [key])
        self.notes |= found
        return record

    def add_gap(self, node: Node, rel: str, key: EdgeKey) -> None:
        if len(self.gaps) >= self.max_gaps:
            self.gaps_truncated = True
            return
        record = self.record(key)
        sites = ("call_sites", "call_site_count", "call_sites_truncated")
        evidence = {k: v for k, v in record.evidence.items() if k in sites}
        self.gaps.append(
            TraceGap(
                node.canonical_id,
                rel,
                record.target_resolution,
                record.symbolic_label,
                evidence,
            )
        )

    def add_hop(self, node: Node, depth: int, other: Node, key: EdgeKey) -> bool:
        """Record `other` as reached from `node`; False when the node cap stops
        the walk (an unvisited indexed node was kept out)."""
        if len(self.hops) >= self.max_nodes:
            self.truncated = True
            return False
        self.visited.add(other.canonical_id)
        info = _node_info(other)
        self.hops.append(TraceHop(depth + 1, node.canonical_id, info, self.record(key)))
        return True

    def expand(self, node: Node, depth: int, queue: deque) -> None:
        for rel, other, kind in self.neighbours(node):
            key = self.key(node, rel, other)
            if kind in _PLACEHOLDERS:
                self.add_gap(node, rel, key)
            elif other.canonical_id in self.visited:
                continue
            elif not self.add_hop(node, depth, other, key):
                return
            else:
                queue.append((other, depth + 1))

    def run(self) -> TraceResult:
        queue: deque[tuple[Node, int]] = deque(
            [(self.graph.nodes[self.start.canonical_id], 0)]
        )
        while queue and not self.truncated:
            node, depth = queue.popleft()
            if depth >= self.max_depth:
                self.depth_limited = self.depth_limited or self.has_frontier(node)
            else:
                self.expand(node, depth, queue)
        if self.truncated:
            # The walk stopped early, but a node waiting at the depth limit still
            # says whether the depth limit also cut something off.
            for node, depth in queue:
                if depth >= self.max_depth and not self.depth_limited:
                    self.depth_limited = self.has_frontier(node)
        return TraceResult(
            self.start,
            self.direction,
            self.types,
            self.max_depth,
            self.max_nodes,
            self.max_gaps,
            self.hops,
            self.gaps,
            self.depth_limited,
            self.truncated,
            self.gaps_truncated,
            self.limited,
            self.notes,
        )


def trace(
    graph: CodebaseGraph,
    start: AnchorInfo,
    direction: str,
    relation_types: tuple[str, ...],
    max_depth: int,
    max_nodes: int,
    max_gaps: int = TRACE_MAX_GAPS,
) -> TraceResult:
    """The bounded first-discovery tree around `start` (spec 028 FR-030 to FR-034).

    Order: depth, then discovery order, relation types alphabetical, neighbours by
    canonical identity: independent of how the rows were stored. Raises
    `TooManyEdges` when the walk would examine more than `MAX_TRACE_SCAN` visible
    edges (or a single node has more than `MAX_EDGE_SCAN`)."""
    types = tuple(sorted(set(relation_types)))
    return _Walk(graph, start, direction, types, max_depth, max_nodes, max_gaps).run()
