"""One-time developer bootstrap. Only the model service stores the key."""

import re
from uuid import uuid4

import httpx

from src.gateway import credentials, store

BASE = "https://cloud-api.near.ai/v1"
KEY = re.compile(r"[A-Za-z0-9._~+/=-]{12,1024}")


def saved_endpoint() -> dict | None:
    if not credentials.state_usable():
        return None
    try:
        key = (credentials.state_dir() / "near-key").read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return None
    if not KEY.fullmatch(key):
        return None
    return {"provider": "openai", "api_base": BASE, "api_key": key, "timeout": 120}


async def _accepted(key: str) -> bool:
    """The catalog is public. Check auth without inference or real usage IDs."""
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
            probe = str(uuid4())
            response = await client.post(
                "https://cloud-platform.near.ai/v1/billing/costs",
                headers={"Authorization": "Bearer " + key},
                json={"requestIds": [probe]},
            )
            if response.status_code != 200:
                return False
            data = response.json()
            return isinstance(data, dict) and isinstance(data.get("requests"), list)
    except (httpx.HTTPError, ValueError):
        return False


async def provision(key: str) -> bool:
    from src.core import model_registry

    if not KEY.fullmatch(key) or key in (
        credentials.admin_secret(),
        credentials.caller_token(),
    ):
        return False
    directory = credentials.state_dir()
    path = directory / "near-key"
    if (
        path.exists()
        or any(
            e["name"] == "near"
            for e in model_registry.get_registry().describe_endpoints()
        )
        or not await _accepted(key)
    ):
        return False
    with store.locked(directory / ".near-lock"):
        registry = model_registry.get_registry()
        if path.exists() or any(
            e["name"] == "near" for e in registry.describe_endpoints()
        ):
            return False
        store.atomic_write(path, key)
        model_registry.reset_registry()
        return True
