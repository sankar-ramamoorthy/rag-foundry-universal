"""Model selection and settings contract for the product UI (issue #490).

The read paths report what llm_service can serve and which settings each kind
of endpoint accepts, so the UI renders from server truth. It never gates
selection: any identifier the registry accepts works whether or not it is
listed here, and nothing marks a model as qualified. Endpoint addresses and
credential values are never returned. Operator writes require gateway authentication.
"""

from typing import Any, Literal, Optional

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from src.api.v1.product_routes import (
    ERRORS,
    ProductFailure,
    failure_response,
    unexpected_failure_response,
)
from src.core.config import get_settings

router = APIRouter(prefix="/product", tags=["product"])

Kind = Literal["ollama", "openai_compatible", "native"]


class ModelPreset(BaseModel):
    alias: str
    model: str
    kind: Kind
    hosted: bool
    is_default: bool


class ModelEndpoint(BaseModel):
    name: str
    kind: Kind
    hosted: bool
    credential_configured: bool
    discoverable: bool


class KindSettings(BaseModel):
    supported: list[str]
    reasoning: list[str]


class SettingsBounds(BaseModel):
    max_tokens: int
    timeout_seconds: int
    num_ctx: int


class AskCapacity(BaseModel):
    """What Ask fixes for an answer, as configured values (issue #502).

    `output_reserve_tokens` is the deployment's configured reserve. It is an
    intent: it bounds a `max_tokens` the user sets (`max_tokens_limit`), and is
    sent to the provider only when the model has a verified capacity profile.
    Whether a limit was enforced for a given answer is in that answer's
    effective record, not here."""

    context_window_governed: bool
    output_reserve_tokens: int
    max_tokens_limit: int


class CaptureAvailability(BaseModel):
    per_request: bool


class ProductModels(BaseModel):
    default_alias: str
    presets: list[ModelPreset]
    endpoints: list[ModelEndpoint]
    kinds: dict[str, KindSettings]
    bounds: SettingsBounds
    ask_capacity: AskCapacity
    capture: CaptureAvailability


class CatalogModel(BaseModel):
    id: str
    value: str
    free: Optional[bool] = None


class ModelCatalog(BaseModel):
    source: str
    status: Literal["available", "unavailable", "unsupported"]
    stale: bool = False
    models: list[CatalogModel] = Field(default_factory=list)


class ResolvedIdentifier(BaseModel):
    requested: str
    resolved_model: str
    alias: Optional[str] = None
    endpoint: Optional[str] = None
    kind: Kind
    hosted: bool
    known_alias: bool


async def _llm_get(path: str, params: Optional[dict] = None) -> Any:
    base = get_settings().LLM_SERVICE_URL
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{base}{path}", params=params)
    except httpx.HTTPError as exc:
        raise ProductFailure(
            "unavailable", 503, "the model service is not reachable"
        ) from exc
    if response.status_code == 400:
        body = response.json() if response.content else {}
        raise ProductFailure(
            "invalid_request",
            400,
            "not a preset, '<endpoint>/<model>' or 'provider/model' identifier",
            {"valid_aliases": body.get("valid_aliases", [])},
        )
    if response.status_code >= 400:
        raise ProductFailure("unavailable", 503, "the model service returned an error")
    return response.json()


def _discoverable(endpoint: dict) -> bool:
    return endpoint.get("kind") in ("ollama", "openai_compatible")


