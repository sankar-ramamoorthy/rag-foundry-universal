"""Per-request generation settings (issue #489, spec 021 R2).

An allowlist, not a pass-through. Every field a caller sets is either mapped
onto the provider request or rejected with its name and the reason; nothing
is silently dropped, and global parameter dropping is never enabled.
Administrative ceilings come from configuration, never from the request.
Support is declared per connection kind because LiteLLM and providers differ,
and whether one particular model honors an option cannot be known in
advance: the provider's own answer is reported, not hidden.
"""
from __future__ import annotations

import os
from typing import Annotated, Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.core.model_registry import ResolvedModel
from src.core.rag_capacity import RagCapacity

Kind = Literal["ollama", "openai_compatible", "native"]
Reasoning = Literal["default", "off", "on", "low", "medium", "high"]

_DEFAULT_MAX_OUTPUT_TOKENS = 8192
_DEFAULT_MAX_TIMEOUT_SECONDS = 600
_DEFAULT_MAX_NUM_CTX = 32768


class SettingsError(ValueError):
    """A setting cannot be applied. Maps to a 422 naming the field."""

    def __init__(self, field: str, reason: str):
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


class GenerationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: Optional[float] = Field(default=None, ge=0, le=2)
    top_p: Optional[float] = Field(default=None, gt=0, le=1)
    max_tokens: Optional[int] = Field(default=None, ge=1)
    seed: Optional[int] = None
    stop: Optional[
        Annotated[
            list[Annotated[str, StringConstraints(min_length=1, max_length=64)]],
            Field(max_length=4),
        ]
    ] = None
    timeout_seconds: Optional[float] = Field(default=None, gt=0)
    num_ctx: Optional[int] = Field(default=None, ge=1)
    reasoning: Optional[Reasoning] = None
    allow_fallback: bool = True

    def explicit(self) -> Dict[str, Any]:
        """Only what the caller set, for the effective record."""
        return {
            name: getattr(self, name)
            for name in self.model_fields_set
            if getattr(self, name) is not None
        }


