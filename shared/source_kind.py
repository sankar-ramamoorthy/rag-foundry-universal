# shared/source_kind.py
"""
Spec 024 (issue #430): whether a cited file is code or documentation.

Deterministic and shared, so both services give the same answer for the same
file. The indexed doc type decides. The path suffix is used only when no doc
type is known, which is the case for investigation evidence; each extractor is
selected by suffix, so the two agree for repository files.

A kind says what was cited. It does not say that a statement is true.
"""

from typing import Iterable, Literal, Optional

SourceKind = Literal["code", "documentation", "unclassified"]
EvidenceBasis = Literal[
    "documentation_only", "code", "code_and_documentation", "unknown"
]

CODE_DOC_TYPES = frozenset(
    {
        "python source",
        "typescript source",
        "javascript source",
        "rust source",
        "java source",
    }
)
DOCUMENTATION_DOC_TYPES = frozenset({"markdown_module", "markdown_section"})

CODE_SUFFIXES = frozenset(
    {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".java"}
)
DOCUMENTATION_SUFFIXES = frozenset({".md"})


def source_kind(doc_type: Optional[str], path: Optional[str] = None) -> SourceKind:
    """Kind of a cited file. An unrecognized doc type or suffix is
    `unclassified`, never code."""
    if doc_type:
        if doc_type in CODE_DOC_TYPES:
            return "code"
        if doc_type in DOCUMENTATION_DOC_TYPES:
            return "documentation"
        return "unclassified"
    name = (path or "").rsplit("/", 1)[-1]
    dot = name.rfind(".")
    suffix = name[dot:] if dot > 0 else ""
    if suffix in CODE_SUFFIXES:
        return "code"
    if suffix in DOCUMENTATION_SUFFIXES:
        return "documentation"
    return "unclassified"


def evidence_basis(kinds: Iterable[SourceKind]) -> EvidenceBasis:
    """What the evidence behind one statement consists of. Documentation mixed
    with an unclassified source is `unknown`: it cannot be called
    documentation only."""
    found = set(kinds)
    if "code" in found:
        return "code_and_documentation" if "documentation" in found else "code"
    if found == {"documentation"}:
        return "documentation_only"
    return "unknown"
