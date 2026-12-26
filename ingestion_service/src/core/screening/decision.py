"""#548 (spec 026): the decision for one file, from its bytes.

Fails closed (FR-006) and never carries a value (FR-010). The digest is of the
exact bytes that were screened (FR-020).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

from shared.source_kind import (
    CODE_SUFFIXES,
    is_configuration_path,
    is_secret_file_name,
)
from src.core.screening import context, rules

MAX_SCREENED_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True)
class Decision:
    outcome: Literal["passed", "withheld", "not_eligible"]
    reason: str | None = None
    rule: str | None = None
    digest: str | None = None


def screen_text(path: str, text: str) -> str | None:
    """Name of the rule that matched ``text`` as the file ``path``, or None."""
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    if suffix in CODE_SUFFIXES:
        return context.find_in_code(text, python=suffix == ".py")
    if is_configuration_path(path):
        return rules.find_credential(path, text)
    return context.find_in_prose(text)


def screen_document(text: str, filename: str = "") -> str | None:
    """The same for text extracted from an uploaded document: a file is judged
    by its name as it would be in a repository (FR-005)."""
    if filename and is_secret_file_name(filename):
        return "secret_file_name"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # An uploaded JSON or TOML file is stored whatever its name, so its
    # structure is read as a configuration file's would be.
    if filename.lower().endswith((".json", ".toml")):
        return rules.find_credential(filename, text) or context.find_in_prose(text)
    return screen_text(filename, text)


def decide(path: str, data: bytes, *, max_bytes: int = MAX_SCREENED_BYTES) -> Decision:
    if is_secret_file_name(path):
        return Decision("withheld", "secret_file_name")
    if len(data) > max_bytes:
        return Decision("withheld", "too_large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return Decision("not_eligible", "not_text")
    if "\x00" in text:
        return Decision("not_eligible", "not_text")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    try:
        rule = screen_text(path, text)
    except Exception:  # fail closed: unscreened text is never stored
        return Decision("withheld", "screening_failed")
    if rule:
        return Decision("withheld", "credential_detected", rule)
    return Decision("passed", digest=hashlib.sha256(data).hexdigest())
