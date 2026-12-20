# llm-service/src/api/v1/main.py - MS7-IS2 FIXED
import asyncio
import logging
from contextlib import asynccontextmanager

from typing import Annotated, Literal

from fastapi import FastAPI, Header, Query
from fastapi.responses import JSONResponse
from shared.runtime_provenance import install_version_route

from src.api.v1.models import GenerateRequest
from src.api.v1 import admin  # WP-M7: runtime model policy admin endpoints
from src.api.v1 import summarize  # 🔥 MS7-IS2: Import summarize module
from src import gateway  # spec 022: inference gateway (control plane)
from src.gateway import completions as gateway_completions
from src.gateway import routes as gateway_routes
from src.core.config import (
    DEFAULT_LLM_PROVIDER,
    OLLAMA_MODEL,
)
from src.core import model_catalog, provider_capture
from src.core import generation_settings
from src.core.logging_config import (
    configure_logging,
    describe_error,
    error_location,
)
from src.core.generation_settings import SettingsError, kind_for, kind_of
from src.core.rag_capacity import CapacityError, RagCapacity
from src.core.llm_client import AllProvidersFailedError, generate_completion
from src.core.model_registry import (
    DEFAULT_ALIAS,
    UnknownModelAliasError,
    get_registry,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()  # issue #505: at startup, not on import
    gateway.start()  # spec 022: credentials; never blocks start-up
    yield


app = FastAPI(title="LLM Service", lifespan=lifespan)
install_version_route(app, "llm_service")

# 🔥 MS7-IS2: Add summarize router FIRST (prefix=/v1/summarize)
app.include_router(summarize.router)
app.include_router(admin.router)
app.include_router(gateway_routes.router)  # spec 022 (#516)
app.include_router(gateway_completions.router)  # spec 022 slice 2 (#516)


def _reply_text(exc: Exception) -> str:
    """Issue #505: an error returned to a caller keeps its message, but a
    provider that echoed a configured credential does not hand it back."""
    return provider_capture.scrub_secrets(str(exc))

@app.post("/generate")
async def generate(
    request: GenerateRequest,
    provider: str | None = Query(None),
    model: str | None = Query(None),
    x_trace_id: str | None = Header(None),
    x_repo_id: str | None = Header(None),
    x_generation_id: str | None = Header(None),
    x_llm_capture: Annotated[bool | None, Header()] = None,
    x_rag_capacity: Annotated[Literal["compatibility", "enlarged"] | None,
                              Header()] = None,
    x_rag_output_reserve: Annotated[int | None, Header(gt=0)] = None,
) -> dict:
    # Issue #344: correlation for opt-in provider-request capture only;
    # has no effect on generation and nothing is recorded when disabled.
    provider_capture.set_request_meta(
        trace_id=x_trace_id,
        repo_id=x_repo_id,
        generation_id=x_generation_id,
        capture=bool(x_llm_capture),  # issue #492: this request only
    )
    try:
        capacity = {}
        if request.evidence_passages is not None and x_rag_capacity is None:
            raise ValueError("evidence_passages requires RAG capacity headers")
        if x_rag_capacity is not None:
            if x_rag_output_reserve is None:
                raise ValueError("missing RAG output reserve")
            capacity["rag_capacity"] = RagCapacity(
                enlarged=x_rag_capacity == "enlarged",
                output_reserve_tokens=x_rag_output_reserve,
                evidence_passages=request.evidence_passages,
            )
        return await generate_completion(
            context=request.context,
            query=request.query,
            provider=provider,
            model=model,
            settings=request.settings,
            **capacity,
        )
    except SettingsError as exc:
        # Issue #489: a setting that cannot be applied is a client error
        # naming the field, raised before any provider call.
        return JSONResponse(
            status_code=422,
            content={
                "error": "unsupported_setting",
                "field": exc.field,
                "detail": exc.reason,
            },
        )
    except CapacityError as exc:
        return JSONResponse(
            status_code=413, content={"error": "capacity", "detail": _reply_text(exc)}
        )
    except UnknownModelAliasError as e:
        # WP-M1: unknown alias is a client error, with the valid menu
        return JSONResponse(
            status_code=400,
            content={"error": str(e), "valid_aliases": e.valid_aliases},
        )
    except ValueError as e:
        return JSONResponse(status_code=400, content={"error": _reply_text(e)})
    except AllProvidersFailedError as e:
        # WP-M2: actionable outage message, not a stack trace
        logger.error(
            "All LLM providers failed: attempted=%s %s",
            ",".join(e.attempted),
            describe_error(e.last_error),
        )
        return JSONResponse(
            status_code=503,
            content={"error": _reply_text(e), "attempted_models": e.attempted},
        )
    except Exception as e:
        logger.error(
            "Error in /generate: %s\n%s", describe_error(e), error_location(e)
        )
        return JSONResponse(status_code=500, content={"error": _reply_text(e)})

async def _endpoint_inventory(endpoint: dict) -> dict:
    """issue #43: enrich a named endpoint with its live model list so
    the UI can offer `<endpoint>/<model>` choices. Best-effort — an
    unreachable endpoint reports available_models: null and the menu
    still renders. WP-M6: now goes through the shared TTL-cached catalog
    (model_catalog.py) instead of probing /api/tags on every request.
    Issue #490: also carries kind/hosted, and lists OpenAI-compatible
    endpoints with their own credentials (never returned)."""
    entry = dict(endpoint)
    entry["available_models"] = None
    provider = entry.get("provider")
    kind = kind_for(provider or "ollama", entry.get("api_base"))
    entry["kind"] = kind
    entry["hosted"] = kind != "ollama"
    models = None
    if provider == "ollama":
        models, _stale, _configured = await model_catalog.get_catalog(
            entry["name"], "ollama", entry
        )
    elif provider == "openai":
        fetch_entry = {
            "api_base": entry["api_base"],
            "_headers": get_registry().endpoint_auth_headers(entry["name"]),
        }
        models, _stale, _configured = await model_catalog.get_catalog(
            entry["name"], "openai_endpoint", fetch_entry
        )
    if models:
        entry["available_models"] = [m.id for m in models]
    # Issue #505: a password written into the address is a credential too.
    entry["api_base"] = provider_capture.scrub_secrets(entry["api_base"])
    return entry


async def _provider_inventory(provider: dict, *, free_only: bool) -> dict:
    """WP-M6: enrich a provider family with its discovered model catalog.
    Advisory/observational only — never a gate on what /generate accepts.
    An unconfigured or unreachable provider still renders in the menu
    (catalog: [] / null-flagged fields), it just has nothing to show."""
    models, stale, configured = await model_catalog.get_catalog(
        provider["name"], provider["name"], provider
    )
    if free_only:
        models = [m for m in models if m.free is True]
    return {
        "name": provider["name"],
        "configured": configured,
        "catalog": [{"id": m.id, "free": m.free} for m in models],
        "catalog_stale": stale,
    }


def _with_kind(registry, alias_entry: dict) -> dict:
    """Issue #490: each preset says what kind of endpoint serves it."""
    kind = kind_of(registry.resolve(None, alias_entry["alias"]))
    return {**alias_entry, "kind": kind, "hosted": kind != "ollama"}


@app.get("/v1/models/resolve")
def resolve_model(model: str = Query(...)):
    """Issue #490: how an identifier would route, with no provider call and
    no gate: any alias, `<endpoint>/<model>` or `provider/model` string that
    the registry accepts resolves, listed or not."""
    registry = get_registry()
    try:
        resolved = registry.resolve(None, model)
    except UnknownModelAliasError as e:
        return JSONResponse(
            status_code=400,
            content={"error": str(e), "valid_aliases": e.valid_aliases},
        )
    known = registry.has_alias(model)
    kind = kind_of(resolved)
    return {
        "requested": model,
        "resolved_model": resolved.model,
        "alias": resolved.alias if known else None,
        "endpoint": None if known else resolved.alias,
        "kind": kind,
        "hosted": kind != "ollama",
        "known_alias": known,
    }


@app.get("/v1/generation-settings")
def generation_settings_schema() -> dict:
    """Issue #490: what each endpoint kind accepts and the administrative
    ceilings, from the rules validation enforces."""
    return {
        "kinds": generation_settings.support_matrix(),
        "ceilings": generation_settings.ceilings(),
        "capture": {"per_request": provider_capture.per_request_allowed()},
    }


@app.get("/v1/models")
async def list_models(free_only: bool = Query(False)) -> dict:
    """WP-M5 + issue #43 + WP-M6: aliases from models.yaml, the default,
    named endpoints with live model inventories, and each provider
    family's dynamically discovered model catalog (advisory only —
    `?free_only=true` filters each provider's catalog to models the
    provider's own pricing data marks as free; it never affects `models`/
    `endpoints`, which have no reliable per-request cost signal)."""
    registry = get_registry()
    endpoints, providers = await asyncio.gather(
        asyncio.gather(
            *(_endpoint_inventory(e) for e in registry.describe_endpoints())
        ),
        asyncio.gather(
            *(
                _provider_inventory(p, free_only=free_only)
                for p in registry.describe_providers()
            )
        ),
    )
    return {
        "models": [_with_kind(registry, m) for m in registry.describe()],
        "default": DEFAULT_ALIAS,
        "endpoints": list(endpoints),
        "providers": list(providers),
    }


@app.get("/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "default_provider": DEFAULT_LLM_PROVIDER,
        "ollama_model": OLLAMA_MODEL,
    }


@app.get("/v1/models/investigation")
async def investigation_inventory(refresh: bool = False) -> dict:
    """Model IDs for the two Investigate providers. No approval information."""
    from src.gateway.investigation_models import discover

    return await discover(refresh)
