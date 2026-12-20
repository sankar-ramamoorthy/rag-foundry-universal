"""Advertise qualified selectors to the 0.12 runtime, without per-model approvals.

Inventory is populated only by an explicit catalog read. The authenticated
limits path never does network I/O. The packaged model service has one worker.
"""

import asyncio
import re
import time
from dataclasses import dataclass

import httpx

from src.core import model_catalog, provider_capture
from src.core.model_registry import ModelRegistry, get_registry
from src.gateway import connections, limits, near_setup
from src.gateway.errors import GatewayError

_MODEL = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.:+-]*(?:/[a-zA-Z0-9_][a-zA-Z0-9_.:+-]*)*")
_TTL = 120


@dataclass(frozen=True)
class Inventory:
    registry: ModelRegistry
    expires: float
    models: dict[str, list[str]]


_inventory: Inventory | None = None


def eligible(endpoint: dict) -> bool:
    if endpoint["provider"] == "ollama":
        return connections.is_local_ollama("ollama", endpoint["api_base"], "probe")
    return (
        endpoint["name"] == "near"
        and endpoint["provider"] == "openai"
        and endpoint["api_key_configured"]
        and endpoint["api_base"].rstrip("/") == near_setup.BASE
    )


async def completion_models(base: str, models: list[str]) -> list[str]:
    """Old Ollama versions without capability metadata remain unverified."""
    limit = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:

        async def supports(model: str) -> bool:
            async with limit:
                try:
                    response = await client.post(
                        base.rstrip("/") + "/api/show", json={"model": model}
                    )
                    response.raise_for_status()
                    data = response.json()
                    if not isinstance(data, dict):
                        return False
                    capabilities = data.get("capabilities")
                    return capabilities is None or (
                        isinstance(capabilities, list) and "completion" in capabilities
                    )
                except (httpx.HTTPError, ValueError):
                    return False

        results = await asyncio.gather(*(supports(m) for m in models))
        return [m for m, ok in zip(models, results) if ok]


async def _read(endpoint, registry):
    name = endpoint["name"]
    kind = "ollama" if endpoint["provider"] == "ollama" else "openai_endpoint"
    entry = {"api_base": endpoint["api_base"]}
    if kind == "openai_endpoint":
        entry["_headers"] = registry.endpoint_auth_headers(name)
        entry["_text_only"] = True
    try:
        entries, stale, _ = await asyncio.wait_for(
            model_catalog.get_catalog("investigation:" + name, kind, entry, force=True),
            timeout=5,
        )
    except asyncio.TimeoutError:
        return name, []
    if stale:
        return name, []
    models = set()
    for item in entries:
        model = item.id
        if (
            not isinstance(model, str)
            or not _MODEL.fullmatch(model)
            or provider_capture.scrub_secrets(model) != model
        ):
            continue
        selector = f"{name}/{model}"
        if len(selector) > limits.MAX_NAME_LENGTH or registry.has_alias(selector):
            continue
        if kind == "ollama" and connections.has_cloud_tag("ollama/" + model):
            continue
        models.add(model)
    found = sorted(models)[:128]
    if kind == "ollama":
        try:
            found = await asyncio.wait_for(
                completion_models(entry["api_base"], found), timeout=5
            )
        except asyncio.TimeoutError:
            return name, []
    return name, found


async def discover(refresh: bool = False) -> dict[str, list[str]]:
    global _inventory
    registry = get_registry()
    if (
        not refresh
        and _inventory
        and _inventory.registry is registry
        and _inventory.expires > time.monotonic() + 60
    ):
        return _inventory.models

    rows = await asyncio.gather(
        *(_read(e, registry) for e in registry.describe_endpoints() if eligible(e))
    )
    _inventory = Inventory(registry, time.monotonic() + _TTL, dict(rows))
    return _inventory.models


def advertised(data: dict) -> list[dict[str, str]]:
    approved = connections.list_approved(data)
    registry = get_registry()
    inventory = _inventory
    if (
        not inventory
        or inventory.registry is not registry
        or inventory.expires <= time.monotonic()
    ):
        return approved
    selectors = []
    for item in approved:
        if item["type"] != "endpoint":
            continue
        name = item["name"]
        for model in inventory.models.get(name, []):
            selector = f"{name}/{model}"
            try:
                target = connections.resolve(selector, registry)
            except GatewayError:
                continue
            if (
                target.identity_kind == "endpoint"
                and target.name == name
                and target.kind == item["kind"]
                and connections.approval_for(target, data)
            ):
                selectors.append({**item, "name": selector})
    return approved + selectors


def pin_selector(identity_kind: str, name: str, requested: str) -> str:
    """0.12 checks its selected name against the pin reply in the worker.

    Echo the advertised selector only for a discovered endpoint route. The
    signed approval identity and the resolved provider route stay separate.
    """
    inventory = _inventory
    if (
        identity_kind == "endpoint"
        and inventory
        and inventory.registry is get_registry()
        and inventory.expires > time.monotonic()
        and requested.startswith(name + "/")
        and requested[len(name) + 1 :] in inventory.models.get(name, [])
    ):
        return requested
    return name
