"""Per-run evidence pass (spec 030, FR-010 to FR-012; #551).

A pass names one repository and one generation and expires. The orchestrator
creates it when it submits a run and verifies it on each evidence read; nothing
is stored. It travels only in `HEADER`. Never log it or place it in a URL, a
body, a record or an error message.

It limits what one *pass* may read. Foundry cannot tell which run inside the
runtime presents it (spec 030 D7, #598).
"""

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

HEADER = "X-Foundry-Evidence-Pass"
# The runtime's longest run (300 s) plus its worker and start margins.
LIFETIME_SECONDS = 360
MAX_LENGTH = 1024
_DOMAIN = b"foundry-evidence-pass/v1"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _mac(secret: str, payload: str) -> str:
    # A derived key, so that a signed run ID is never accepted as a pass.
    key = hmac.new(secret.encode(), _DOMAIN, hashlib.sha256).digest()
    return _b64(hmac.new(key, payload.encode(), hashlib.sha256).digest())


def create(secret: str, repo_id: str, generation_id: str) -> str:
    claims = {
        "v": 1,
        "repo_id": repo_id,
        "generation_id": generation_id,
        "expires_at": int(time.time()) + LIFETIME_SECONDS,
    }
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode())
    return f"{payload}.{_mac(secret, payload)}"


def verify(secret: str, token: str) -> Optional[tuple[str, str]]:
    """(repo_id, generation_id) of a genuine, unexpired pass, else None."""
    if not secret or len(token) > MAX_LENGTH or not token.isascii():
        return None
    payload, _, mac = token.partition(".")
    if not payload or not hmac.compare_digest(mac, _mac(secret, payload)):
        return None
    try:
        claims = json.loads(
            base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        )
        repo_id, generation_id = claims["repo_id"], claims["generation_id"]
        if claims["v"] != 1 or time.time() >= claims["expires_at"]:
            return None
    except (ValueError, TypeError, KeyError):
        return None
    if not isinstance(repo_id, str) or not isinstance(generation_id, str):
        return None
    return repo_id, generation_id
