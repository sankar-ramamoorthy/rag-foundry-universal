# ingestion_service/src/core/codebase/repo_graph_builder.py
"""
RepoGraphBuilder (WP-L1: thin orchestration only — DOCS/audit/
03-Multi-Language-Graph-Plan.md §3 WP-L1). Walks the repo, runs each
file through the registered extractor for its suffix, and hands the
accumulated IR to GraphAssembler. Adding a new language extractor means
adding one registry entry and one extractor file — nothing here or in
GraphAssembler changes.
"""

from pathlib import Path
import hashlib
import logging
import os
from typing import Iterable
import re

from src.core.codebase.graph_assembler import GraphAssembler
from src.core.codebase.ir import ExtractionResult
from src.core.codebase.module_conventions import (
    CompositeModuleConvention,
    JavaModuleConvention,
    PythonModuleConvention,
    RustModuleConvention,
    TypeScriptModuleConvention,
)
from src.core.codebase.repo_graph import RepoGraph
from src.core.config import get_settings
from src.core.extractors.python_extractor import PythonASTExtractor
from src.core.extractors.markdown_extractor import MarkdownSectionExtractor
from src.core.extractors.treesitter.java import JavaExtractor
from src.core.extractors.treesitter.python import PythonTreeSitterExtractor
from src.core.extractors.treesitter.rust import RustExtractor
from src.core.extractors.treesitter.typescript import TypeScriptExtractor

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

# Registry pattern (WP-L1 acceptance criterion): a new language extractor
# is added here, by suffix — nothing else in this file or in
# GraphAssembler needs to change. (WP-L2: the one necessary exception is
# module-convention selection below, since TS/JS needs a different
# file-path -> module-name rule than Python's dotted-path convention.)
EXTRACTORS = {
    # WP-L5 (issue #134): `.py` dispatch is resolved dynamically by
    # _select_extractor via _PythonExtractorProxy below, not from this
    # dict — this entry's value is unused for dispatch and kept only so
    # `_walk_repo`'s `set(EXTRACTORS.keys())` suffix-support check still
    # includes ".py". See _PythonExtractorProxy for the rollback
    # mechanism (config.py's PYTHON_TREESITTER_ENABLED /
    # PYTHON_TREESITTER_AUTO_FALLBACK).
    ".py": PythonASTExtractor,
    ".md": MarkdownSectionExtractor,
    ".ts": TypeScriptExtractor,
    ".tsx": TypeScriptExtractor,
    ".js": TypeScriptExtractor,
    ".jsx": TypeScriptExtractor,
    ".mjs": TypeScriptExtractor,
    ".cjs": TypeScriptExtractor,
    ".rs": RustExtractor,
    ".java": JavaExtractor,
}

_STATIC_MODULE_CONVENTIONS = {
    ".py": PythonModuleConvention(),
    ".ts": TypeScriptModuleConvention(),
    ".tsx": TypeScriptModuleConvention(),
    ".js": TypeScriptModuleConvention(),
    ".jsx": TypeScriptModuleConvention(),
    ".mjs": TypeScriptModuleConvention(),
    ".cjs": TypeScriptModuleConvention(),
    # WP-L4: Java's package->directory convention is purely path-derivable
    # (like Python's), no repo-wide pre-scan needed — unlike Rust's
    # crate-aware convention below, this can live in the static dict.
    ".java": JavaModuleConvention(),
}

# WP-L2: per-suffix module-naming convention dispatch, so a repo mixing
# Python and TS/JS resolves each language's imports correctly in one
# ingestion run (DOCS/audit/03-Multi-Language-Graph-Plan.md §3 WP-L2).
# WP-L3: kept as a static module-level default for non-Rust suffixes;
# RepoGraphBuilder.build() rebuilds a fresh CompositeModuleConvention per
# build with a Rust convention informed by that specific repo's crate
# layout (see _discover_crate_roots) — unlike Python/TS, Rust's `use
# crate::…`/`use super::…` resolution needs repo-wide crate-boundary
# knowledge that no single file's path can supply on its own.
_MODULE_CONVENTIONS = CompositeModuleConvention({
    **_STATIC_MODULE_CONVENTIONS,
    ".rs": RustModuleConvention(),
})

