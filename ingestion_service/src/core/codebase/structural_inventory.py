# ingestion_service/src/core/codebase/structural_inventory.py
"""
Deterministic, ingestion-time repository structural inventory (issue #197,
ORIENT). Pure functions only -- no DB/session/HTTP -- so the entire walk/
classify/find pipeline is independently testable and independently auditable
for determinism (same bytes on disk -> same output, always).

This module answers "what does this repository actually contain" (languages,
manifests, Compose services, heuristic test/docs locations) mechanically, not
by inference -- see DOCS/audit/2026-09-07-repository-intelligence-
architecture-audit.md for why this must not become an LLM-authored summary.

Deliberately NOT attempted here (out of scope for #197, see issue text and
the audit's own judgment table): dependency parsing inside manifests,
package/service *ownership* inference, CALLS_SERVICE/DEPENDS_ON architecture
edges, "most important file" or "where to start reading" heuristics.
"""

from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Sequence
import hashlib
import json
import os
from urllib.parse import urlparse

import yaml

from shared.source_kind import (
    CONFIGURATION_DOC_TYPE,
    is_configuration_path,
    is_secret_file_name,
)
from src.core.codebase.configuration_files import (
    collect_configuration,
    find_credential,
)
from src.core.codebase.repo_graph_builder import (
    EXTRACTORS,
    is_ignored_dir,
    is_link,
)

# Exact-basename match only -- no dependency parsing, presence + path only
# (MVP scope, #197 acceptance criteria).
MANIFEST_BASENAMES = {
    "pyproject.toml": "pyproject.toml",
    "package.json": "package.json",
    "Cargo.toml": "Cargo.toml",
    "pom.xml": "pom.xml",
    "requirements.txt": "requirements.txt",
}

# Suffix -> friendly language name. Deliberately reuses EXTRACTORS' suffix
# set as the "indexed" vocabulary, plus a few common non-indexed suffixes
# worth naming rather than lumping into "other".
_LANGUAGE_NAMES = {
    ".py": "python",
    ".md": "markdown",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".rs": "rust",
    ".java": "java",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".txt": "text",
}

_TEST_DIR_NAMES = {"tests", "test", "__tests__", "spec"}
_DOCS_DIR_NAMES = {"docs", "doc", "documentation"}

_COMPOSE_BASENAME_PREFIXES = ("docker-compose", "compose")
_COMPOSE_SUFFIXES = {".yml", ".yaml"}


@dataclass(frozen=True)
class ManifestFact:
    kind: str
    path: str  # relative, POSIX-separated


@dataclass(frozen=True)
class ServiceFact:
    name: str
    compose_file: str  # relative, POSIX-separated
    dockerfile: str | None
    container_name: str | None
    entry_point: str | None
    entry_point_source: str | None  # "compose.command" | None


@dataclass(frozen=True)
class GapNote:
    category: str  # "entry_point" | "manifest_parse" | "compose_parse" | "other"
    path: str | None
    reason: str


