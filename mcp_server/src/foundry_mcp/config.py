"""The operator's approval record (spec 027 FR-016, data-model ApprovalRecord).

The record is a JSON file the operator owns, outside the repository. Its path comes
from an environment variable or a command-line argument and has no default. Errors
name the field that is wrong, never its value: the origin is operator-private.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

APPROVAL_ENV = "FOUNDRY_MCP_APPROVAL"

_REQUIRED = (
    "alias",
    "repo_id",
    "generation_id",
    "disclosure_destination",
    "approved_at",
    "foundry_origin",
)


class ConfigError(Exception):
    """The approval record is missing, unreadable or incomplete."""


def canonical_uuid(value: object) -> str | None:
    """Canonical lowercase hyphenated form, or None if it is not a UUID."""
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


@dataclass(frozen=True)
class ApprovalRecord:
    alias: str
    repo_id: str
    generation_id: str
    commit_sha: str | None
    disclosure_destination: str
    approved_at: str
    foundry_origin: str
    # Spec 028 FR-080. Names, paths and relationships of a repository are
    # disclosure of their own; the three structural tools refuse unless the
    # operator recorded this approval. A record without the field keeps working
    # for the five original tools.
    structural_metadata_approved: bool = False


def parse_origin(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("foundry_origin must be a non-empty string")
    parts = urlsplit(value.strip())
    ok = (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.path in ("", "/")
        and not parts.query
        and not parts.fragment
        and parts.username is None
        and parts.password is None
    )
    if not ok:
        raise ConfigError(
            "foundry_origin must be a scheme, host and optional port only "
            "(no path, query, credentials or fragment)"
        )
    return f"{parts.scheme}://{parts.netloc}"


def parse_approval(data: object) -> ApprovalRecord:
    if not isinstance(data, dict):
        raise ConfigError("the approval record must be a JSON object")
    missing = [k for k in _REQUIRED if data.get(k) in (None, "")]
    if missing:
        raise ConfigError("missing required field(s): " + ", ".join(missing))
    for key in ("alias", "disclosure_destination", "approved_at"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ConfigError(f"{key} must be a non-empty string")
    repo_id = canonical_uuid(data["repo_id"])
    if repo_id is None:
        raise ConfigError("repo_id must be a UUID")
    generation_id = canonical_uuid(data["generation_id"])
    if generation_id is None:
        raise ConfigError("generation_id must be a UUID")
    try:
        datetime.fromisoformat(data["approved_at"].replace("Z", "+00:00"))
    except ValueError:
        raise ConfigError("approved_at must be an ISO 8601 timestamp") from None
    commit = data.get("commit_sha")
    if commit is not None and not (isinstance(commit, str) and commit.strip()):
        raise ConfigError("commit_sha, when present, must be a non-empty string")
    structural = data.get("structural_metadata_approved", False)
    if not isinstance(structural, bool):
        raise ConfigError("structural_metadata_approved must be true or false")
    return ApprovalRecord(
        alias=data["alias"].strip(),
        repo_id=repo_id,
        generation_id=generation_id,
        commit_sha=commit.strip() if commit else None,
        disclosure_destination=data["disclosure_destination"].strip(),
        approved_at=data["approved_at"].strip(),
        foundry_origin=parse_origin(data["foundry_origin"]),
        structural_metadata_approved=structural,
    )


def load_approval(path: str | Path | None) -> ApprovalRecord:
    if not path:
        raise ConfigError(
            f"no approval record: pass --approval PATH or set {APPROVAL_ENV}"
        )
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError:
        raise ConfigError("the approval record could not be read") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise ConfigError("the approval record is not valid JSON") from None
    return parse_approval(data)
