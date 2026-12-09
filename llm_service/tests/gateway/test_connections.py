"""Connections: resolution, approval and the routing fingerprint (FR-005,
FR-025 to FR-028, FR-045, FR-054; acceptance 2 and 3)."""

import copy

import pytest

from src.gateway import connections, credentials, settings
from src.gateway.errors import GatewayError
from tests.gateway.conftest import CONFIG, HEADER_SECRET, use_registry


def variant(**changes):
    """The test registry with one alias entry changed."""
    config = copy.deepcopy(CONFIG)
    for alias, entry in changes.items():
        config["models"][alias] = entry
    return config


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


def test_an_alias_resolves_with_its_provider_and_address():
    conn = connections.resolve("local")

    assert (conn.identity_kind, conn.name) == ("alias", "local")
    assert conn.route == "ollama/qwen3:8b"
    assert conn.provider == "ollama"
    assert conn.kind == "ollama"
    assert conn.address == "http://localhost:11434"


def test_an_endpoint_and_a_model_resolve_to_that_endpoint():
    conn = connections.resolve("lab/qwen3:8b")

    assert (conn.identity_kind, conn.name) == ("endpoint", "lab")
    assert conn.route == "ollama/qwen3:8b"
    assert conn.address == "http://lab.example.invalid:11434"


def test_a_provider_string_resolves_to_the_providers_default_address():
    conn = connections.resolve("groq/llama-3.1-8b-instant")

    assert (conn.identity_kind, conn.name) == ("provider", "groq")
    assert conn.kind == "hosted"
    assert conn.address == "https://api.groq.com/openai/v1"


@pytest.mark.parametrize(
    "provider,address",
    [
        ("anthropic", "https://api.anthropic.com"),
        ("openrouter", "https://openrouter.ai/api/v1"),
        ("nvidia_nim", "https://integrate.api.nvidia.com/v1"),
    ],
)
def test_other_hosted_providers_have_fixed_default_addresses(provider, address):
    assert connections.resolve(f"{provider}/some-model").address == address


def test_a_custom_openai_compatible_address_is_hosted():
    conn = connections.resolve("wrapped")

    assert conn.provider == "openai"
    assert conn.kind == "hosted"
    assert conn.address == "http://compat.example.invalid/v1"


def test_the_openai_route_needs_a_custom_address():
    with pytest.raises(GatewayError) as caught:
        connections.resolve("openai/gpt-5.1")

    assert caught.value.code == "unsupported_provider"


def test_an_unsupported_provider_is_refused():
    with pytest.raises(GatewayError) as caught:
        connections.resolve("foreign")

    assert caught.value.code == "unsupported_provider"


def test_an_unknown_model_is_an_invalid_request():
    with pytest.raises(GatewayError) as caught:
        connections.resolve("nothing-like-it")

    assert caught.value.code == "invalid_request"
    assert caught.value.field == "model"


def test_resolution_ignores_userinfo_in_the_address(monkeypatch):
    use_registry(
        monkeypatch,
        variant(
            local={
                "model": "ollama/qwen3:8b",
                "api_base": "http://user:pw-synthetic@localhost:11434/",
            }
        ),
    )

    assert connections.resolve("local").address == "http://localhost:11434"


@pytest.mark.parametrize(
    "address,route,expected",
    [
        ("http://host.docker.internal:11434", "ollama/qwen3:8b", True),
        ("http://localhost:11434", "ollama/qwen3:8b", True),
        ("http://127.0.0.1:11434", "ollama/qwen3:8b", True),
        ("http://[::1]:11434", "ollama/qwen3:8b", True),
        ("http://LOCALHOST:11434", "ollama/qwen3:8b", True),
        ("http://localhost:11435", "ollama/qwen3:8b", False),
        ("http://localhost", "ollama/qwen3:8b", False),
        ("http://gpu-box.example.invalid:11434", "ollama/qwen3:8b", False),
        ("http://localhost.example.invalid:11434", "ollama/qwen3:8b", False),
        ("http://localhost:11434", "ollama/gpt-oss:120b-cloud", False),
        ("http://localhost:11434", "ollama/gpt-oss:cloud", False),
        ("http://localhost:11434", "ollama/some-cloud", False),
        ("http://localhost:11434", "ollama/cloud", False),
        ("http://localhost:11434", "ollama/cloudy:8b", True),
    ],
)
def test_the_standard_local_ollama_rule(address, route, expected):
    assert connections.is_local_ollama("ollama", address, route) is expected


