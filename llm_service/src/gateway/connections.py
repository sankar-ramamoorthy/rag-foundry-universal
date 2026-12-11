"""Connections: resolution, approval and the routing fingerprint (spec 022).

Nothing here is a second registry. Models are resolved by the existing
``ModelRegistry``; this module adds a *filter* over it. A connection is an alias,
a named endpoint, or a provider prefix, with the provider and address it has
now. Resolution reads configuration only and makes no network request.

Credentials never enter a fingerprint or an approval. The fingerprint covers what
decides where a request goes and who it is sent as: the provider, the address
without user or password, every header name, every header value that is not a
classified credential, and the account selectors the library would read from the
environment. Only classified credentials may rotate (FR-005, FR-028).

One operation reads the registry once. ``resolve`` and ``current`` return a
``Connection`` that carries the resolved configuration it was built from, and the
fingerprint and the approval are computed from that object, never from a second
reading (review of slice 1, finding 4). The registry is replaced when a policy
changes, so two readings in one operation could describe two configurations. An
API version, where one is configured, travels in the address or in a header, and
both are fingerprinted; the registry has no separate version field.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from src.core.model_registry import ModelRegistry, ResolvedModel, get_registry
from src.gateway import credentials
from src.gateway.errors import GatewayError

IDENTITY_KINDS = ("alias", "endpoint", "provider")

# The six routes the first release supports (spec 022, "Provider support").
SUPPORTED_PROVIDERS = (
    "anthropic",
    "groq",
    "nvidia_nim",
    "ollama",
    "openai",
    "openrouter",
)

# Where each hosted provider is reached when the registry names no address. The
# gateway sends to the address it fingerprinted, so an environment override such
# as ANTHROPIC_API_BASE is not honoured.
DEFAULT_ADDRESS = {
    "anthropic": "https://api.anthropic.com",
    "groq": "https://api.groq.com/openai/v1",
    "nvidia_nim": "https://integrate.api.nvidia.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

LOCAL_OLLAMA_HOSTS = ("host.docker.internal", "localhost", "127.0.0.1", "::1")
LOCAL_OLLAMA_PORT = 11434

# Headers that always carry a credential (FR-005). Compared in lower case.
CREDENTIAL_HEADERS = ("authorization", "proxy-authorization", "x-api-key", "api-key")

# The API version Anthropic's Messages API is called with when the registry entry
# names none (owner decision, 2026-12-09). A registry entry names one with an
# `anthropic-version` header; that header is then the version, not a collision.
DEFAULT_ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_VERSION_HEADER = "anthropic-version"

# Environment variables that select an account for a route and that the library
# would read. Only the OpenAI route has any (FR-028). Attribution headers some
# libraries add from the environment are not covered, and are unsupported.
ACCOUNT_SELECTORS = {
    "openai": ("OPENAI_ORGANIZATION", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"),
}


@dataclass(frozen=True)
class Connection:
    identity_kind: str  # alias, endpoint or provider
    name: str  # the alias, the endpoint or the provider prefix
    route: str  # provider/model, as resolved now
    provider: str
    kind: str  # ollama or hosted
    address: str  # normalised, without user or password
    # The configuration this connection was built from: the snapshot that the
    # fingerprint and the transport use. Holds credentials, so never shown.
    resolved: ResolvedModel = field(repr=False, compare=False)
    # The account selectors the environment held when this snapshot was made (FR-028).
    # The fingerprint and the transport use these, never a later reading.
    selectors: Dict[str, str] = field(default_factory=dict, repr=False, compare=False)


def _provider_of(route: str) -> str:
    provider = route.split("/", 1)[0]
    return "ollama" if provider == "ollama_chat" else provider


def normalise_address(url: str) -> Optional[str]:
    """scheme://host[:port][/path], lower case, without user, password or a
    trailing slash. None for anything that is not an http or https address."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    shown = f"[{host}]" if ":" in host else host
    netloc = f"{shown}:{port}" if port is not None else shown
    address = f"{parts.scheme.lower()}://{netloc}{parts.path.rstrip('/')}"
    return f"{address}?{parts.query}" if parts.query else address


def _identity(model: str, registry: ModelRegistry) -> Tuple[str, str]:
    if registry.has_alias(model):
        return "alias", model
    if "/" in model:
        prefix = model.split("/", 1)[0]
        if prefix in {e["name"] for e in registry.describe_endpoints()}:
            return "endpoint", prefix
        return "provider", prefix
    return "alias", model  # unknown: the registry rejects it with its own error


