"""Provider profiles: the per-provider facts the gateway's adapters share
(spec 022, slice 3).

Not a second registry and not a capability database. Connections, aliases and
credentials still come from the existing resolver and ``models.yaml``; this table
holds only what the gateway's own wire translation needs to know about a dialect:
where the completions path is, which environment variable carries the key, which
settings the dialect applies, what its reasoning continuation is called and shaped
like, which error signals mean a context overflow, and any field the gateway sends
on every request.

The key variables are the names Foundry already documents (``models.yaml``
``providers.*.credential_env`` and ``.env.example``). A test reads the shipped
files and fails if a profile differs. ``NVIDIA_API_KEY`` is deliberately the one
name for NVIDIA NIM (see the slice 3 specification, owner decision 2026-12-10).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Tuple

TEXT = "text"  # a continuation value that is one piece of text
OBJECTS = "objects"  # a continuation value that is a list of opaque JSON objects


@dataclass(frozen=True)
class Profile:
    provider: str
    key_variable: str
    # The completions path appended to the connection's address.
    path: str = "/chat/completions"
    # Settings the dialect applies as request fields.
    applied_settings: Tuple[str, ...] = ("temperature", "top_p", "seed")
    # Where the provider's reasoning state travels, and its shape.
    continuation_key: str = "reasoning_content"
    continuation_shape: str = TEXT
    # A 400 is an overflow only on these signals.
    overflow_codes: Tuple[str, ...] = ("context_length_exceeded",)
    overflow_phrases: Tuple[str, ...] = (
        "maximum context length",
        "context_length_exceeded",
    )
    # Fields the gateway sends on every request and a caller cannot change.
    fixed_body: Mapping[str, Any] = MappingProxyType({})
    # A key is required at the provider's default hosted address. An address set in
    # the registry may be self-hosted and carry none, as the OpenAI route allows.
    key_required_at_default: bool = True


OPENAI = Profile(provider="openai", key_variable="OPENAI_API_KEY")

NVIDIA_NIM = Profile(provider="nvidia_nim", key_variable="NVIDIA_API_KEY")

GROQ = Profile(
    provider="groq",
    key_variable="GROQ_API_KEY",
    continuation_key="reasoning",
)

# One request from the gateway, and no fallback inside OpenRouter's routing:
# the parameters a caller asked for must be honoured by the provider chosen, and
# no other provider may be tried. A caller cannot override these.
OPENROUTER = Profile(
    provider="openrouter",
    key_variable="OPENROUTER_API_KEY",
    continuation_key="reasoning_details",
    continuation_shape=OBJECTS,
    fixed_body=MappingProxyType(
        {"provider": {"require_parameters": True, "allow_fallbacks": False}}
    ),
)

PROFILES: Mapping[str, Profile] = MappingProxyType(
    {p.provider: p for p in (OPENAI, NVIDIA_NIM, GROQ, OPENROUTER)}
)

# Anthropic is not an OpenAI-compatible dialect and has its own adapter, but its
# key variable and continuation belong to the same tables.
ANTHROPIC_KEY_VARIABLE = "ANTHROPIC_API_KEY"
ANTHROPIC_CONTINUATION_KEY = "thinking_blocks"
# Native Ollama has no key variable: the environment is never consulted (D2). Its
# continuation is the native `thinking` field, as text.
OLLAMA_CONTINUATION_KEY = "thinking"

KEY_VARIABLES: Mapping[str, str] = MappingProxyType(
    {
        **{name: p.key_variable for name, p in PROFILES.items()},
        "anthropic": ANTHROPIC_KEY_VARIABLE,
    }
)

# Provider -> (key, shape) of `foundry.continuation`. A provider with no adapter
# keeps the OpenAI-compatible default so that its refusal, at the adapter, is the
# same as before.
CONTINUATIONS: Mapping[str, Tuple[str, str]] = MappingProxyType(
    {
        **{
            name: (p.continuation_key, p.continuation_shape)
            for name, p in PROFILES.items()
        },
        "anthropic": (ANTHROPIC_CONTINUATION_KEY, OBJECTS),
        "ollama": (OLLAMA_CONTINUATION_KEY, TEXT),
    }
)
DEFAULT_CONTINUATION: Tuple[str, str] = (OPENAI.continuation_key, TEXT)


def continuation_of(provider: str) -> Tuple[str, str]:
    """The continuation key and shape of a pinned provider."""
    return CONTINUATIONS.get(provider, DEFAULT_CONTINUATION)
