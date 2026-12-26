"""#548 (spec 026 FR-001, FR-007, FR-018, FR-020): the screened copy.

Every file is read once and decided on. Only bytes that passed are written,
unchanged, and every later stage reads this copy, so a withheld file cannot
reach a parser, the graph or an embedding, including through a reader added
later. The source is only read.

A file whose type is never stored appears as an empty placeholder. A withheld
file, or one of a stored type that is not text, is absent; its path is listed
so that path-only facts can still be recorded.
"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from shared.source_kind import is_configuration_path, is_secret_file_name
from src.core.codebase.repo_graph_builder import EXTRACTORS, is_ignored_dir, is_link
from src.core.screening.decision import MAX_SCREENED_BYTES, decide


@dataclass(frozen=True)
class Withheld:
    path: str
    reason: str


@dataclass
class ScreenedTree:
    root: Path
    withheld: list[Withheld] = field(default_factory=list)
    eligible: int = 0
    screened: int = 0
    not_eligible: Counter = field(default_factory=Counter)

    def withheld_counts(self) -> dict[str, int]:
        """Credential and screening refusals by reason."""
        counted = Counter(
            w.reason for w in self.withheld if w.reason not in _NOT_ELIGIBLE
        )
        return dict(sorted(counted.items()))


_NOT_ELIGIBLE = frozenset({"not_text", "unreadable"})


def _is_stored_type(path: str) -> bool:
    return Path(path).suffix in EXTRACTORS or is_configuration_path(path)


def _take(source: Path, path: str, tree: ScreenedTree, max_bytes: int) -> None:
    target = tree.root / path
    if is_secret_file_name(path):  # never opened (spec 025 FR-010)
        tree.withheld.append(Withheld(path, "secret_file_name"))
        tree.eligible += 1
        tree.screened += 1
        return
    if not _is_stored_type(path):
        tree.not_eligible["type_not_stored"] += 1
        target.touch()
        return
    try:
        with open(source / path, "rb") as handle:
            data = handle.read(max_bytes + 1)
    except OSError:
        tree.not_eligible["unreadable"] += 1
        tree.withheld.append(Withheld(path, "unreadable"))
        return
    decision = decide(path, data, max_bytes=max_bytes)
    if decision.outcome == "not_eligible":
        tree.not_eligible[decision.reason] += 1
        tree.withheld.append(Withheld(path, decision.reason or "not_text"))
        return
    tree.eligible += 1
    tree.screened += 1
    if decision.outcome == "withheld":
        tree.withheld.append(Withheld(path, decision.reason or "screening_failed"))
    else:
        target.write_bytes(data)


def build_screened_tree(
    source: Path, destination: Path, *, max_bytes: int = MAX_SCREENED_BYTES
) -> ScreenedTree:
    """Walks as every consumer does: ignored and dot entries are skipped, and
    no symbolic link is read."""
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    tree = ScreenedTree(destination)
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames[:] = sorted(d for d in dirnames if not is_ignored_dir(dirpath, d))
        relative = Path(dirpath).relative_to(source)
        (destination / relative).mkdir(mode=0o700, parents=True, exist_ok=True)
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            path = (relative / filename).as_posix()
            if is_link(dirpath, filename):
                # Keeps the name listed; it points nowhere and nothing follows it.
                os.symlink("not-followed", destination / path)
                continue
            _take(source, path, tree, max_bytes)
    tree.withheld.sort(key=lambda w: w.path)
    return tree
