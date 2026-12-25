# shared/source_kind.py
"""
Specs 024 (#430) and 025 (#547): whether a cited file is code, documentation
or configuration, and which file names are stored or never opened.

Deterministic and shared, so both services give the same answer for the same
file. The indexed doc type decides. The path suffix is used only when no doc
type is known, which is the case for investigation evidence; each extractor is
selected by suffix, so the two agree for repository files.

A kind says what was cited. It does not say that a statement is true.
"""

import re
from typing import Iterable, Literal, Optional

SourceKind = Literal["code", "documentation", "configuration", "unclassified"]
EvidenceBasis = Literal[
    "documentation_only",
    "configuration_only",
    "documentation_and_configuration",
    "code",
    "code_and_documentation",
    "code_and_configuration",
    "code_documentation_and_configuration",
    "unknown",
]
# Evidence with no code in it: never presented as confirmed in code.
BASES_WITHOUT_CODE = frozenset(
    {
        "documentation_only",
        "configuration_only",
        "documentation_and_configuration",
    }
)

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
CONFIGURATION_DOC_TYPE = "configuration"

CODE_SUFFIXES = frozenset(
    {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".java"}
)
DOCUMENTATION_SUFFIXES = frozenset({".md"})

# Spec 025 FR-001: the only non-code, non-Markdown files whose text is stored.
CONFIGURATION_NAMES = frozenset(
    {"pyproject.toml", "package.json", "Cargo.toml", "pom.xml"}
)
_REQUIREMENTS_RE = re.compile(r"requirements[^/]*\.txt")

# Spec 025 FR-010: files that are never opened.
_SECRET_SUFFIXES = (".env", ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
_SECRET_NAMES = frozenset({"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"})
_SECRET_WORDS = ("secret", "credential")
_SECRET_DIRECTORIES = frozenset({"secrets", "credentials"})


def _name_and_suffix(path: str) -> tuple[str, str]:
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return name, name[dot:] if dot > 0 else ""


def is_configuration_path(path: str) -> bool:
    name, suffix = _name_and_suffix(path)
    if suffix.lower() in CODE_SUFFIXES | DOCUMENTATION_SUFFIXES:
        return False
    # Case-insensitive (#559): `dockerfile` and `Dockerfile` are the same file
    # on most systems and in most repositories.
    lowered = name.lower()
    return (
        name in CONFIGURATION_NAMES
        or suffix.lower() in (".yml", ".yaml", ".dockerfile")
        or lowered == "dockerfile"
        or lowered.startswith("dockerfile.")
        or _REQUIREMENTS_RE.fullmatch(lowered) is not None
    )


def is_secret_file_name(path: str) -> bool:
    """Whether the name alone says the file holds secrets. Code and Markdown
    are not covered here: a `secrets.py` is usually code that handles secrets,
    and screening code is #548."""
    name, suffix = _name_and_suffix(path)
    name, suffix = name.lower(), suffix.lower()
    if name == ".env" or name.startswith(".env.") or name in _SECRET_NAMES:
        return True
    if name.endswith(_SECRET_SUFFIXES):
        return True
    if suffix in CODE_SUFFIXES | DOCUMENTATION_SUFFIXES:
        return False
    if suffix in (".yml", ".yaml") and _SECRET_DIRECTORIES.intersection(
        path.lower().split("/")[:-1]
    ):
        return True
    # A manifest keeps its name whatever its directory is called.
    return any(word in name for word in _SECRET_WORDS)


def source_kind(doc_type: Optional[str], path: Optional[str] = None) -> SourceKind:
    """Kind of a cited file. An unrecognized doc type or suffix is
    `unclassified`, never code."""
    if doc_type:
        if doc_type in CODE_DOC_TYPES:
            return "code"
        if doc_type in DOCUMENTATION_DOC_TYPES:
            return "documentation"
        if doc_type == CONFIGURATION_DOC_TYPE:
            return "configuration"
        return "unclassified"
    _, suffix = _name_and_suffix(path or "")
    if suffix in CODE_SUFFIXES:
        return "code"
    if suffix in DOCUMENTATION_SUFFIXES:
        return "documentation"
    if path and is_configuration_path(path):
        return "configuration"
    return "unclassified"


def evidence_basis(kinds: Iterable[SourceKind]) -> EvidenceBasis:
    """What the evidence behind one statement consists of. Without code, an
    unclassified source makes it `unknown`: nothing can be said about what the
    statement rests on."""
    found = set(kinds)
    documentation = "documentation" in found
    configuration = "configuration" in found
    if "code" in found:
        if documentation and configuration:
            return "code_documentation_and_configuration"
        if documentation:
            return "code_and_documentation"
        return "code_and_configuration" if configuration else "code"
    if found == {"documentation"}:
        return "documentation_only"
    if found == {"configuration"}:
        return "configuration_only"
    if found == {"documentation", "configuration"}:
        return "documentation_and_configuration"
    return "unknown"
