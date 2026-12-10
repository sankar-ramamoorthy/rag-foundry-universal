"""Provider profiles, adapter dispatch and the routing API version (spec 022,
slice 3, task S3-1; criteria 3 and 17).

The infrastructure the four new routes share: a table of per-provider facts, the
dispatch that picks an adapter from the pinned provider, continuation values that
may be opaque JSON per route key, and an API version that enters the routing
fingerprint only when a route has one.
"""

import hashlib
import hmac
import json
from pathlib import Path

import pytest
import yaml

from src.gateway import completions, connections, credentials, openai_route, profiles
from src.gateway.errors import GatewayError
from tests.gateway.conftest import CONFIG, use_registry

ROOT = Path(__file__).resolve().parents[3]
MODELS_YAML = ROOT / "llm_service" / "models.yaml"
ENV_EXAMPLE = ROOT / ".env.example"


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


# ------------------------------------------------------------ the profile table


def test_the_profile_table_covers_the_openai_compatible_routes():
    assert set(profiles.PROFILES) == {"openai", "nvidia_nim", "groq", "openrouter"}
    for name, profile in profiles.PROFILES.items():
        assert profile.provider == name


def test_profile_key_variables_equal_the_shipped_registry():
    shipped = yaml.safe_load(MODELS_YAML.read_text(encoding="utf-8"))["providers"]

    for provider in ("nvidia_nim", "groq", "openrouter"):
        assert (
            profiles.PROFILES[provider].key_variable
            == (shipped[provider]["credential_env"])
        )


def test_the_nvidia_route_uses_the_foundry_name_and_no_second_name():
    profile = profiles.PROFILES["nvidia_nim"]

    assert profile.key_variable == "NVIDIA_API_KEY"
    assert "NVIDIA_NIM_API_KEY" not in (
        profile.key_variable,
        *profiles.KEY_VARIABLES.values(),
    )


def test_every_key_variable_is_documented_in_env_example():
    documented = ENV_EXAMPLE.read_text(encoding="utf-8")

    for provider, variable in profiles.KEY_VARIABLES.items():
        assert f"{variable}=" in documented, provider


