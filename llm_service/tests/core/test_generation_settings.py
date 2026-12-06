# llm_service/tests/core/test_generation_settings.py
"""
Issue #489 (spec 021, R2): the allowlisted per-request settings.

Every setting is either applied to the provider request or rejected with
the field and the reason. Nothing is silently dropped.
"""
import pytest
from pydantic import ValidationError

from src.core.generation_settings import (
    GenerationSettings,
    SettingsError,
    kind_of,
    provider_kwargs,
    validate_for,
)
from src.core.model_registry import ResolvedModel
from src.core.rag_capacity import RagCapacity


def _resolved(model, api_base=None, alias=None):
    return ResolvedModel(alias=alias, model=model, api_base=api_base, timeout=60.0)


OLLAMA = _resolved("ollama/qwen3:4b", "http://ollama.example.invalid:11434")
COMPAT = _resolved("openai/some-model", "https://compat.example.invalid/v1")
NATIVE = _resolved("openrouter/some/model")


# --------------------------------------------------------------- the schema


def test_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        GenerationSettings.model_validate({"temprature": 0.2})


@pytest.mark.parametrize(
    "payload",
    [
        {"temperature": -0.1},
        {"temperature": 2.1},
        {"top_p": 0},
        {"top_p": 1.1},
        {"max_tokens": 0},
        {"stop": ["a", "b", "c", "d", "e"]},
        {"stop": ["x" * 65]},
        {"stop": [""]},
        {"timeout_seconds": 0},
        {"reasoning": "extreme"},
    ],
)
def test_out_of_range_values_are_rejected(payload):
    with pytest.raises(ValidationError):
        GenerationSettings.model_validate(payload)


def test_empty_settings_means_nothing_explicit():
    assert GenerationSettings().explicit() == {}


# ------------------------------------------------------------------- kinds


def test_kind_follows_the_route():
    assert kind_of(OLLAMA) == "ollama"
    assert kind_of(_resolved("ollama_chat/m", "http://h")) == "ollama"
    assert kind_of(COMPAT) == "openai_compatible"
    assert kind_of(NATIVE) == "native"
    # bare openai provider with no custom api_base is the provider itself
    assert kind_of(_resolved("openai/gpt-4o")) == "native"


# ------------------------------------------------------------ per-kind rules


def test_num_ctx_is_ollama_only():
    settings = GenerationSettings(num_ctx=8192)
    validate_for(settings, OLLAMA, None)
    for candidate in (COMPAT, NATIVE):
        with pytest.raises(SettingsError) as exc:
            validate_for(settings, candidate, None)
        assert exc.value.field == "num_ctx"


@pytest.mark.parametrize("value", ["off", "on"])
def test_reasoning_switch_is_ollama_only(value):
    settings = GenerationSettings(reasoning=value)
    validate_for(settings, OLLAMA, None)
    for candidate in (COMPAT, NATIVE):
        with pytest.raises(SettingsError) as exc:
            validate_for(settings, candidate, None)
        assert exc.value.field == "reasoning"


@pytest.mark.parametrize("value", ["low", "medium", "high", "default"])
def test_reasoning_levels_are_accepted_everywhere(value):
    settings = GenerationSettings(reasoning=value)
    for candidate in (OLLAMA, COMPAT, NATIVE):
        validate_for(settings, candidate, None)


# ------------------------------------------------------- administrative bounds


def test_ceilings_come_from_configuration_not_the_request(monkeypatch):
    monkeypatch.setenv("LLM_SETTINGS_MAX_OUTPUT_TOKENS", "100")
    monkeypatch.setenv("LLM_SETTINGS_MAX_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("LLM_SETTINGS_MAX_NUM_CTX", "4096")
    for payload, field in (
        ({"max_tokens": 101}, "max_tokens"),
        ({"timeout_seconds": 31}, "timeout_seconds"),
        ({"num_ctx": 4097}, "num_ctx"),
    ):
        with pytest.raises(SettingsError) as exc:
            validate_for(GenerationSettings(**payload), OLLAMA, None)
        assert exc.value.field == field
    validate_for(
        GenerationSettings(max_tokens=100, timeout_seconds=30, num_ctx=4096),
        OLLAMA,
        None,
    )


# ------------------------------------------- interaction with evidence capacity


def test_capacity_admission_owns_the_window_and_the_output_reserve():
    capacity = RagCapacity(enlarged=True, output_reserve_tokens=512)
    with pytest.raises(SettingsError) as exc:
        validate_for(GenerationSettings(num_ctx=8192), OLLAMA, capacity)
    assert exc.value.field == "num_ctx"
    assert "capacity" in exc.value.reason
    with pytest.raises(SettingsError) as exc:
        validate_for(GenerationSettings(max_tokens=513), OLLAMA, capacity)
    assert exc.value.field == "max_tokens"
    # lower than the reserve is safe and allowed
    validate_for(GenerationSettings(max_tokens=512), OLLAMA, capacity)
    validate_for(GenerationSettings(max_tokens=64), OLLAMA, capacity)


# --------------------------------------------------------------------- mapping


def test_only_explicit_fields_are_sent():
    assert provider_kwargs(GenerationSettings(), OLLAMA) == {}
    sent = provider_kwargs(
        GenerationSettings(
            temperature=0.1,
            top_p=0.9,
            max_tokens=50,
            seed=7,
            stop=["END"],
            timeout_seconds=30,
        ),
        COMPAT,
    )
    assert sent == {
        "temperature": 0.1,
        "top_p": 0.9,
        "max_tokens": 50,
        "seed": 7,
        "stop": ["END"],
        "timeout": 30,
    }


def test_ollama_reasoning_maps_to_think_with_levels_preserved():
    cases = {"off": False, "on": True, "low": "low", "high": "high"}
    for value, expected in cases.items():
        sent = provider_kwargs(GenerationSettings(reasoning=value), OLLAMA)
        assert sent == {"think": expected}
    assert provider_kwargs(GenerationSettings(reasoning="default"), OLLAMA) == {}
    assert provider_kwargs(GenerationSettings(num_ctx=4096), OLLAMA) == {
        "num_ctx": 4096
    }


def test_openai_compatible_reasoning_goes_in_the_body_unvalidated():
    """LiteLLM refuses `reasoning_effort` for models it does not know, which
    would make every custom model on a compatible endpoint unusable."""
    sent = provider_kwargs(GenerationSettings(reasoning="low"), COMPAT)
    assert sent == {"extra_body": {"reasoning_effort": "low"}}


def test_native_reasoning_uses_litellms_own_mapping():
    sent = provider_kwargs(GenerationSettings(reasoning="medium"), NATIVE)
    assert sent == {"reasoning_effort": "medium"}