@dataclass(frozen=True)
class StructuralInventory:
    languages: dict[str, int]
    indexed_file_count: int
    non_indexed_file_count: int
    manifests: list[ManifestFact]
    services: list[ServiceFact]
    test_dirs: list[str]
    docs_dirs: list[str]
    gaps: list[GapNote]
    # Parsed from the same checkout as ORIENT and committed atomically with its
    # generation. Older summaries simply lack this optional field.
    compose_documents: dict[str, dict] = field(default_factory=dict)
    # Spec 025 (#547): screened text to persist on the file's node. Never part
    # of the summary.
    configuration_texts: dict[str, str] = field(default_factory=dict)
    # #548: paths screening left out. They are listed by path only.
    withheld_paths: tuple[str, ...] = ()

    def summary_dict(self) -> dict:
        """The JSON blob persisted onto IngestionRequest.structural_summary
        and read directly (no recomputation, no joins) by
        GET /v1/repos/{repo_id}/orient.

        Manifests and services are included here WITH their full detail,
        not just as aggregate counts -- DocumentNode has no generic
        per-node metadata column, so a SERVICE node's container_name/
        entry_point can't be reconstructed later from the graph alone
        without a fragile node/relationship reverse-join. This blob is the
        single read path for all of ORIENT's display detail; the
        FILE/MANIFEST/SERVICE nodes persisted separately by
        inventory_to_graph_dicts exist for graph traversal (future TRACE/
        IMPACT work), not as this endpoint's data source -- both are
        derived once from the same walk, not two competing authorities.
        """
        return {
            "languages": dict(sorted(self.languages.items())),
            "file_counts": {
                "indexed": self.indexed_file_count,
                "non_indexed": self.non_indexed_file_count,
                "total": self.indexed_file_count + self.non_indexed_file_count,
            },
            "manifests": [asdict(m) for m in self.manifests],
            "services": [asdict(s) for s in self.services],
            "test_dirs": sorted(self.test_dirs),
            "docs_dirs": sorted(self.docs_dirs),
            "heuristic_fields": ["test_dirs", "docs_dirs"],
            "gaps": [asdict(g) for g in self.gaps],
            "compose_documents": self.compose_documents,
        }


def _walk(repo_root: Path, *, links: bool) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(
            d for d in dirnames if not is_ignored_dir(dirpath, d)
        )
        for filename in sorted(filenames):
            if filename.startswith(".") or is_link(dirpath, filename) != links:
                continue
            files.append(Path(dirpath) / filename)
    return files


def walk_linked_files(repo_root: Path) -> list[Path]:
    """The linked files the walks skip, by name only: nothing reads them."""
    return _walk(repo_root, links=True)


def walk_all_files(repo_root: Path) -> list[Path]:
    """Unfiltered walk over every first-party file in the checkout --
    mirrors RepoGraphBuilder._discover_crate_roots's/`_walk_repo`'s own
    ignore-dir (is_ignored_dir), dot-dir/dotfile and symbolic-link
    (is_link) pruning convention exactly, but without EXTRACTORS' suffix
    filter, so it also sees Dockerfiles, Compose YAML, and manifest files that
    the symbol-extraction walk never visits. Deterministic sorted order."""
    return _walk(repo_root, links=False)