# F-16: directories that never contain first-party code worth ingesting.
# Dot-directories (.git, .venv, .tox, …) are excluded by a separate rule.
DEFAULT_IGNORED_DIRS = {
    "node_modules",
    "venv",
    "build",
    "dist",
    "target",
    "vendor",
    "vendored",
    "__pycache__",
    "site-packages",
    "eggs",
}

# Issue #307: ``env`` is a common virtualenv name but also a legitimate
# package name (e.g. Hatch's ``src/hatch/cli/env/``), so it is pruned only
# when the directory actually looks like a virtualenv.
VIRTUALENV_CANDIDATE_DIRS = {"env"}


def _looks_like_virtualenv(path: Path) -> bool:
    if (path / "pyvenv.cfg").is_file() or (path / "bin" / "activate").is_file():
        return True
    if (path / "Scripts" / "activate").is_file():
        return True
    if (path / "Lib" / "site-packages").is_dir():
        return True
    lib = path / "lib"
    return lib.is_dir() and any(
        (child / "site-packages").is_dir() for child in lib.glob("python*")
    )


def is_ignored_dir(parent: str | os.PathLike, name: str) -> bool:
    """Single pruning predicate shared by every repository walk
    (graph build, crate discovery, structural inventory)."""
    if name.startswith(".") or name in DEFAULT_IGNORED_DIRS:
        return True
    return name in VIRTUALENV_CANDIDATE_DIRS and _looks_like_virtualenv(
        Path(parent) / name
    )


def is_link(parent: str | os.PathLike, name: str) -> bool:
    """#552: no repository walk reads through a symbolic link, which can point
    outside the checkout. Links inside the checkout are skipped too; their
    targets are ingested under their own paths. ``os.walk`` already does not
    descend into linked directories, so only file entries need this check."""
    return os.path.islink(os.path.join(parent, name))


# Issue #354: files that make a directory a Python project / test root, i.e.
# a directory whose own path is the import root its code runs under.
PYTHON_PROJECT_MARKERS = frozenset(
    {"pyproject.toml", "setup.py", "setup.cfg", "pytest.ini", "tox.ini"}
)

_CARGO_NAME_RE = re.compile(r'^\s*name\s*=\s*"([^"]+)"', re.MULTILINE)


class _PythonExtractorProxy:
    """WP-L5 rollback mechanism (DOCS/audit/03-Multi-Language-Graph-Plan.md
    WP-L5 section, issue #134): picks PythonTreeSitterExtractor vs. the
    legacy PythonASTExtractor per settings.PYTHON_TREESITTER_ENABLED, and
    -- when settings.PYTHON_TREESITTER_AUTO_FALLBACK is True (the default)
    -- catches any exception raised while parsing with the tree-sitter
    extractor and automatically retries the same source with
    PythonASTExtractor, logging a warning (a durable, searchable
    operational signal -- grep ingestion logs for
    "PYTHON_TREESITTER_AUTO_FALLBACK" to see how often this fires; a
    healthy rollout should show it firing rarely to never).

    IMPORTANT -- this only guards against catastrophic failures (parse
    exceptions). It does NOT guarantee the tree-sitter extractor's output
    is semantically correct: a buggy-but-non-raising extractor (e.g. one
    that silently misses a nested method) returns a valid ExtractionResult
    and this fallback never fires. Semantic equivalence is the A/B parity
    harness's job (tests/codebase/test_python_parity_harness.py), not this
    proxy's. Keep this class's responsibility limited to exactly two
    things -- selecting AST vs. tree-sitter, and this crash-only fallback
    -- do not grow it into a general extraction framework.

    A tree-sitter regression in production self-heals on the very next
    ingest run with NO code revert and NO manual flag flip; only
    disabling PYTHON_TREESITTER_AUTO_FALLBACK itself (e.g. to see raw
    failures during rollout) requires touching a flag. Mirrors
    ingest.py's Docling-to-PyMuPDF fallback shape exactly."""

    def __init__(self, relative_path: str):
        self.relative_path = relative_path
        self._settings = get_settings()

    def extract(self, source_code: str) -> ExtractionResult:
        if not self._settings.PYTHON_TREESITTER_ENABLED:
            return PythonASTExtractor(self.relative_path).extract(source_code)
        try:
            return PythonTreeSitterExtractor(self.relative_path).extract(source_code)
        except Exception as exc:
            if not self._settings.PYTHON_TREESITTER_AUTO_FALLBACK:
                raise
            logger.warning(
                "PYTHON_TREESITTER_AUTO_FALLBACK: tree-sitter extraction "
                "failed for %s (%s) -- falling back to PythonASTExtractor",
                self.relative_path, exc,
            )
            return PythonASTExtractor(self.relative_path).extract(source_code)