@router.get("/models", response_model=ProductModels, responses=ERRORS)
async def list_models():
    try:
        menu = await _llm_get("/v1/models")
        schema = await _llm_get("/v1/generation-settings")
        reserve = get_settings().OUTPUT_RESERVE_TOKENS
        ceiling = int(schema["ceilings"]["max_tokens"])
        return ProductModels(
            default_alias=menu["default"],
            presets=[
                ModelPreset(
                    alias=m["alias"],
                    model=m["model"],
                    kind=m["kind"],
                    hosted=m["hosted"],
                    is_default=bool(m.get("is_default")),
                )
                for m in menu["models"]
            ],
            endpoints=[
                ModelEndpoint(
                    name=e["name"],
                    kind=e["kind"],
                    hosted=e["hosted"],
                    credential_configured=bool(e.get("api_key_configured")),
                    discoverable=_discoverable(e),
                )
                for e in menu["endpoints"]
            ],
            kinds={
                kind: KindSettings(**support)
                for kind, support in schema["kinds"].items()
            },
            bounds=SettingsBounds(**schema["ceilings"]),
            ask_capacity=AskCapacity(
                context_window_governed=True,
                output_reserve_tokens=reserve,
                max_tokens_limit=min(reserve, ceiling),
            ),
            capture=CaptureAvailability(
                per_request=bool((schema.get("capture") or {}).get("per_request"))
            ),
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()


@router.get("/models/resolve", response_model=ResolvedIdentifier, responses=ERRORS)
async def resolve_model(model: str):
    """How an identifier would route. No provider is called and nothing is
    gated: any alias, `<endpoint>/<model>` or `provider/model` resolves."""
    try:
        return ResolvedIdentifier(
            **await _llm_get("/v1/models/resolve", {"model": model})
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()


@router.get("/models/{source}/catalog", response_model=ModelCatalog, responses=ERRORS)
async def model_catalog(source: str):
    """Discovered models for one endpoint or provider. Advisory: the list can
    be stale or unavailable and never limits what may be selected."""
    try:
        menu = await _llm_get("/v1/models")
        provider = next(
            (p for p in menu.get("providers", []) if p["name"] == source), None
        )
        endpoint = next((e for e in menu["endpoints"] if e["name"] == source), None)
        if provider is not None and provider.get("configured"):
            return ModelCatalog(
                source=source,
                status="available" if provider.get("catalog") else "unavailable",
                stale=bool(provider.get("catalog_stale")),
                models=[
                    CatalogModel(
                        id=m["id"], value=f"{source}/{m['id']}", free=m.get("free")
                    )
                    for m in provider["catalog"]
                ],
            )
        if endpoint is None and provider is None:
            raise ProductFailure("not_found", 404, "no such endpoint or provider")
        if endpoint is None or not _discoverable(endpoint):
            status = "unavailable" if provider is not None else "unsupported"
            return ModelCatalog(source=source, status=status)
        ids = endpoint.get("available_models")
        return ModelCatalog(
            source=source,
            status="available" if ids else "unavailable",
            models=[CatalogModel(id=i, value=f"{source}/{i}") for i in ids or []],
        )
    except ProductFailure as exc:
        return failure_response(exc)
    except Exception:
        return unexpected_failure_response()


class OperatorPrice(BaseModel):
    model_config = {"extra": "forbid"}
    model: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.:+/-]{0,199}$")
    input_per_million: str = Field(pattern=r"^[0-9]{1,9}(\.[0-9]{1,6})?$")
    output_per_million: str = Field(pattern=r"^[0-9]{1,9}(\.[0-9]{1,6})?$")
    valid_until: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class InvestigationSetup(BaseModel):
    model_config = {"extra": "forbid"}
    action: Literal["initialize_near", "approve_near", "enable_local", "declare_price"]
    price: Optional[OperatorPrice] = None


class SetupResult(BaseModel):
    saved: bool


@router.put(
    "/models/investigation-settings", response_model=SetupResult, responses=ERRORS
)
async def investigation_setup(change: InvestigationSetup, request: Request):
    """Narrow operator actions. Only the gateway authenticates the secret.
    Do not use a generic proxy or return the administrator's settings view."""
    secret = request.headers.get("x-admin-secret")
    if not secret or not secret.isascii() or not secret.isprintable():
        return failure_response(
            ProductFailure(
                "invalid_request", 400, "Gateway administrator authentication required."
            )
        )
    headers = {"X-Admin-Secret": secret}
    route = "settings"
    if change.action == "initialize_near":
        key = request.headers.get("x-near-key", "")
        if not key or not key.isascii() or not key.isprintable():
            return failure_response(
                ProductFailure("invalid_request", 400, "Provide a NEAR key.")
            )
        headers["X-Near-Key"] = key
        route = "near"
        body = {}
    elif change.action == "approve_near":
        body = {"approve": [{"kind": "endpoint", "name": "near"}]}
    elif change.action == "enable_local":
        body = {"local_ollama": True}
    elif change.price:
        price = change.price.model_dump()
        price.update(currency="USD", model="near/" + change.price.model)
        body = {"prices": {"declare": [price]}}
    else:
        return failure_response(
            ProductFailure(
                "invalid_request", 400, "Provide the exact NEAR model and rates."
            )
        )
    try:
        async with httpx.AsyncClient(
            trust_env=False, timeout=10, follow_redirects=False
        ) as client:
            response = await client.put(
                f"{get_settings().LLM_SERVICE_URL}/v1/gateway/admin/{route}",
                headers=headers,
                json=body,
            )
    except (httpx.HTTPError, ValueError):
        return failure_response(
            ProductFailure("unavailable", 503, "Gateway settings are unavailable.")
        )
    if response.status_code != 200:
        message = (
            "Gateway administrator authentication failed."
            if response.status_code == 403
            else "Check NEAR connectivity, existing setup and API key."
            if route == "near"
            else "Check the gateway endpoint, approval, rates and expiry."
        )
        return failure_response(ProductFailure("invalid_request", 400, message))
    return SetupResult(saved=True)