def _build(identity_kind: str, name: str, resolved: ResolvedModel) -> Connection:
    provider = _provider_of(resolved.model)
    if provider not in SUPPORTED_PROVIDERS:
        raise GatewayError.of(
            "unsupported_provider",
            f"provider '{provider}' is not supported by the gateway",
        )
    address: Optional[str] = None
    if resolved.api_base:
        address = normalise_address(resolved.api_base)
        if address is None:
            raise GatewayError.of(
                "unsupported_provider", "the connection's address is not usable"
            )
    elif provider in DEFAULT_ADDRESS:
        address = DEFAULT_ADDRESS[provider]
    if address is None:
        raise GatewayError.of(
            "unsupported_provider",
            f"provider '{provider}' needs a custom address on the gateway",
        )
    hosted = provider != "ollama"
    return Connection(
        identity_kind=identity_kind,
        name=name,
        route=resolved.model,
        provider=provider,
        kind="hosted" if hosted else "ollama",
        address=address,
        resolved=resolved,
        selectors=account_selectors(provider),
    )


def _resolve_model(model: str, registry: ModelRegistry) -> ResolvedModel:
    try:
        return registry.resolve(None, model)
    except ValueError as exc:  # includes UnknownModelAliasError
        raise GatewayError.of(
            "invalid_request", "the model is not known to this service", field="model"
        ) from exc


def resolve(model: str, registry: Optional[ModelRegistry] = None) -> Connection:
    """The connection a model string is served through, as configured now. Reads
    the registry once, or uses the one given."""
    registry = registry or get_registry()
    identity_kind, name = _identity(model, registry)
    return _build(identity_kind, name, _resolve_model(model, registry))


def _probe(identity_kind: str, name: str, registry: ModelRegistry) -> ResolvedModel:
    """The configuration of a connection by name, whatever model it serves."""
    return _resolve_model(
        name if identity_kind == "alias" else f"{name}/probe", registry
    )


def current(
    identity_kind: str, name: str, registry: Optional[ModelRegistry] = None
) -> Connection:
    registry = registry or get_registry()
    return _build(identity_kind, name, _probe(identity_kind, name, registry))


def account_selectors(provider: str) -> Dict[str, str]:
    return {
        variable: os.environ[variable]
        for variable in ACCOUNT_SELECTORS.get(provider, ())
        if os.environ.get(variable)
    }


def _keyed(label: str, value: str) -> str:
    key = credentials.fingerprint_key()
    if key is None:
        raise GatewayError.of(
            "gateway_unavailable", "the gateway's keys are not available"
        )
    message = f"foundry-gateway:{label}\0{value}".encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class RoutingInputs:
    """Everything that decides where a request goes and as whom, taken from one
    connection snapshot. The fingerprint is computed from these and a transport
    sends from them, so the two cannot differ (FR-028)."""

    provider: str
    address: str
    # Every header of the registry entry, credentials included: never shown.
    headers: Dict[str, str] = field(repr=False)
    credential_names: frozenset = field(repr=False)  # lower case
    selectors: Dict[str, str] = field(repr=False)
    # The API version a route is called with, where it has one (Anthropic). It is
    # part of the fingerprint only when set, so no other route's fingerprint, and
    # no existing pin, changes.
    api_version: Optional[str] = None


def _api_version(provider: str, headers: Dict[str, str]) -> Optional[str]:
    """The effective API version of a route that has one: the registry's
    ``anthropic-version`` header if it sets one, else the built-in default."""
    if provider != "anthropic":
        return None
    for name, value in headers.items():
        if isinstance(name, str) and name.lower() == ANTHROPIC_VERSION_HEADER:
            if isinstance(value, str) and value:
                return value
    return DEFAULT_ANTHROPIC_VERSION


def routing_inputs(connection: Connection) -> RoutingInputs:
    resolved = connection.resolved
    classified: set[str] = set(CREDENTIAL_HEADERS)
    classified.update(h.lower() for h in resolved.credential_headers or ())
    headers = dict(resolved.extra_headers or {})
    return RoutingInputs(
        provider=connection.provider,
        address=connection.address,
        headers=headers,
        credential_names=frozenset(classified),
        selectors=dict(connection.selectors),
        api_version=_api_version(connection.provider, headers),
    )


def fingerprint_inputs(inputs: RoutingInputs) -> str:
    """A keyed fingerprint of where and as whom requests go. Credential header
    values are left out, so only they may rotate."""
    headers = sorted(
        (header.lower(), None if header.lower() in inputs.credential_names else value)
        for header, value in inputs.headers.items()
    )
    routing: Dict[str, Any] = {
        "provider": inputs.provider,
        "address": inputs.address,
        "headers": headers,
        "selectors": inputs.selectors,
    }
    if inputs.api_version is not None:
        routing["api_version"] = inputs.api_version
    return _keyed("routing", json.dumps(routing, sort_keys=True, separators=(",", ":")))