def _ceiling(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def ceilings() -> Dict[str, int]:
    """The administrative ceilings in force, for the product contract."""
    return {
        "max_tokens": _ceiling(
            "LLM_SETTINGS_MAX_OUTPUT_TOKENS", _DEFAULT_MAX_OUTPUT_TOKENS
        ),
        "timeout_seconds": _ceiling(
            "LLM_SETTINGS_MAX_TIMEOUT_SECONDS", _DEFAULT_MAX_TIMEOUT_SECONDS
        ),
        "num_ctx": _ceiling("LLM_SETTINGS_MAX_NUM_CTX", _DEFAULT_MAX_NUM_CTX),
    }


_COMMON = [
    "temperature",
    "top_p",
    "max_tokens",
    "seed",
    "stop",
    "timeout_seconds",
    "allow_fallback",
]


def support_matrix() -> Dict[str, Any]:
    """What each kind accepts. Mirrors validate_for; a test keeps them equal."""
    levels = ["default", "low", "medium", "high"]
    return {
        "ollama": {
            "supported": _COMMON + ["num_ctx", "reasoning"],
            "reasoning": ["default", "off", "on", "low", "medium", "high"],
        },
        "openai_compatible": {
            "supported": _COMMON + ["reasoning"],
            "reasoning": levels,
        },
        "native": {"supported": _COMMON + ["reasoning"], "reasoning": levels},
    }


def kind_for(provider: str, api_base: Optional[str]) -> Kind:
    """Kind of an endpoint declared with a LiteLLM provider prefix."""
    return kind_of(
        ResolvedModel(alias=None, model=f"{provider}/x", api_base=api_base, timeout=1)
    )


def kind_of(resolved: ResolvedModel) -> Kind:
    model = resolved.model
    if model.startswith(("ollama/", "ollama_chat/")):
        return "ollama"
    if model.startswith("openai/") and resolved.api_base:
        return "openai_compatible"
    return "native"


def validate_for(
    settings: GenerationSettings,
    candidate: ResolvedModel,
    capacity: Optional[RagCapacity],
) -> None:
    """Raise SettingsError before any provider call if this candidate cannot
    honor the settings."""
    kind = kind_of(candidate)

    max_tokens_ceiling = _ceiling(
        "LLM_SETTINGS_MAX_OUTPUT_TOKENS", _DEFAULT_MAX_OUTPUT_TOKENS
    )
    if settings.max_tokens is not None and settings.max_tokens > max_tokens_ceiling:
        raise SettingsError(
            "max_tokens", f"exceeds the administrative ceiling of {max_tokens_ceiling}"
        )
    timeout_ceiling = _ceiling(
        "LLM_SETTINGS_MAX_TIMEOUT_SECONDS", _DEFAULT_MAX_TIMEOUT_SECONDS
    )
    if (
        settings.timeout_seconds is not None
        and settings.timeout_seconds > timeout_ceiling
    ):
        raise SettingsError(
            "timeout_seconds",
            f"exceeds the administrative ceiling of {timeout_ceiling} seconds",
        )

    if settings.num_ctx is not None:
        if kind != "ollama":
            raise SettingsError(
                "num_ctx", f"is only supported for Ollama endpoints, not {kind}"
            )
        ctx_ceiling = _ceiling("LLM_SETTINGS_MAX_NUM_CTX", _DEFAULT_MAX_NUM_CTX)
        if settings.num_ctx > ctx_ceiling:
            raise SettingsError(
                "num_ctx", f"exceeds the administrative ceiling of {ctx_ceiling}"
            )

    if settings.reasoning in ("off", "on") and kind != "ollama":
        raise SettingsError(
            "reasoning",
            f"'{settings.reasoning}' is only supported for Ollama endpoints; "
            f"use low, medium or high for {kind} endpoints",
        )

    if capacity is not None:
        # Evidence capacity admission owns the window and the output reserve
        # (spec 010, #386); a setting cannot widen what it verified.
        if settings.num_ctx is not None:
            raise SettingsError(
                "num_ctx",
                "is governed by evidence capacity admission for this request",
            )
        if (
            settings.max_tokens is not None
            and settings.max_tokens > capacity.output_reserve_tokens
        ):
            raise SettingsError(
                "max_tokens",
                "exceeds the output reserve verified by evidence capacity "
                f"admission ({capacity.output_reserve_tokens})",
            )


def provider_kwargs(
    settings: GenerationSettings, candidate: ResolvedModel
) -> Dict[str, Any]:
    """LiteLLM keyword arguments for the explicitly set fields only."""
    kind = kind_of(candidate)
    sent: Dict[str, Any] = {}
    for field in ("temperature", "top_p", "max_tokens", "seed"):
        value = getattr(settings, field)
        if value is not None:
            sent[field] = value
    if settings.stop is not None:
        sent["stop"] = list(settings.stop)
    if settings.timeout_seconds is not None:
        sent["timeout"] = settings.timeout_seconds
    if settings.num_ctx is not None:
        sent["num_ctx"] = settings.num_ctx

    reasoning = settings.reasoning
    if reasoning is not None and reasoning != "default":
        if kind == "ollama":
            # `reasoning_effort` would collapse the level to a boolean.
            sent["think"] = {"off": False, "on": True}.get(reasoning, reasoning)
        elif kind == "openai_compatible":
            # LiteLLM refuses reasoning_effort for models it does not know,
            # which would block every custom model on a compatible endpoint.
            sent["extra_body"] = {"reasoning_effort": reasoning}
        else:
            sent["reasoning_effort"] = reasoning
    return sent


def native_ollama_parts(
    settings: GenerationSettings,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """The same settings for the native ``/api/generate`` evidence path:
    (options, top-level fields)."""
    options: Dict[str, Any] = {}
    top: Dict[str, Any] = {}
    for field in ("temperature", "top_p", "seed"):
        value = getattr(settings, field)
        if value is not None:
            options[field] = value
    if settings.stop is not None:
        options["stop"] = list(settings.stop)
    if settings.max_tokens is not None:
        options["num_predict"] = settings.max_tokens
    if settings.reasoning is not None and settings.reasoning != "default":
        top["think"] = {"off": False, "on": True}.get(
            settings.reasoning, settings.reasoning
        )
    return options, top