def _relative(path: Path, repo_root: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def classify_languages(files: list[Path], repo_root: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in files:
        name = _LANGUAGE_NAMES.get(path.suffix, "other")
        counts[name] = counts.get(name, 0) + 1
    return counts


def find_manifests(files: list[Path], repo_root: Path) -> list[ManifestFact]:
    manifests = [
        ManifestFact(
            kind=MANIFEST_BASENAMES[path.name], path=_relative(path, repo_root)
        )
        for path in files
        if path.name in MANIFEST_BASENAMES
    ]
    return sorted(manifests, key=lambda m: m.path)


def _is_compose_file(path: Path) -> bool:
    if path.suffix not in _COMPOSE_SUFFIXES:
        return False
    stem = path.name[: -len(path.suffix)].lower()
    return stem.startswith(_COMPOSE_BASENAME_PREFIXES)


def _resolve_entry_point(service_def: dict) -> tuple[str | None, str | None]:
    command = service_def.get("command")
    if isinstance(command, str) and command.strip():
        return command.strip(), "compose.command"
    if isinstance(command, list) and command:
        joined = " ".join(str(part) for part in command)
        if joined.strip():
            return joined.strip(), "compose.command"
    return None, None


def _load_compose_doc(
    path: Path, relative_path: str, compose_documents: dict[str, dict] | None
) -> object:
    if compose_documents is not None and relative_path in compose_documents:
        return compose_documents[relative_path]["content"]
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _safe_entry_point(
    service_def: dict, relative_path: str
) -> tuple[str | None, str | None]:
    """Spec 025 FR-011: a command can carry a password, and the entry point is
    stored in the repository summary."""
    entry_point, source = _resolve_entry_point(service_def)
    if entry_point and find_credential(relative_path, entry_point):
        return None, None
    return entry_point, source


def _error_position(exc: Exception) -> str:
    mark = getattr(exc, "problem_mark", None)
    return f" at line {mark.line + 1}" if mark else ""


def find_compose_services(
    files: list[Path],
    repo_root: Path,
    compose_documents: dict[str, dict] | None = None,
) -> tuple[list[ServiceFact], list[GapNote]]:
    services: list[ServiceFact] = []
    gaps: list[GapNote] = []

    for path in files:
        if not _is_compose_file(path):
            continue
        relative_path = _relative(path, repo_root)
        try:
            doc = _load_compose_doc(path, relative_path, compose_documents)
        except Exception as exc:
            gaps.append(
                GapNote(
                    category="compose_parse",
                    path=relative_path,
                    # Spec 025 FR-011: the parser's message quotes the file.
                    reason=f"could not parse Compose YAML{_error_position(exc)}",
                )
            )
            continue

        if not isinstance(doc, dict):
            gaps.append(
                GapNote(
                    category="compose_parse",
                    path=relative_path,
                    reason="Compose file did not parse to a mapping",
                )
            )
            continue

        service_map = doc.get("services")
        if not isinstance(service_map, dict):
            gaps.append(
                GapNote(
                    category="compose_parse",
                    path=relative_path,
                    reason="no top-level 'services:' mapping found",
                )
            )
            continue

        for service_name, service_def in sorted(service_map.items()):
            if not isinstance(service_def, dict):
                gaps.append(
                    GapNote(
                        category="compose_parse",
                        path=relative_path,
                        reason=f"service '{service_name}' definition was not a mapping",
                    )
                )
                continue

            build = service_def.get("build")
            dockerfile = None
            if isinstance(build, dict):
                dockerfile = build.get("dockerfile")
            container_name = service_def.get("container_name")
            entry_point, entry_point_source = _safe_entry_point(
                service_def, relative_path
            )
            if entry_point is None:
                gaps.append(
                    GapNote(
                        category="entry_point",
                        path=f"{relative_path}#{service_name}",
                        reason="no explicit compose 'command:' -- entry point "
                        "not trivially resolvable without inspecting the "
                        "image/Dockerfile CMD (out of MVP scope)",
                    )
                )

            services.append(
                ServiceFact(
                    name=service_name,
                    compose_file=relative_path,
                    dockerfile=dockerfile,
                    container_name=container_name,
                    entry_point=entry_point,
                    entry_point_source=entry_point_source,
                )
            )

    return sorted(services, key=lambda s: (s.compose_file, s.name)), gaps


def snapshot_compose_documents(
    files: list[Path], repo_root: Path
) -> dict[str, dict]:
    """Store bounded Compose source snapshots with a digest of exact bytes."""
    result: dict[str, dict] = {}
    total_bytes = 0
    for path in sorted(files):
        if not _is_compose_file(path):
            continue
        if len(result) >= 32 or total_bytes >= 4 * 1024 * 1024:
            break
        try:
            content = path.read_bytes()
        except OSError:
            continue
        if len(content) > 1024 * 1024 or total_bytes + len(content) > 4 * 1024 * 1024:
            continue
        try:
            document = yaml.safe_load(content)
        except yaml.YAMLError:
            continue
        if not isinstance(document, dict) or not isinstance(
            document.get("services"), dict
        ):
            continue
        try:
            serializable = json.loads(json.dumps(document, default=str))
        except (TypeError, ValueError):
            continue
        result[_relative(path, repo_root)] = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "content": serializable,
        }
        total_bytes += len(content)
    return dict(sorted(result.items()))


def architecture_compose_content(document: dict) -> dict:
    """Keep only relationship fields; remove credentials and unrelated YAML."""
    services = {}
    for name, spec in document.get("services", {}).items():
        if not isinstance(spec, dict):
            continue
        environment = spec.get("environment") or {}
        if isinstance(environment, list):
            environment = dict(
                item.split("=", 1)
                for item in environment
                if isinstance(item, str) and "=" in item
            )
        if not isinstance(environment, dict):
            environment = {}
        safe_environment = {}
        for key, value in environment.items():
            try:
                parsed = urlparse(str(value))
                hostname = parsed.hostname
            except ValueError:
                continue
            if hostname and parsed.scheme in {
                "http", "https", "postgres", "postgresql"
            }:
                safe_environment[str(key)] = f"{parsed.scheme}://{hostname}"
        dependencies = spec.get("depends_on") or []
        if isinstance(dependencies, dict):
            dependencies = list(dependencies)
        ports = spec.get("ports") or []
        services[str(name)] = {
            "image": str(spec.get("image") or ""),
            "environment": safe_environment,
            "depends_on": dependencies if isinstance(dependencies, list) else [],
            "ports": [item for item in ports if isinstance(item, str)]
            if isinstance(ports, list) else [],
        }
    return {"services": services}


def find_heuristic_dirs(files: list[Path], repo_root: Path) -> dict[str, list[str]]:
    test_dirs: set[str] = set()
    docs_dirs: set[str] = set()
    for path in files:
        rel = _relative(path, repo_root)
        parent_parts = Path(rel).parts[:-1]
        for i, part in enumerate(parent_parts):
            if part.lower() in _TEST_DIR_NAMES:
                test_dirs.add("/".join(parent_parts[: i + 1]))
            if part.lower() in _DOCS_DIR_NAMES:
                docs_dirs.add("/".join(parent_parts[: i + 1]))
    return {
        "test_dirs": sorted(test_dirs),
        "docs_dirs": sorted(docs_dirs),
    }


def build_structural_inventory(
    repo_root: Path,
    indexed_paths: set[str] | None = None,
    max_configuration_bytes: int = 1048576,
    withheld: Sequence = (),
) -> StructuralInventory:
    """Orchestrates the pure walk/classify/find steps into one deterministic
    snapshot. No LLM call, no network I/O, no wall-clock dependency.

    `indexed_paths`, when supplied (the real ingestion flow passes
    `graph.files.keys()`), gives exact indexed/non-indexed counts by asking
    "did the symbol graph actually produce a node for this file" rather than
    the suffix-only approximation used when this is called standalone (e.g.
    from a unit test with no RepoGraph available) -- a file with an
    EXTRACTORS-supported suffix that nonetheless failed to parse would be
    mis-counted as indexed by the suffix heuristic alone.
    """
    present = walk_all_files(repo_root)
    # #548: a withheld file keeps its path facts (language, manifest, test and
    # docs directories, counts). Only present files are ever read.
    withheld_paths = tuple(
        item.path
        for item in withheld
        if not item.path.rsplit("/", 1)[-1].startswith(".")
    )
    files = sorted([*present, *(repo_root / path for path in withheld_paths)])
    if indexed_paths is not None:
        indexed_count = sum(
            1 for f in files if _relative(f, repo_root) in indexed_paths
        )
    else:
        indexed_suffixes = set(EXTRACTORS.keys())
        indexed_count = sum(1 for f in files if f.suffix in indexed_suffixes)
    non_indexed_count = len(files) - indexed_count

    languages = classify_languages(files, repo_root)
    manifests = find_manifests(files, repo_root)
    # Spec 025 FR-010: nothing opens a file whose name says it holds secrets.
    openable = [
        f for f in present if not is_secret_file_name(_relative(f, repo_root))
    ]
    raw_compose_documents = snapshot_compose_documents(openable, repo_root)
    services, compose_gaps = find_compose_services(
        openable, repo_root, raw_compose_documents
    )
    configuration_texts, unstored = collect_configuration(
        present, repo_root, max_bytes=max_configuration_bytes
    )
    not_stored = [(item.path, item.reason) for item in unstored]
    not_stored.extend((item.path, item.reason) for item in withheld)
    for link in walk_linked_files(repo_root):
        path = _relative(link, repo_root)
        if is_configuration_path(path) or is_secret_file_name(path):
            not_stored.append((path, "symbolic_link"))
    compose_documents = {
        path: {
            "sha256": entry["sha256"],
            "content": architecture_compose_content(entry["content"]),
        }
        for path, entry in raw_compose_documents.items()
    }
    heuristic_dirs = find_heuristic_dirs(files, repo_root)

    return StructuralInventory(
        languages=languages,
        indexed_file_count=indexed_count,
        non_indexed_file_count=non_indexed_count,
        manifests=manifests,
        services=services,
        test_dirs=heuristic_dirs["test_dirs"],
        docs_dirs=heuristic_dirs["docs_dirs"],
        gaps=[
            *compose_gaps,
            *(
                GapNote(category="file_not_stored", path=path, reason=reason)
                for path, reason in sorted(not_stored)
            ),
        ],
        compose_documents=compose_documents,
        configuration_texts=configuration_texts,
        withheld_paths=withheld_paths,
    )


def inventory_to_graph_dicts(
    ingestion_id: str,
    inventory: StructuralInventory,
    indexed_paths: set,
    repo_root: Path,
) -> tuple[list[dict], list[dict]]:
    """Convert deterministic inventory facts into the node/relationship dict
    shape CodebaseGraphPersistence.persist_graph already expects.

    Canonical-ID collision rule (hard constraint -- see #197 plan's design-
    decision section): a FILE/MANIFEST node is only emitted for a walked
    relative_path that is NOT already a key in `indexed_paths` (i.e. not
    already represented by a MODULE/MARKDOWN_MODULE node from the symbol
    graph). This guarantees no duplicate (repo_id, canonical_id) identity --
    an indexed .py/.md/.ts file simply gets no second node; its existing
    symbol-graph node already *is* its file identity. SERVICE nodes use a
    synthetic, explicitly namespaced canonical_id
    ("compose:<path>#<service>") that can never collide with a bare
    relative-path identity.
    """
    nodes: list[dict] = []
    relationships: list[dict] = []

    all_files = [
        *walk_all_files(repo_root),
        *(repo_root / path for path in inventory.withheld_paths),
    ]
    all_relative_paths = {_relative(p, repo_root) for p in all_files}
    manifest_paths = {m.path for m in inventory.manifests}
    manifest_kind_by_path = {m.path: m.kind for m in inventory.manifests}

    for path in sorted(all_files, key=lambda p: _relative(p, repo_root)):
        relative_path = _relative(path, repo_root)
        if relative_path in indexed_paths:
            continue
        doc_type = "manifest" if relative_path in manifest_paths else "file"
        title = (
            manifest_kind_by_path[relative_path]
            if relative_path in manifest_paths
            else Path(relative_path).name
        )
        text = inventory.configuration_texts.get(relative_path)
        node = {
            "relative_path": relative_path,
            "canonical_id": relative_path,
            "doc_type": doc_type,
            "title": title,
            "summary": "",
            "source": relative_path,
            "text": "",
            "ingestion_id": ingestion_id,
        }
        if text is not None:
            lines = text.count("\n") + (not text.endswith("\n")) if text else 0
            node.update(
                doc_type=CONFIGURATION_DOC_TYPE,
                text=text,
                start_line=1 if lines else None,
                end_line=lines or None,
            )
        nodes.append(node)

    for service in inventory.services:
        service_canonical_id = f"compose:{service.compose_file}#{service.name}"
        nodes.append(
            {
                "relative_path": service.compose_file,
                "canonical_id": service_canonical_id,
                "doc_type": "service",
                "title": service.name,
                "summary": "",
                "source": service.compose_file,
                "text": "",
                "ingestion_id": ingestion_id,
            }
        )
        if service.dockerfile and (
            service.dockerfile in indexed_paths
            or service.dockerfile in all_relative_paths
        ):
            # Best-effort only: build.dockerfile is conventionally relative
            # to the repo root when build.context is "." (this repo's own
            # convention); a compose file using a non-root context would
            # simply fail this membership check and the edge is skipped,
            # not treated as an error -- DECLARES is a bonus link, not a
            # required fact.
            relationships.append(
                {
                    "from_canonical_id": service_canonical_id,
                    "to_canonical_id": service.dockerfile,
                    "relation_type": "DECLARES",
                    "relationship_metadata": {},
                }
            )

    return nodes, relationships
