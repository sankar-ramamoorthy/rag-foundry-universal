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