class RepoGraphBuilder:

    def __init__(
        self, repo_root: Path, ingestion_id: str, *,
        withheld: Iterable[str] = (),
    ):
        self.repo_root = repo_root
        self.ingestion_id = ingestion_id
        # #548: paths screening left out. Only the path is known here; it keeps
        # imports of those modules internal and project roots in place.
        self.withheld = frozenset(withheld)
        crate_roots = self._discover_crate_roots()
        python_roots = self._discover_python_project_roots()
        if crate_roots or python_roots:
            conventions = dict(_STATIC_MODULE_CONVENTIONS)
            # _STATIC_MODULE_CONVENTIONS has no ".rs" entry: always set it,
            # with the crate-less default when no Cargo.toml exists, exactly
            # as _MODULE_CONVENTIONS does.
            conventions[".rs"] = RustModuleConvention(crate_roots or None)
            if python_roots:
                conventions[".py"] = PythonModuleConvention(python_roots)
            module_convention = CompositeModuleConvention(conventions)
        else:
            module_convention = _MODULE_CONVENTIONS
        self.assembler = GraphAssembler(module_convention=module_convention)

    def _discover_python_project_roots(self) -> tuple[str, ...]:
        """Issue #354 (ADR-032 amendment 2026-11-12): repo-relative
        directories, excluding the repository root itself, that contain a
        Python project marker (PYTHON_PROJECT_MARKERS). Walked with the
        same ignore rules as ingestion, so ignored trees contribute none.
        The repository root is excluded because repo-root dotted names
        are already the primary module identity."""
        roots: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.repo_root):
            dirnames[:] = sorted(
                d for d in dirnames if not is_ignored_dir(dirpath, d)
            )
            markers = PYTHON_PROJECT_MARKERS.intersection(filenames)
            if all(is_link(dirpath, marker) for marker in markers):
                continue
            try:
                rel_dir = Path(dirpath).relative_to(self.repo_root).as_posix()
            except Exception:
                continue
            if rel_dir not in ("", "."):
                roots.append(rel_dir)
        for path in self.withheld:
            parent, _, name = path.rpartition("/")
            if parent and name in PYTHON_PROJECT_MARKERS and parent not in roots:
                roots.append(parent)
        return tuple(sorted(roots))

    def _discover_crate_roots(self) -> dict:
        """WP-L3: {crate_root_relative_dir: crate_name} for every
        Cargo.toml in the repo — multi-crate workspace support (plan
        doc's "treat each Cargo.toml dir as a namespace prefix"). Unlike
        Python/TS, Rust's `use crate::…`/`use super::…` resolution needs
        this repo-wide crate-boundary knowledge up front; a single file's
        own path can't supply it. Crate name is read from the manifest's
        `[package] name = "..."` line (best-effort regex, not a full TOML
        parse — v1 limitation, no `[workspace.package]` inheritance);
        falls back to the directory's own basename if absent/unparseable.
        Returns {} for repos with no Cargo.toml at all, in which case the
        static module-level _MODULE_CONVENTIONS default is used instead
        (RustModuleConvention() with no crate_roots falls back to an
        implicit single crate named "crate" — keeps Cargo.toml-less
        fixtures/repos working)."""
        crate_roots: dict[str, str] = {}
        for dirpath, dirnames, filenames in os.walk(self.repo_root):
            dirnames[:] = sorted(
                d for d in dirnames if not is_ignored_dir(dirpath, d)
            )
            if "Cargo.toml" not in filenames or is_link(dirpath, "Cargo.toml"):
                continue
            try:
                rel_dir = Path(dirpath).relative_to(self.repo_root).as_posix()
            except Exception:
                continue
            rel_dir = "" if rel_dir == "." else rel_dir
            crate_name = Path(dirpath).name or "crate"
            try:
                text = (Path(dirpath) / "Cargo.toml").read_text(encoding="utf-8")
                match = _CARGO_NAME_RE.search(text)
                if match:
                    crate_name = match.group(1)
            except Exception:
                pass
            crate_roots[rel_dir] = crate_name
        for path in sorted(self.withheld):
            parent, _, name = path.rpartition("/")
            if name == "Cargo.toml":  # its own name is unread: the directory's
                crate_roots[parent] = Path(parent).name or "crate"
        return crate_roots

    def build(self) -> RepoGraph:
        extracted_files: list[tuple[str, ExtractionResult]] = []
        # Issue #196 (R3/T022): SHA-256 of each file's raw bytes, keyed by
        # relative_path -- the incremental reuse gate's content fingerprint.
        # Hash and text come from one read (#548, FR-020): the hash is of the
        # on-disk bytes, and `source` is those bytes with the same universal-
        # newline translation Path.read_text applies.
        content_hashes: dict[str, str] = {}

        for file_path in self._walk_repo():
            try:
                relative_path = file_path.relative_to(self.repo_root).as_posix()
            except Exception:
                continue

            extractor = self._select_extractor(file_path)
            if extractor is None:
                continue

            try:
                raw_bytes = file_path.read_bytes()
                source = (
                    raw_bytes.decode("utf-8")
                    .replace("\r\n", "\n")
                    .replace("\r", "\n")
                )
                result = extractor.extract(source)
            except Exception:
                continue

            content_hashes[relative_path] = hashlib.sha256(raw_bytes).hexdigest()
            extracted_files.append((relative_path, result))

        graph = self.assembler.assemble(
            self.repo_root, self.ingestion_id, extracted_files,
            withheld_paths=sorted(
                p for p in self.withheld if Path(p).suffix in EXTRACTORS
            ),
        )
        # File-level nodes have canonical_id == relative_path (no #symbol
        # suffix, ADR-031); not every file necessarily produces one (e.g. an
        # extractor that emits no MODULE-kind entity), so a missing entry is
        # skipped rather than treated as an error.
        for relative_path, content_hash in content_hashes.items():
            entity = graph.get_entity(relative_path)
            if entity is not None:
                entity["content_hash"] = content_hash
        return graph

    # -----------------------------
    # Helpers
    # -----------------------------

    def _walk_repo(self):
        supported = set(EXTRACTORS.keys())
        for dirpath, dirnames, filenames in os.walk(self.repo_root):
            # Prune ignored directories in place so os.walk never descends
            # into them; sorted for deterministic traversal order (ADR-030).
            dirnames[:] = sorted(
                d for d in dirnames if not is_ignored_dir(dirpath, d)
            )
            for filename in sorted(filenames):
                if filename.startswith(".") or is_link(dirpath, filename):
                    continue
                path = Path(dirpath) / filename
                if path.suffix not in supported:
                    continue
                yield path

    def _select_extractor(self, file_path: Path):
        rel = file_path.relative_to(self.repo_root).as_posix()
        if file_path.suffix == ".py":
            return _PythonExtractorProxy(relative_path=rel)
        extractor_cls = EXTRACTORS.get(file_path.suffix)
        if extractor_cls is None:
            return None
        return extractor_cls(relative_path=rel)
