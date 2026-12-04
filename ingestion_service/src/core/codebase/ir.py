# ingestion_service/src/core/codebase/ir.py
"""
Language-agnostic intermediate representation (WP-L1,
DOCS/audit/03-Multi-Language-Graph-Plan.md §2). Every extractor emits
an ExtractionResult; GraphAssembler is the only thing that resolves
identity, imports, calls, and inheritance — it never inspects a
language's own syntax tree.

InheritRecord exists for extractors where a base/trait reference isn't
naturally expressed as class metadata (e.g. Rust's `impl Trait for
Type`, WP-L3). Python/TS keep base-class strings on
SymbolRecord.metadata["bases"] instead, since `extends`/`implements` are
declared inline on the class itself; Rust's RustExtractor emits
InheritRecord instead, because an `impl Trait for Type` block can live
in a different file than either Type or Trait's own definition —
GraphAssembler._resolve_inherit_records resolves both `child_symbol_path`
(here: the impl target's as-written type name, not necessarily a
locally-known symbol_path) and `parent_name` independently, relative to
the impl block's own file, rather than assuming either is already a
known local entity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from typing import Literal


@dataclass(frozen=True)
class SymbolRecord:
    kind: str  # MODULE|CLASS|FUNCTION|METHOD|IMPORT|... (extractor-defined)
    name: str
    symbol_path: Optional[str]  # None for MODULE; dot-separated otherwise
    parent_symbol_path: Optional[str]  # None if the parent is the module itself
    span: Optional[Tuple[int, int]]  # (lineno, end_lineno)
    text: str
    signature: Optional[str] = None
    docstring: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImportRecord:
    raw_module: str  # dotted module path as written (relative-import
                      # base is resolved by ModulePathConvention, not here)
    imported_name: Optional[str]  # None for `import X`; symbol for `from X import Y`
    alias: Optional[str]  # the `as` binding, if any
    parent_symbol_path: Optional[str]
    span: Optional[Tuple[int, int]]
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CallSite:
    callee_name: str
    receiver: Optional[str]
    caller_symbol_path: Optional[str]  # None if the call is at module scope
    span: Optional[Tuple[int, int]]
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InheritRecord:
    child_symbol_path: str
    parent_name: str  # unresolved name/path text
    kind: str  # EXTENDS|IMPLEMENTS|TRAIT_IMPL
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DeclarationOccurrence:
    qualified_name: str
    kind: str
    owner_ordinal: int | None
    verified_span: tuple[int, int] | None


# Why a non-empty inventory is never reported as complete. Extraction
# completeness, source fidelity and product equivalence are different claims;
# this states only the first and does not deny or assert the others.
COMPLETENESS_NOT_ESTABLISHED = (
    "Completeness within the declared extraction scope has not been "
    "independently established."
)


@dataclass(frozen=True)
class DeclarationCoverage:
    status: Literal["partial", "verified_empty"]
    scope: str
    reason: str


@dataclass(frozen=True)
class ExtractionResult:
    """Everything one extractor produces for one file."""
    symbols: List[SymbolRecord]
    imports: List[ImportRecord] = field(default_factory=list)
    calls: List[CallSite] = field(default_factory=list)
    inherits: List[InheritRecord] = field(default_factory=list)
    # None means this extractor supplied no occurrence inventory.
    occurrences: list[DeclarationOccurrence] | None = None
    occurrence_coverage: DeclarationCoverage | None = None
