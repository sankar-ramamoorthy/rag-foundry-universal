"""Gateway credentials: caller token, admin secret and the two keys (FR-001,
FR-002, FR-047, FR-053).

* The caller token is ``LLM_GATEWAY_TOKEN`` if set. Otherwise one is generated
  and kept as the single file ``caller-token`` in a directory that holds nothing
  else, which the packaged runtime mounts read-only.
* The admin secret is ``LLM_ADMIN_SECRET`` if set, otherwise generated and kept in
  the state directory. It opens the gateway's admin routes only.
* The signing key signs pins; replacing it revokes every pin. The fingerprint key
  keys the routing fingerprint and is not replaced by revocation.

The values are read from their files when used, so every worker on the volume
sees a replaced key at once. Nothing here raises for a filesystem problem: the
routes stay disabled and the service, including Ask, starts as before.

Creating anything happens only in ``ensure()``, which the application runs once
at start-up. A request reads credentials and never creates them: a missing or
damaged one makes the routes refuse with ``gateway_unavailable``. The caller-token
file is mode 0644 on purpose and is safe only in its dedicated directory, which
the packaged runtime mounts read-only; check the actual mount when packaging.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import secrets
from pathlib import Path
from typing import List, Optional

from src.core import provider_capture
from src.gateway import store

logger = logging.getLogger(__name__)

TOKEN_FILE = "caller-token"
ADMIN_FILE = "admin-secret"
SIGNING_FILE = "signing.key"
FINGERPRINT_FILE = "fingerprint.key"

_VALID = re.compile(r"[A-Za-z0-9_-]{43}")  # 32 random bytes, base64url, no padding

# The container's locations. On Windows these would be directories at the root of
# the current drive, so a native run creates nothing there unless the variables
# name a directory (review of slice 1, finding 5).
DEFAULT_STATE_DIR = Path("/runtime/gateway")
DEFAULT_TOKEN_DIR = Path("/gateway-token")
NATIVE_WINDOWS = os.name == "nt"


def state_dir() -> Path:
    configured = os.getenv("LLM_GATEWAY_STATE_DIR")
    return Path(configured) if configured else DEFAULT_STATE_DIR


def token_dir() -> Path:
    configured = os.getenv("LLM_GATEWAY_TOKEN_DIR")
    return Path(configured) if configured else DEFAULT_TOKEN_DIR


def _usable(variable: str) -> bool:
    """A directory is used only if it was named, or if this is not native Windows,
    where the defaults would be directories at the drive root. When unusable
    nothing is read from it, created in it or trusted from it."""
    return bool(os.getenv(variable)) or not NATIVE_WINDOWS


def state_usable() -> bool:
    return _usable("LLM_GATEWAY_STATE_DIR")


def token_usable() -> bool:
    return _usable("LLM_GATEWAY_TOKEN_DIR")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _read(path: Path) -> Optional[str]:
    try:
        text = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return text if _VALID.fullmatch(text) else None


def _supplied(name: str) -> Optional[str]:
    value = os.getenv(name, "").strip()
    return value or None


def caller_token() -> Optional[str]:
    supplied = _supplied("LLM_GATEWAY_TOKEN")
    if supplied:
        return supplied
    return _read(token_dir() / TOKEN_FILE) if token_usable() else None


def admin_secret() -> Optional[str]:
    supplied = _supplied("LLM_ADMIN_SECRET")
    if supplied:
        return supplied
    return _read(state_dir() / ADMIN_FILE) if state_usable() else None


def credentials_distinct() -> bool:
    """False only when the token and the admin secret are the same value."""
    token, admin = caller_token(), admin_secret()
    return token is None or admin is None or token != admin


def _key(name: str) -> Optional[bytes]:
    text = _read(state_dir() / name) if state_usable() else None
    if text is None:
        return None
    return base64.urlsafe_b64decode(text + "=")


def signing_key() -> Optional[bytes]:
    return _key(SIGNING_FILE)


def fingerprint_key() -> Optional[bytes]:
    return _key(FINGERPRINT_FILE)


def write_token_file(token: str) -> None:
    """Replace the token file atomically. The runtime reads it, so it is world
    readable; the directory holds nothing else."""
    directory = token_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o755)
    store.atomic_write(directory / TOKEN_FILE, token, mode=0o644)


def replace_signing_key() -> None:
    """Revoke every pin by replacing the key that signs them."""
    if not state_usable():
        raise OSError("the gateway state directory is not configured")
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with store.locked(directory / ".lock"):
        store.atomic_write(directory / SIGNING_FILE, new_token())
    _register()


def _ensure_state() -> None:
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    needed = [FINGERPRINT_FILE, SIGNING_FILE]
    if not _supplied("LLM_ADMIN_SECRET"):
        needed.append(ADMIN_FILE)
    if all(_read(directory / name) for name in needed):
        return
    with store.locked(directory / ".lock"):
        for name in needed:
            if _read(directory / name) is None:
                store.atomic_write(directory / name, new_token())


def _ensure_token() -> None:
    if _supplied("LLM_GATEWAY_TOKEN") or _read(token_dir() / TOKEN_FILE):
        return
    try:
        with store.locked(state_dir() / ".lock"):
            if _read(token_dir() / TOKEN_FILE) is None:
                write_token_file(new_token())
    except OSError:
        if state_dir().is_dir():
            raise
        write_token_file(new_token())  # no lock is possible without a state dir


def register() -> None:
    """Register the current values for redaction. Read-only; cheap enough to run
    on every request, so a worker also learns a key another worker replaced."""
    _register()


def _register() -> None:
    values: List[Optional[str]] = [caller_token(), admin_secret()]
    if state_usable():
        for name in (SIGNING_FILE, FINGERPRINT_FILE):
            values.append(_read(state_dir() / name))
    provider_capture.register_secrets([v for v in values if v])


def ensure() -> None:
    """Create whatever is missing and register the values for redaction.

    Idempotent, and safe to repeat on every start. A filesystem problem is logged
    (without the error text, which can name paths) and leaves the affected routes
    disabled; it never stops the service.
    """
    steps = (
        (_ensure_state, "keys", "LLM_GATEWAY_STATE_DIR"),
        (_ensure_token, "caller token", "LLM_GATEWAY_TOKEN_DIR"),
    )
    for step, what, variable in steps:
        if not _usable(variable):
            logger.info("gateway %s not created: set %s to enable", what, variable)
            continue
        try:
            step()
        except OSError:
            logger.warning(
                "gateway %s could not be prepared; routes stay disabled", what
            )
    _register()