def test_only_ollama_can_be_the_standard_local_server():
    assert not connections.is_local_ollama(
        "openai", "http://localhost:11434", "openai/x"
    )


def approved(model):
    conn = connections.resolve(model)
    return connections.approval_id(
        conn.identity_kind, conn.name, conn.route, settings.load()
    )


def test_a_new_installation_approves_only_the_standard_local_ollama():
    assert approved("local") == "builtin"
    assert approved("docker") == "builtin"
    assert approved("lab/qwen3:8b") is None  # a remote Ollama
    assert approved("big") is None
    assert approved("cloudy") is None  # a cloud model on the local server
    assert approved("fast") is None
    assert approved("groq/llama-3.1-8b-instant") is None
    assert approved("wrapped") is None


def test_an_explicit_approval_covers_its_connection_only():
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})

    assert approved("fast") is not None
    assert approved("grok") is None
    assert approved("anthropic/claude-haiku-4-5") is None  # a provider string


def test_a_provider_approval_covers_provider_strings_and_any_model():
    settings.apply_update({"approve": [{"kind": "provider", "name": "groq"}]})

    assert approved("groq/llama-3.1-8b-instant") is not None
    assert approved("groq/anything-else") is not None
    assert approved("grok") is None  # the alias has its own identity


def test_an_endpoint_approval_covers_any_model_on_it():
    settings.apply_update({"approve": [{"kind": "endpoint", "name": "lab"}]})

    assert approved("lab/qwen3:8b") is not None
    assert approved("lab/another:7b") is not None


def test_an_approval_does_not_follow_a_new_address(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "big"}]})
    assert approved("big") is not None

    use_registry(
        monkeypatch,
        variant(
            big={
                "model": "ollama/llama3:70b",
                "api_base": "http://other-box.example.invalid:11434",
            }
        ),
    )

    assert approved("big") is None


def test_an_approval_does_not_follow_a_new_provider(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    assert approved("fast") is not None

    use_registry(monkeypatch, variant(fast="groq/llama-3.1-8b-instant"))

    assert approved("fast") is None


def test_an_approval_survives_a_repointed_model_on_the_same_connection(monkeypatch):
    settings.apply_update({"approve": [{"kind": "alias", "name": "fast"}]})
    first = approved("fast")

    use_registry(monkeypatch, variant(fast="anthropic/claude-sonnet-5"))

    assert approved("fast") == first


def test_a_withdrawn_local_approval_means_no_access():
    settings.apply_update({"local_ollama": False})

    assert approved("local") is None


def test_the_identifier_changes_when_the_local_approval_is_renewed():
    settings.apply_update({"local_ollama": False})
    settings.apply_update({"local_ollama": True})

    assert approved("local") not in (None, "builtin")


def test_the_list_shows_what_can_be_used_and_its_kind():
    listed = connections.list_approved(settings.load())
    names = {(c["type"], c["name"]): c["kind"] for c in listed}

    assert names[("alias", "local")] == "ollama"
    assert names[("alias", "docker")] == "ollama"
    assert ("endpoint", "lab") not in names  # a remote Ollama needs approval
    assert ("alias", "fast") not in names
    assert ("alias", "cloudy") not in names

    settings.apply_update(
        {
            "approve": [
                {"kind": "alias", "name": "wrapped"},
                {"kind": "provider", "name": "groq"},
            ]
        }
    )
    names = {
        (c["type"], c["name"]): c["kind"]
        for c in connections.list_approved(settings.load())
    }
    assert names[("alias", "wrapped")] == "hosted"
    assert names[("provider", "groq")] == "hosted"


# --- the routing fingerprint -------------------------------------------------


def fp(model="wrapped"):
    conn = connections.resolve(model)
    return connections.fingerprint(conn.identity_kind, conn.name)


def wrapped(**changes):
    entry = copy.deepcopy(CONFIG["models"]["wrapped"])
    entry.update(changes)
    return entry


def test_the_registry_passes_credential_headers_through():
    from src.core.model_registry import ModelRegistry

    registry = ModelRegistry(CONFIG)

    assert registry.resolve(None, "wrapped").credential_headers == ("X-Api-Token",)
    assert registry.resolve(None, "local").credential_headers is None


def test_the_fingerprint_is_stable_and_not_readable():
    first = fp()

    assert fp() == first
    assert "compat.example" not in first
    assert len(first) >= 32


def test_a_new_address_changes_it(monkeypatch):
    before = fp()
    use_registry(
        monkeypatch,
        variant(wrapped=wrapped(api_base="http://moved.example.invalid/v1")),
    )

    assert fp() != before


def test_a_new_provider_changes_it(monkeypatch):
    before = fp("fast")
    use_registry(monkeypatch, variant(fast="groq/llama-3.1-8b-instant"))

    assert fp("fast") != before


def test_an_unclassified_header_value_changes_it(monkeypatch):
    before = fp()
    headers = {"X-Tenant": "team-b", "X-Api-Token": HEADER_SECRET}
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=headers)))

    assert fp() != before


