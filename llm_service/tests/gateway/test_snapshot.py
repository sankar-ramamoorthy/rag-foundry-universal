"""One coherent connection snapshot per operation (review of slice 1, finding 4).

The registry is a process-wide object that a policy change replaces. An operation
that asks for it twice can see two different configurations. Issuing and
verifying a pin must read the registry once, and derive the route, the approval
and the fingerprint from that one reading.
"""

import copy

import pytest

from src.core import model_registry
from src.core.model_registry import ModelRegistry
from src.gateway import connections, credentials, pins
from src.gateway.errors import GatewayError
from tests.gateway.conftest import CONFIG, use_registry


@pytest.fixture(autouse=True)
def keys(gw):
    credentials.ensure()


class CountingRegistry:
    """Hands out registries in turn and counts how often it was asked."""

    def __init__(self, *registries):
        self.registries = list(registries)
        self.calls = 0

    def __call__(self):
        registry = self.registries[min(self.calls, len(self.registries) - 1)]
        self.calls += 1
        return registry


def repointed(alias, **entry):
    config = copy.deepcopy(CONFIG)
    config["models"][alias] = entry
    return ModelRegistry(config)


def install(monkeypatch, *registries):
    counter = CountingRegistry(*registries)
    monkeypatch.setattr(connections, "get_registry", counter)
    return counter


def test_issuing_a_pin_reads_the_registry_once(monkeypatch):
    counter = install(monkeypatch, ModelRegistry(CONFIG))

    pins.issue("local", run_seconds=300)

    assert counter.calls == 1


def test_verifying_a_pin_reads_the_registry_once(monkeypatch):
    pin = pins.issue("local", run_seconds=300).token
    counter = install(monkeypatch, ModelRegistry(CONFIG))

    pins.verify(pin)

    assert counter.calls == 1


@pytest.mark.parametrize("model", ["local", "lab/qwen3:8b", "ollama/qwen3:8b"])
def test_every_kind_of_model_reads_the_registry_once(monkeypatch, model):
    counter = install(monkeypatch, ModelRegistry(CONFIG))

    # Not approved for the gateway is fine here: the refusal must also be coherent.
    try:
        pins.issue(model, run_seconds=300)
    except GatewayError:
        pass

    assert counter.calls == 1


def test_a_registry_replaced_mid_operation_cannot_mix_two_configurations(
    monkeypatch,
):
    """With one reading the route, approval and fingerprint all describe the
    registry that was read; with several, a replaced registry would give a pin
    whose fingerprint belongs to a different address than its route."""
    first = ModelRegistry(CONFIG)
    second = repointed(
        "local", model="ollama/other:1b", api_base="http://elsewhere.example.invalid:1"
    )
    install(monkeypatch, first, second, second, second)

    issued = pins.issue("local", run_seconds=300)

    assert issued.claims.route == "ollama/qwen3:8b"  # the first registry
    monkeypatch.setattr(connections, "get_registry", lambda: first)
    assert issued.claims.fingerprint == connections.fingerprint("alias", "local")
    assert pins.verify(issued.token).name == "local"


def test_the_pin_stays_bound_to_what_it_was_issued_against(monkeypatch):
    issued = pins.issue("local", run_seconds=300)
    use_registry(
        monkeypatch,
        {
            **copy.deepcopy(CONFIG),
            "models": {
                **CONFIG["models"],
                "local": {
                    "model": "ollama/qwen3:8b",
                    "api_base": "http://elsewhere.example.invalid:11434",
                },
            },
        },
    )

    with pytest.raises(GatewayError) as caught:
        pins.verify(issued.token)

    assert caught.value.code == "pin_connection_changed"


@pytest.mark.parametrize(
    "kind,name,model",
    [("alias", "local", "local"), ("endpoint", "lab", "lab/qwen3:8b")],
)
def test_the_snapshot_fingerprint_equals_the_current_one(kind, name, model):
    connection = connections.resolve(model)

    assert connection.identity_kind == kind
    assert connections.fingerprint_of(connection) == connections.fingerprint(kind, name)


def test_verification_returns_the_snapshot_it_checked(monkeypatch):
    issued = pins.issue("local", run_seconds=300)

    verified = pins.verify_connection(issued.token)

    assert verified.claims.pin_id == issued.claims.pin_id
    assert verified.connection.address == "http://localhost:11434"
    assert verified.connection.resolved.model == "ollama/qwen3:8b"
    assert pins.verify(issued.token) == verified.claims


def test_the_snapshot_does_not_show_credentials_in_its_repr():
    connection = connections.resolve("local")
    assert "synthetic" not in repr(connection)
    assert "api_key" not in repr(connection)


# --- API version (FR-028) -----------------------------------------------


def hosted(**extra):
    return {
        "model": "openai/some-model",
        "api_base": "http://compat.example.invalid/v1",
        **extra,
    }


def _config_with(entry):
    config = copy.deepcopy(CONFIG)
    config["models"]["wrapped"] = entry
    return config


def test_an_api_version_in_the_address_changes_the_fingerprint(monkeypatch):
    use_registry(monkeypatch, _config_with(hosted()))
    v1 = connections.fingerprint("alias", "wrapped")
    use_registry(
        monkeypatch,
        _config_with(hosted(api_base="http://compat.example.invalid/v2")),
    )

    assert connections.fingerprint("alias", "wrapped") != v1


def test_an_api_version_header_changes_the_fingerprint(monkeypatch):
    use_registry(
        monkeypatch,
        _config_with(hosted(extra_headers={"anthropic-version": "2023-06-01"})),
    )
    old = connections.fingerprint("alias", "wrapped")
    use_registry(
        monkeypatch,
        _config_with(hosted(extra_headers={"anthropic-version": "2024-01-01"})),
    )

    assert connections.fingerprint("alias", "wrapped") != old


def test_the_registry_has_no_separate_api_version_field():
    """FR-028 says 'an API version if configured'. The registry has no such
    setting and the existing completion path passes none, so a version can only
    be configured in the address or as a header, and both are fingerprinted. If
    the registry ever gains a field, this test fails and the fingerprint must
    include it."""
    resolved = ModelRegistry(CONFIG).resolve(None, "local")

    assert not hasattr(resolved, "api_version")
    assert "api_version" not in model_registry.ResolvedModel.__dataclass_fields__
