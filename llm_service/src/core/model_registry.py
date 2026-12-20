# llm_service/src/core/model_registry.py
"""
Model registry (WP-M1): friendly aliases -> LiteLLM model strings.

The registry lives in models.yaml (path via MODELS_CONFIG_PATH), not in
code, so the model menu — including additional inference endpoints with
their own api_base (e.g. a remote Ollama box) — changes without an
application deploy. An alias value is either a plain LiteLLM string:

    fast: anthropic/claude-haiku-4-5

or a mapping for endpoint-specific routing:

    local-big:
      model: ollama/llama3:70b
      api_base: http://gpu-box.tailnet:11434
      timeout: 300

Named endpoints (issue #43) let a user route an arbitrary model to a
specific inference host — "pick tailscaleollamalinux and whatever model
is available there" — without pre-registering every model:

    endpoints:
      tailscaleollamalinux:
        provider: ollama
        api_base: http://remote-ollama.example.invalid:11434
        timeout: 300

makes `model=tailscaleollamalinux/Qwen3:8b` resolve to
`ollama/Qwen3:8b` at that api_base. Endpoint names also work as keys in
`fallbacks`, so an endpoint can degrade to an alias when unreachable.

Every string value in models.yaml supports `${VAR}` / `${VAR:default}`
environment interpolation, so machine-specific addresses stay
overridable without editing committed config.

Resolution order for an incoming request:
alias -> endpoint-prefixed (`<endpoint>/<model>`) -> raw LiteLLM string
(contains "/") -> legacy (provider, model) pair -> error listing valid
aliases. The `default` alias, when absent from the yaml, derives from
OLLAMA_MODEL to preserve pre-LiteLLM behavior.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import yaml

from src.core.rag_capacity import OllamaProfile
from src.core import model_policy, provider_capture
from src.core.config import LLM_TIMEOUT, OLLAMA_BASE_URL, OLLAMA_MODEL

logger = logging.getLogger(__name__)

DEFAULT_ALIAS = "default"

# ${VAR} or ${VAR:default} — the default may itself contain colons
# (model tags like phi4-mini:latest, URLs like http://host:11434).
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::([^}]*))?\}")


def _interpolate_env(value: Any) -> Any:
    """Recursively substitute ${VAR}/${VAR:default} in string values."""
    if isinstance(value, str):
        return _ENV_PATTERN.sub(
            lambda m: os.getenv(m.group(1), m.group(2) or ""), value
        )
    if isinstance(value, dict):
        return {k: _interpolate_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_interpolate_env(v) for v in value]
    return value


def _declares_unset_key(entry: Dict[str, Any]) -> bool:
    """True when an entry has an ``api_key`` field that interpolated to
    empty (its ``${VAR}`` was unset)."""
    return "api_key" in entry and not entry["api_key"]


def _entry_secrets(entries: List[Dict[str, Any]]) -> List[str]:
    values: List[str] = []
    for entry in entries:
        if entry.get("api_key"):
            values.append(str(entry["api_key"]))
        headers = entry.get("extra_headers")
        if isinstance(headers, dict):
            values.extend(str(v) for v in headers.values() if v)
        password = urlsplit(str(entry.get("api_base") or "")).password
        if password:
            values.append(password)
    return values


class UnknownModelAliasError(ValueError):
    """Raised when `model` is neither an alias nor a raw LiteLLM string."""

    def __init__(self, requested: str, valid_aliases: List[str]):
        self.requested = requested
        self.valid_aliases = valid_aliases
        super().__init__(
            f"Unknown model alias '{requested}'. "
            f"Valid aliases: {', '.join(valid_aliases)}. "
            "Raw LiteLLM strings (provider/model) also pass through."
        )


@dataclass(frozen=True)
class ResolvedModel:
    alias: Optional[str]
    model: str
    api_base: Optional[str]
    timeout: float
    # Issue #488: per-endpoint credentials. Never part of repr/eq so a
    # logged or compared ResolvedModel cannot leak or be keyed by a secret.
    api_key: Optional[str] = field(default=None, repr=False, compare=False)
    extra_headers: Optional[Dict[str, str]] = field(
        default=None, repr=False, compare=False
    )
    # Spec 022 (FR-005): names of headers in `extra_headers` that carry a
    # credential, so the inference gateway lets only those rotate. Descriptive
    # only: nothing in /generate reads it.
    credential_headers: Optional[Tuple[str, ...]] = field(
        default=None, repr=False, compare=False
    )


def _parse_providers(raw: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {
        name: dict(value)
        for name, value in raw.items()
        if isinstance(value, dict) and value.get("catalog_url")
    }


def _apply_policy(
    aliases: Dict[str, Dict[str, Any]], policy: Optional[Dict[str, Any]]
) -> set[str]:
    """WP-M7: overlay runtime policy overrides onto the yaml-derived
    aliases (mutates `aliases` in place). Returns the set of overridden
    slot names. Only `model` is overridden; an existing alias's
    timeout/fallback config from the yaml is preserved. A slot naming an
    alias absent from the yaml becomes a brand-new alias."""
    overridden: set[str] = set()
    for slot, entry in ((policy or {}).get("slots") or {}).items():
        model = entry.get("model") if isinstance(entry, dict) else None
        if not model:
            continue
        aliases[slot] = {**aliases.get(slot, {}), "model": model}
        overridden.add(slot)
    return overridden


class ModelRegistry:
    def _load_saved_connection(self) -> None:
        # A configured endpoint always wins. Never attach the saved key
        # to an address supplied by a model file or a browser.
        if "near" not in self._endpoints:
            from src.gateway.near_setup import saved_endpoint

            saved = saved_endpoint()
            if saved:
                self._endpoints["near"] = saved

    def __init__(
        self, config: Dict[str, Any], policy: Optional[Dict[str, Any]] = None
    ):
        config = _interpolate_env(config)
        profiles = [OllamaProfile.model_validate(p)
                    for p in config.get("rag_capacity_profiles", [])]
        self.rag_capacity_profiles = {(p.model, p.api_base): p for p in profiles
                                      if p.model.startswith("ollama/")}
        raw_models = config.get("models") or {}
        self._aliases: Dict[str, Dict[str, Any]] = {}
        for alias, value in raw_models.items():
            if isinstance(value, str):
                entry: Dict[str, Any] = {"model": value}
            elif isinstance(value, dict) and "model" in value:
                entry = dict(value)
            else:
                continue
            # Machine-specific entries declare api_base via env
            # interpolation with an empty default; when the env var is
            # unset the entry vanishes, keeping the committed yaml
            # universal (issue #43 — the Tailscale box is one user's
            # setup, not the repo's).
            if entry.get("api_base") == "":
                continue
            # Issue #488: an entry that declares an api_key whose variable
            # is unset does not exist either (else the provider's global
            # env key would be sent to the wrong service).
            if _declares_unset_key(entry):
                continue
            self._aliases[alias] = entry

        # LLM_DEFAULT_ALIAS promotes an existing alias to the default
        # route (e.g. remote on the machine that has the tailnet box);
        # unset or unknown -> the plain default below.
        promoted = os.getenv("LLM_DEFAULT_ALIAS")
        if promoted and promoted in self._aliases:
            self._aliases[DEFAULT_ALIAS] = dict(self._aliases[promoted])
        if DEFAULT_ALIAS not in self._aliases:
            self._aliases[DEFAULT_ALIAS] = {"model": f"ollama/{OLLAMA_MODEL}"}

        # issue #43: named inference endpoints for arbitrary-model routing
        self._endpoints: Dict[str, Dict[str, Any]] = {}
        for name, value in (config.get("endpoints") or {}).items():
            if (
                isinstance(value, dict)
                and value.get("api_base")
                and not _declares_unset_key(value)
            ):
                self._endpoints[name] = dict(value)

        self._load_saved_connection()

        # Issue #488: endpoint/alias credentials must never reach a capture
        # record, whatever their variable names are.
        provider_capture.register_secrets(
            _entry_secrets(
                list(self._endpoints.values()) + list(self._aliases.values())
            )
        )

        # WP-M6: provider families eligible for dynamic catalog discovery
        # (model_catalog.py). Purely descriptive -- never consulted by
        # resolve()/fallback_chain().
        self._providers = _parse_providers(config.get("providers") or {})

        self.fallbacks: Dict[str, List[str]] = config.get("fallbacks") or {}
        self._timeouts: Dict[str, Any] = config.get("timeouts") or {}

        # WP-M7: runtime-persisted policy overrides (model_policy.py) --
        # applied last so they win over the committed yaml.
        self.policy_overridden_slots = _apply_policy(self._aliases, policy)

    # ------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------

    def aliases(self) -> List[str]:
        return sorted(self._aliases)

    def has_alias(self, name: str) -> bool:
        return name in self._aliases

    def describe(self) -> List[Dict[str, Any]]:
        """Alias menu for GET /v1/models (WP-M5 + WP-M7)."""
        return [
            {
                "alias": alias,
                "model": self._aliases[alias]["model"],
                "is_default": alias == DEFAULT_ALIAS,
                "overridden_by_policy": alias in self.policy_overridden_slots,
            }
            for alias in self.aliases()
        ]

    def describe_endpoints(self) -> List[Dict[str, Any]]:
        """Named endpoints for GET /v1/models (issue #43). The caller
        may enrich each entry with live model listings."""
        return [
            {
                "name": name,
                "provider": entry.get("provider", "ollama"),
                "api_base": entry["api_base"],
                # Issue #488: whether a credential is configured, never its value.
                "api_key_configured": bool(entry.get("api_key")),
            }
            for name, entry in sorted(self._endpoints.items())
        ]

    def endpoint_auth_headers(self, name: str) -> Dict[str, str]:
        """Headers for a catalogue request to this endpoint (issue #490).
        Internal: never part of any listing or response."""
        entry = self._endpoints.get(name) or {}
        headers = {
            str(k): str(v) for k, v in (entry.get("extra_headers") or {}).items()
        }
        if entry.get("api_key"):
            headers["Authorization"] = f"Bearer {entry['api_key']}"
        return headers

    def describe_providers(self) -> List[Dict[str, Any]]:
        """Provider families eligible for catalog discovery (WP-M6), for
        the caller to enrich with a live/cached catalog fetch."""
        return [
            {
                "name": name,
                "credential_env": entry.get("credential_env"),
                "catalog_url": entry.get("catalog_url"),
            }
            for name, entry in sorted(self._providers.items())
        ]

    def fallback_chain(self, primary: ResolvedModel) -> List[ResolvedModel]:
        """WP-M2: the ordered attempt chain for a resolved model —
        the primary first, then its configured fallback aliases.
        Unknown fallback aliases are skipped; duplicates collapse.
        Non-alias resolutions (raw strings, legacy pairs) have no
        fallbacks."""
        chain = [primary]
        seen = {primary.model}
        if primary.alias:
            for fallback_alias in self.fallbacks.get(primary.alias, []):
                if fallback_alias not in self._aliases:
                    continue
                candidate = self._from_alias(fallback_alias)
                if candidate.model in seen:
                    continue
                seen.add(candidate.model)
                chain.append(candidate)
        return chain

    def resolve(
        self, provider: Optional[str], model: Optional[str]
    ) -> ResolvedModel:
        if model is None:
            if provider is None:
                return self._from_alias(DEFAULT_ALIAS)
            if provider == "ollama":
                return self._finalize(None, f"ollama/{OLLAMA_MODEL}", {})
            raise ValueError(
                f"Unsupported LLM provider without an explicit model: "
                f"{provider}"
            )

        if model in self._aliases:
            return self._from_alias(model)

        if "/" in model:
            prefix, remainder = model.split("/", 1)
            if prefix in self._endpoints and remainder:
                # issue #43: `<endpoint>/<any model>` routes the model to
                # that endpoint's api_base — the user picks whatever they
                # believe is available there. The endpoint name doubles
                # as the alias so fallbacks/timeouts keyed by it apply.
                entry = self._endpoints[prefix]
                litellm_provider = entry.get("provider", "ollama")
                return self._finalize(
                    prefix, f"{litellm_provider}/{remainder}", entry
                )
            # raw LiteLLM string passes through verbatim
            return self._finalize(None, model, {})

        if provider:
            # legacy (provider, model) pair -> "provider/model"
            return self._finalize(None, f"{provider}/{model}", {})

        raise UnknownModelAliasError(model, self.aliases())

    # ------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------

    def _from_alias(self, alias: str) -> ResolvedModel:
        entry = self._aliases[alias]
        return self._finalize(alias, entry["model"], entry)

    def _finalize(
        self, alias: Optional[str], model: str, entry: Dict[str, Any]
    ) -> ResolvedModel:
        api_base = entry.get("api_base")
        if api_base is None and model.startswith("ollama/"):
            api_base = OLLAMA_BASE_URL

        timeout = entry.get("timeout")
        if timeout is None and alias is not None:
            timeout = self._timeouts.get(alias)
        if timeout is None:
            timeout = self._timeouts.get("default", LLM_TIMEOUT)

        raw_headers = entry.get("extra_headers")
        extra_headers = (
            {str(k): str(v) for k, v in raw_headers.items()}
            if isinstance(raw_headers, dict) and raw_headers
            else None
        )
        raw_credential_headers = entry.get("credential_headers")
        credential_headers = (
            tuple(str(name) for name in raw_credential_headers)
            if isinstance(raw_credential_headers, list) and raw_credential_headers
            else None
        )
        return ResolvedModel(
            alias=alias,
            model=model,
            api_base=api_base,
            timeout=float(timeout),
            api_key=entry.get("api_key") or None,
            extra_headers=extra_headers,
            credential_headers=credential_headers,
        )


_registry: Optional[ModelRegistry] = None


def _config_path() -> Path:
    configured = os.getenv("MODELS_CONFIG_PATH")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "models.yaml"


def get_registry() -> ModelRegistry:
    global _registry
    if _registry is None:
        path = _config_path()
        config: Dict[str, Any] = {}
        if path.is_file():
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                config = loaded

        # WP-M7: a corrupt/unreadable policy file must not crash the
        # service -- degrade to yaml-only aliases, same philosophy as
        # cost_usd/catalog-fetch degradation elsewhere in llm_service.
        try:
            policy = model_policy.load_policy()
        except model_policy.ModelPolicyError as e:
            logger.warning("Model policy file unreadable, ignoring: %s", e)
            policy = None

        _registry = ModelRegistry(config, policy)
    return _registry


def reset_registry() -> None:
    """WP-M7 runtime policy refresh: persist a policy change -> call this
    -> the registry singleton is invalidated -> the next get_registry()
    call lazily rebuilds it from models.yaml + the current policy file.
    Nothing is pushed or reloaded eagerly; also usable as a plain testing
    hook to force a rebuild between tests."""
    global _registry
    _registry = None