def test_a_new_header_name_changes_it(monkeypatch):
    before = fp()
    headers = dict(CONFIG["models"]["wrapped"]["extra_headers"], **{"X-More": "1"})
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=headers)))

    assert fp() != before


def test_header_names_are_case_insensitive(monkeypatch):
    before = fp()
    headers = {"x-tenant": "team-a", "x-api-token": HEADER_SECRET}
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=headers)))

    assert fp() == before


def test_rotating_the_api_key_does_not_change_it(monkeypatch):
    before = fp()
    use_registry(
        monkeypatch, variant(wrapped=wrapped(api_key="a-different-synthetic-key-123"))
    )

    assert fp() == before


def test_rotating_a_listed_credential_header_does_not_change_it(monkeypatch):
    before = fp()
    headers = {"X-Tenant": "team-a", "X-Api-Token": "rotated-synthetic-value-123"}
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=headers)))

    assert fp() == before


@pytest.mark.parametrize(
    "name", ["Authorization", "authorization", "Proxy-Authorization", "X-API-Key"]
)
def test_standard_credential_headers_may_rotate(monkeypatch, name):
    first = {"X-Tenant": "team-a", name: "one-synthetic-value-12345"}
    second = {"X-Tenant": "team-a", name: "two-synthetic-value-12345"}
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=first)))
    before = fp()
    use_registry(monkeypatch, variant(wrapped=wrapped(extra_headers=second)))

    assert fp() == before


def test_an_unlisted_header_that_looks_like_a_credential_is_not_trusted(monkeypatch):
    first = {"X-Auth-Token": "one-synthetic-value-12345"}
    second = {"X-Auth-Token": "two-synthetic-value-12345"}
    use_registry(
        monkeypatch,
        variant(wrapped=wrapped(extra_headers=first, credential_headers=[])),
    )
    before = fp()
    use_registry(
        monkeypatch,
        variant(wrapped=wrapped(extra_headers=second, credential_headers=[])),
    )

    assert fp() != before


def test_a_password_in_the_address_may_rotate(monkeypatch):
    use_registry(
        monkeypatch,
        variant(
            wrapped=wrapped(api_base="http://u:one-pw-synth@compat.example.invalid/v1")
        ),
    )
    before = fp()
    use_registry(
        monkeypatch,
        variant(
            wrapped=wrapped(api_base="http://u:two-pw-synth@compat.example.invalid/v1")
        ),
    )

    assert fp() == before


def test_the_openai_organization_and_project_are_included(monkeypatch):
    before = fp()
    monkeypatch.setenv("OPENAI_ORG_ID", "org-synthetic-1")
    with_org = fp()
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-synthetic-1")
    with_project = fp()

    assert len({before, with_org, with_project}) == 3


def test_account_selectors_for_other_routes_are_not_included(monkeypatch):
    before = fp("grok")
    monkeypatch.setenv("OPENAI_ORG_ID", "org-synthetic-1")

    assert fp("grok") == before


def test_the_selectors_that_are_fingerprinted_are_listed(monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-synthetic-1")

    assert connections.account_selectors("openai") == {
        "OPENAI_ORG_ID": "org-synthetic-1"
    }
    assert connections.account_selectors("groq") == {}


def test_the_fingerprint_key_is_secret(monkeypatch):
    before = fp()
    (credentials.state_dir() / "fingerprint.key").write_text("x" * 43)

    assert fp() != before


def test_resolution_and_fingerprinting_make_no_network_request(network):
    connections.resolve("local")
    connections.resolve("lab/qwen3:8b")
    connections.resolve("groq/llama-3.1-8b-instant")
    fp()

    assert network.attempts == []