def test_key_variables_cover_every_hosted_route_and_openai():
    assert profiles.KEY_VARIABLES == {
        "openai": "OPENAI_API_KEY",
        "nvidia_nim": "NVIDIA_API_KEY",
        "groq": "GROQ_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }


def test_the_openai_route_reads_its_constants_from_its_profile():
    profile = profiles.PROFILES["openai"]

    assert openai_route.PROVIDER == profile.provider
    assert openai_route.KEY_VARIABLE == profile.key_variable == "OPENAI_API_KEY"
    assert openai_route.COMPLETIONS_PATH == profile.path == "/chat/completions"
    assert openai_route.APPLIED_SETTINGS == profile.applied_settings
    assert openai_route.OVERFLOW_CODES == profile.overflow_codes
    assert openai_route.OVERFLOW_PHRASES == profile.overflow_phrases


def test_only_openrouter_adds_a_fixed_body_field():
    fixed = {n: p.fixed_body for n, p in profiles.PROFILES.items()}

    assert fixed["openai"] == {} and fixed["groq"] == {} and fixed["nvidia_nim"] == {}
    assert fixed["openrouter"] == {
        "provider": {"require_parameters": True, "allow_fallbacks": False}
    }


def test_a_profile_cannot_be_changed_at_run_time():
    profile = profiles.PROFILES["openrouter"]

    with pytest.raises(TypeError):
        profile.fixed_body["models"] = ["x"]  # type: ignore[index]
    with pytest.raises(Exception):  # frozen dataclass
        profile.key_variable = "OTHER"  # type: ignore[misc]


# ------------------------------------------------------------------- dispatch


def test_the_adapter_follows_the_pinned_provider():
    adapter = completions.adapter_for("openai")

    assert adapter.build is openai_route.build
    assert adapter.interpret is openai_route.interpret


@pytest.mark.parametrize("provider", ["ollama", "bedrock", "", "OPENAI"])
def test_a_provider_without_an_adapter_is_refused_before_anything_is_sent(provider):
    with pytest.raises(GatewayError) as caught:
        completions.adapter_for(provider)

    assert caught.value.code == "unsupported_provider"
    assert caught.value.provider_attempt == "not_sent"
    assert provider not in caught.value.message or provider == ""


def test_the_completion_route_dispatches_on_the_pinned_provider(served, monkeypatch):
    seen = []
    real = completions.ADAPTERS["openai"]

    def build(verified, request):
        seen.append(verified.claims.provider)
        return real.build(verified, request)

    monkeypatch.setitem(
        completions.ADAPTERS,
        "openai",
        completions.Adapter(build=build, interpret=real.interpret),
    )

    response = served.call()

    assert response.status_code == 200, response.text
    assert seen == ["openai"]
    assert len(served.provider.requests) == 1


# ------------------------------------------------------- the routing API version


def legacy_fingerprint(inputs: connections.RoutingInputs) -> str:
    """The fingerprint exactly as slices 1 and 2 computed it."""
    headers = sorted(
        (h.lower(), None if h.lower() in inputs.credential_names else v)
        for h, v in inputs.headers.items()
    )
    routing = {
        "provider": inputs.provider,
        "address": inputs.address,
        "headers": headers,
        "selectors": inputs.selectors,
    }
    key = credentials.fingerprint_key()
    assert key is not None
    message = (
        "foundry-gateway:routing\0"
        + json.dumps(routing, sort_keys=True, separators=(",", ":"))
    ).encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


@pytest.mark.parametrize("alias", ["local", "grok", "wrapped"])
def test_a_route_without_an_api_version_keeps_its_exact_fingerprint(alias):
    connection = connections.resolve(alias)
    inputs = connections.routing_inputs(connection)

    assert inputs.api_version is None
    assert connections.fingerprint_inputs(inputs) == legacy_fingerprint(inputs)


def anthropic_config(**entry):
    import copy

    config = copy.deepcopy(CONFIG)
    config["models"]["claude"] = {
        "model": "anthropic/claude-haiku-4-5",
        "api_base": "http://anthropic.example.invalid",
        **entry,
    }
    return config


def test_anthropic_defaults_to_the_documented_api_version(monkeypatch):
    use_registry(monkeypatch, anthropic_config())

    inputs = connections.routing_inputs(connections.resolve("claude"))

    assert inputs.api_version == "2023-06-01" == connections.DEFAULT_ANTHROPIC_VERSION


def test_the_registry_header_is_the_anthropic_version(monkeypatch):
    use_registry(
        monkeypatch,
        anthropic_config(extra_headers={"Anthropic-Version": "2024-02-02"}),
    )

    inputs = connections.routing_inputs(connections.resolve("claude"))

    assert inputs.api_version == "2024-02-02"


def test_the_effective_version_is_fingerprinted_default_included(monkeypatch):
    use_registry(monkeypatch, anthropic_config())
    default = connections.fingerprint("alias", "claude")
    use_registry(
        monkeypatch,
        anthropic_config(extra_headers={"anthropic-version": "2023-06-01"}),
    )
    explicit_same = connections.fingerprint("alias", "claude")
    use_registry(
        monkeypatch,
        anthropic_config(extra_headers={"anthropic-version": "2024-02-02"}),
    )
    changed = connections.fingerprint("alias", "claude")

    assert changed != default and changed != explicit_same
    # the header itself is fingerprinted too, so naming the default is a change
    # to the registry entry, never a silent one
    assert explicit_same != default


def test_the_version_enters_the_fingerprint_only_when_set():
    inputs = connections.routing_inputs(connections.resolve("local"))
    with_version = connections.RoutingInputs(
        provider=inputs.provider,
        address=inputs.address,
        headers=inputs.headers,
        credential_names=inputs.credential_names,
        selectors=inputs.selectors,
        api_version="2023-06-01",
    )

    assert connections.fingerprint_inputs(with_version) != (
        connections.fingerprint_inputs(inputs)
    )