def fingerprint_of(connection: Connection) -> str:
    """The fingerprint of a connection, from its own snapshot."""
    return fingerprint_inputs(routing_inputs(connection))


def fingerprint(identity_kind: str, name: str) -> str:
    """The fingerprint of a connection by name, from one reading of the registry."""
    return fingerprint_of(current(identity_kind, name))


def is_local_ollama(provider: str, address: str, route: str) -> bool:
    """The standard local Ollama: provider Ollama, a local host on port 11434, and
    not an Ollama cloud model. The exclusion goes by name and is no guarantee that
    Ollama does not forward a request (ADR-060)."""
    if provider != "ollama":
        return False
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return False
    if (parts.hostname or "").lower() not in LOCAL_OLLAMA_HOSTS:
        return False
    if port != LOCAL_OLLAMA_PORT:
        return False
    return not has_cloud_tag(route)


def has_cloud_tag(route: str) -> bool:
    """True for an Ollama cloud model: a tag of ``cloud`` or ending ``-cloud``. The
    test goes by name and is no guarantee about where Ollama sends a request."""
    model = route.split("/", 1)[1] if "/" in route else route
    tag = model.rsplit(":", 1)[1] if ":" in model else model
    return tag == "cloud" or tag.endswith("-cloud")


def make_approval(
    identity_kind: str, name: str, registry: Optional[ModelRegistry] = None
) -> Dict[str, str]:
    """A new approval record for a connection the registry knows (FR-025). It holds
    the provider and a keyed fingerprint of the address, and a fresh identifier
    (FR-054). ``registry`` is the one reading an update shares with its other steps;
    without it the registry is read once here."""
    registry = registry or get_registry()  # the check and the record agree
    known = (
        (identity_kind == "alias" and registry.has_alias(name))
        or (
            identity_kind == "endpoint"
            and name in {e["name"] for e in registry.describe_endpoints()}
        )
        or (identity_kind == "provider" and name in SUPPORTED_PROVIDERS)
    )
    if not known:
        raise GatewayError.of(
            "invalid_request",
            f"{identity_kind} '{name}' is not known to this service",
            field="approve",
        )
    connection = current(identity_kind, name, registry)
    return {
        "id": secrets.token_hex(8),
        "kind": identity_kind,
        "name": name,
        "provider": connection.provider,
        "address": _keyed("approval-address", connection.address),
        "approved_at": datetime.now(timezone.utc).isoformat(),
    }


def approval_for(
    connection: Connection, settings: Dict[str, Any], route: Optional[str] = None
) -> Optional[str]:
    """The identifier of the approval that covers this connection now, or None.

    ``route`` is the model route the caller asked for; it defaults to the
    connection's own and matters only for the local-Ollama cloud-tag exclusion.

    An explicit approval covers a connection only while its provider and address
    are the ones that were approved, so it does not follow a repointed alias to a
    new provider or address (FR-045). Otherwise the built-in approval for the
    standard local Ollama applies, if it has not been withdrawn (FR-026).
    """
    route = connection.route if route is None else route
    for approval in settings["approvals"]:
        if (
            approval["kind"] == connection.identity_kind
            and approval["name"] == connection.name
            and approval["provider"] == connection.provider
            and hmac.compare_digest(
                approval["address"], _keyed("approval-address", connection.address)
            )
        ):
            return str(approval["id"])
    local = settings["local_ollama"]
    if local["enabled"] and is_local_ollama(
        connection.provider, connection.address, route
    ):
        return str(local["id"])
    return None


def approval_id(
    identity_kind: str, name: str, route: str, settings: Dict[str, Any]
) -> Optional[str]:
    """``approval_for`` for a connection given by name, from one registry reading."""
    try:
        connection = current(identity_kind, name)
    except GatewayError:
        return None
    return approval_for(connection, settings, route)


def list_approved(settings: Dict[str, Any]) -> List[Dict[str, str]]:
    """What a caller may ask for: each approved connection and its kind."""
    registry = get_registry()  # one reading for the whole listing
    candidates: List[Tuple[str, str]] = [("alias", a) for a in registry.aliases()]
    candidates += [("endpoint", e["name"]) for e in registry.describe_endpoints()]
    candidates += [
        ("provider", a["name"])
        for a in settings["approvals"]
        if a["kind"] == "provider"
    ]
    listed: List[Dict[str, str]] = []
    for identity_kind, name in candidates:
        try:
            connection = current(identity_kind, name, registry)
        except GatewayError:
            continue  # not usable through the gateway at all
        if approval_for(connection, settings) is not None:
            listed.append(
                {"name": name, "type": identity_kind, "kind": connection.kind}
            )
    return listed
