"""Spec 025 (#547): which configuration files are stored, and credential
screening before any of their text is stored.

The rules live in ``screening/rules.py``. A file with a match is withheld whole
(FR-009), and nothing here logs file content.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from shared.source_kind import is_configuration_path, is_secret_file_name
from src.core.screening.rules import find_credential

__all__ = ["Unstored", "collect_configuration", "find_credential"]


@dataclass(frozen=True)
class Unstored:
    path: str
    reason: str


def _read(path: str, file_path: Path, max_bytes: int) -> tuple[str | None, str]:
    """(text, "") when it may be stored, otherwise (None, reason)."""
    try:
        if file_path.stat().st_size > max_bytes:
            return None, "too_large"
        data = file_path.read_bytes()
    except OSError:
        return None, "unreadable"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, "not_text"
    if "\x00" in text:
        return None, "not_text"
    # The same newline translation code files get from Path.read_text.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    try:
        if find_credential(path, text):
            return None, "credential_detected"
    except Exception:  # fail closed: unscreened text is never stored
        return None, "screening_failed"
    return text, ""


def collect_configuration(
    files: Iterable[Path], repo_root: Path, *, max_bytes: int
) -> tuple[dict[str, str], list[Unstored]]:
    """Text to store by relative path, and the files refused with a reason."""
    texts: dict[str, str] = {}
    unstored: list[Unstored] = []
    for file_path in files:
        path = file_path.relative_to(repo_root).as_posix()
        if is_secret_file_name(path):
            unstored.append(Unstored(path, "secret_file_name"))
            continue
        if not is_configuration_path(path):
            continue
        text, reason = _read(path, file_path, max_bytes)
        if text is None:
            unstored.append(Unstored(path, reason))
        else:
            texts[path] = text
    return texts, sorted(unstored, key=lambda item: item.path)
