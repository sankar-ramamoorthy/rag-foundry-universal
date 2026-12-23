"""Input validation, continuations and upstream checks (spec 027 FR-015, 022, 023)."""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from .config import canonical_uuid
from .errors import ToolFailure, build_failure

MAX_PATH_CHARS = 1024
MAX_GLOB_CHARS = 512
MAX_CURSOR_CHARS = 4096

FIND_FILES_DEFAULT, FIND_FILES_MAX = 20, 50
DECLARATIONS_DEFAULT, DECLARATIONS_MAX = 20, 64
READ_DEFAULT_LINES, READ_MAX_LINES = 80, 200


def invalid_request(message: str) -> ToolFailure:
    return ToolFailure(build_failure("invalid_request", message=message))


def invalid_upstream() -> ToolFailure:
    return ToolFailure(build_failure("invalid_upstream"))


def require_uuid(value: object, name: str) -> str:
    canonical = canonical_uuid(value)
    if canonical is None:
        raise invalid_request(f"{name} must be a UUID.")
    return canonical


def _relative_text(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value:
        raise invalid_request(f"{name} must be a non-empty string.")
    if len(value) > limit:
        raise invalid_request(f"{name} is longer than {limit} characters.")
    if "\x00" in value or "\\" in value:
        raise invalid_request(f"{name} must not contain NUL or backslash.")
    if value.startswith("/") or (len(value) > 1 and value[1] == ":"):
        raise invalid_request(f"{name} must be relative to the repository root.")
    if any(seg in ("..", ".") for seg in value.split("/")):
        raise invalid_request(f"{name} must not contain dot segments.")
    return value


def require_path(value: object) -> str:
    path = _relative_text(value, "path", MAX_PATH_CHARS)
    if "" in path.split("/") or path.endswith("/"):
        raise invalid_request("path must name a file, with no empty segments.")
    return path


def require_glob(value: object) -> str:
    return _relative_text(value, "glob", MAX_GLOB_CHARS)


def require_limit(value: object, default: int, maximum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid_request("limit must be an integer.")
    if value < 1 or value > maximum:
        raise invalid_request(f"limit must be between 1 and {maximum}.")
    return value


def require_lines(start: object, end: object) -> tuple[int, int]:
    """One-based start (default 1), inclusive end (default start+79), <=200 lines."""
    if start is None:
        start = 1
    if isinstance(start, bool) or not isinstance(start, int) or start < 1:
        raise invalid_request("start_line must be an integer of 1 or more.")
    if end is None:
        end = start + READ_DEFAULT_LINES - 1
    if isinstance(end, bool) or not isinstance(end, int):
        raise invalid_request("end_line must be an integer.")
    if end < start:
        raise invalid_request("end_line must not be before start_line.")
    if end - start + 1 > READ_MAX_LINES:
        raise invalid_request(f"A read is at most {READ_MAX_LINES} lines.")
    return start, end


# --- continuations -------------------------------------------------------------


def wrap_cursor(
    tool: str,
    repo_id: str,
    generation_id: str,
    filters: dict[str, Any],
    upstream: str | None,
) -> str | None:
    """An opaque marker bound to the tool, pin and filters it was issued for."""
    if upstream is None:
        return None
    blob = {
        "v": 1,
        "t": tool,
        "r": repo_id,
        "g": generation_id,
        "f": filters,
        "c": upstream,
    }
    raw = json.dumps(blob, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def unwrap_cursor(
    token: object, tool: str, repo_id: str, generation_id: str, filters: dict[str, Any]
) -> str | None:
    """Return the upstream cursor, or refuse a marker from anywhere else."""
    if token is None or token == "":
        return None
    if not isinstance(token, str) or len(token) > MAX_CURSOR_CHARS:
        raise invalid_request("cursor is not a continuation from this adapter.")
    blob: object = None
    try:
        padded = token + "=" * (-len(token) % 4)
        blob = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeError):
        pass
    if (
        isinstance(blob, dict)
        and blob.get("v") == 1
        and blob.get("t") == tool
        and blob.get("r") == repo_id
        and blob.get("g") == generation_id
        and blob.get("f") == filters
        and isinstance(blob.get("c"), str)
    ):
        return blob["c"]
    raise invalid_request(
        "cursor was issued for a different tool, repository, generation or "
        "filter and cannot be used here."
    )


# --- upstream checks -----------------------------------------------------------


def check_identity(body: dict[str, Any], repo_id: str, generation_id: str) -> None:
    """The answer is about the repository and generation that were asked for."""
    if canonical_uuid(body.get("repo_id")) != repo_id:
        raise invalid_upstream()
    if canonical_uuid(body.get("generation_id")) != generation_id:
        raise invalid_upstream()


def check_envelope(body: dict[str, Any], repo_id: str, generation_id: str) -> None:
    env = body.get("envelope")
    if not isinstance(env, dict):
        raise invalid_upstream()
    if canonical_uuid(env.get("repo_id")) != repo_id:
        raise invalid_upstream()
    gen = env.get("generation_id")
    if gen is not None and canonical_uuid(gen) != generation_id:
        raise invalid_upstream()


def check_path(body: dict[str, Any], path: str) -> None:
    if body.get("path") != path:
        raise invalid_upstream()


def returned_path_ok(path: object) -> bool:
    try:
        require_path(path)
    except ToolFailure:
        return False
    return True


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
