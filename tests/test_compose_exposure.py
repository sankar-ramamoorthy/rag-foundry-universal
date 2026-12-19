"""Compose exposure and the gateway token volume (spec 023, Phase 3 slice 1).

Static: no container is started. The merged configuration is what matters, so
the base file and the production override are merged here the way Compose
merges them (a `!override` list replaces the base list), and, where Docker is
installed, the real `docker compose config` output is checked too. Rendering
runs in a temporary directory with an empty `.env`, so no real credential is
ever read, printed or compared.

Covers T301 (published ports bind to FOUNDRY_BIND_ADDRESS, default loopback),
T303 (the shared gateway-token volume survives the production override) and the
Ask-only guarantee (the default service set is unchanged by this slice).
"""

import copy
import json
import os
import re
import shutil
import subprocess
from typing import Any, Optional
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    name: ROOT / name
    for name in (
        "docker-compose.yml",
        "docker-compose.prod.yml",
        "docker-compose.test.yml",
        "docker-compose.investigation.yml",
        "docker-compose.linux.yml",
        "docker-compose.document-eval.yml",
    )
}

BIND = "${FOUNDRY_BIND_ADDRESS:-127.0.0.1}"
GATEWAY_VOLUME = "foundry-gateway-token"
DEFAULT_SERVICES = {
    "postgres",
    "ingestion_service",
    "vector_store_service",
    "llm_service",
    "rag_orchestrator",
    "gradio",
}


class Override(list):
    """A list tagged `!override`: it replaces, rather than extends, the base."""


def _loader():
    class Loader(yaml.SafeLoader):
        pass

    def override(loader, node):
        if isinstance(node, yaml.SequenceNode):
            return Override(loader.construct_sequence(node, deep=True))
        return loader.construct_object(node, deep=True)

    Loader.add_constructor("!override", override)
    return Loader


def load(name: str) -> Any:
    return yaml.load(FILES[name].read_text(encoding="utf-8"), Loader=_loader())


def merge(base: Any, over: Any) -> Any:
    """Compose's merge for the keys these files use."""
    if isinstance(over, Override):
        return list(over)
    if isinstance(base, dict) and isinstance(over, dict):
        out = copy.deepcopy(base)
        for key, value in over.items():
            out[key] = merge(base[key], value) if key in base else value
        return out
    if isinstance(base, list) and isinstance(over, list):
        return base + [item for item in over if item not in base]
    return over


def prod_merged() -> Any:
    return merge(load("docker-compose.yml"), load("docker-compose.prod.yml"))


def ports(config):
    for name, service in config["services"].items():
        for entry in service.get("ports", []):
            yield name, str(entry)


# --- T301: published ports ----------------------------------------------------


@pytest.mark.parametrize(
    "name", ["docker-compose.yml", "docker-compose.test.yml"], ids=str
)
def test_every_published_port_binds_to_the_operator_variable_defaulting_to_loopback(
    name,
):
    published = list(ports(load(name)))
    assert published, name
    for service, entry in published:
        assert entry.startswith(BIND + ":"), (name, service, entry)


def test_the_production_merge_keeps_every_binding():
    base = list(ports(load("docker-compose.yml")))
    assert base
    assert list(ports(prod_merged())) == base


def test_the_evaluation_stack_stays_loopback_only():
    for service, entry in ports(load("docker-compose.document-eval.yml")):
        assert entry.startswith("127.0.0.1:") or entry.startswith(BIND), (
            service,
            entry,
        )


def test_no_published_port_names_a_wider_address():
    for name in FILES:
        text = FILES[name].read_text(encoding="utf-8")
        assert "0.0.0.0" not in text, name
        for service, entry in ports(load(name)):
            host = entry.split(":")[0]
            assert host.startswith("127.0.0.1") or host.startswith("${FOUNDRY_BIND"), (
                name,
                service,
            )


def test_the_default_is_loopback_and_is_the_only_address_in_the_files():
    found = re.search(r"\$\{FOUNDRY_BIND_ADDRESS:-([^}]*)\}", BIND)
    assert found is not None
    default = found.group(1)
    assert default == "127.0.0.1"
    for name, path in FILES.items():
        addresses = set(
            re.findall(
                r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", path.read_text("utf-8")
            )
        )
        assert addresses <= {"127.0.0.1"}, (name, addresses)


def test_the_override_is_documented_in_the_environment_example():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "#FOUNDRY_BIND_ADDRESS=127.0.0.1" in example
    assert "SSH forwarding" in example
    # Commented out: copying the example must not widen anything by itself.
    assert not re.search(r"^FOUNDRY_BIND_ADDRESS=", example, re.MULTILINE)


# --- T303: the gateway token volume ---------------------------------------------


def _volume_mounts(service):
    return [str(v) for v in service.get("volumes", [])]


def test_the_token_volume_is_declared_with_an_explicit_name():
    # Another compose project declares it `external` by this name, so the project
    # prefix must not be applied to it.
    declared = load("docker-compose.yml")["volumes"]
    assert declared == {GATEWAY_VOLUME: {"name": GATEWAY_VOLUME}}


@pytest.mark.parametrize("merged", [False, True], ids=["development", "production"])
def test_only_the_gateway_service_mounts_the_token_volume_read_write(merged):
    config = prod_merged() if merged else load("docker-compose.yml")
    holders = {
        name: [m for m in _volume_mounts(s) if GATEWAY_VOLUME in m]
        for name, s in config["services"].items()
    }
    assert {n: m for n, m in holders.items() if m} == {
        "llm_service": [f"{GATEWAY_VOLUME}:/gateway-token"]
    }


def test_the_production_override_does_not_drop_the_token_volume():
    # `volumes: !override` replaces the base list, so the override itself must
    # list the volume. This is the regression the merge test below would catch
    # only after the fact.
    override = load("docker-compose.prod.yml")["services"]["llm_service"]["volumes"]
    assert isinstance(override, Override)
    assert f"{GATEWAY_VOLUME}:/gateway-token" in override
    assert "./volumes/llm-runtime:/runtime" in override


def test_the_gateway_is_told_where_the_token_directory_is():
    environment = load("docker-compose.yml")["services"]["llm_service"]["environment"]
    assert environment["LLM_GATEWAY_TOKEN_DIR"] == "/gateway-token"
    # A supplied token would stop the gateway writing the file (the operator
    # decides that on Linux); the compose file never supplies one.
    assert "LLM_GATEWAY_TOKEN" not in environment


def test_no_compose_file_holds_a_credential_value():
    for name, path in FILES.items():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"caller-token\s*[:=]\s*\S{20,}", text), name
        assert not re.search(r"LLM_GATEWAY_TOKEN\s*:", text), name
        assert not re.search(r"INVESTIGAT\w*(TOKEN|SECRET)\s*:", text), name


def test_the_production_merge_still_has_no_source_mount_and_keeps_runtime():
    services = prod_merged()["services"]
    for name, service in services.items():
        if name == "postgres":
            continue
        for mount in _volume_mounts(service):
            target = mount.split(":")[1] if ":" in mount else mount
            assert not (target == "/app" or target.startswith("/app/")), (name, mount)
    assert "./volumes/llm-runtime:/runtime" in _volume_mounts(services["llm_service"])
    assert any(
        m.endswith(":/var/lib/postgresql/data")
        for m in _volume_mounts(services["postgres"])
    )


# --- Ask-only operation is unchanged --------------------------------------------


def test_the_default_service_set_and_its_network_are_unchanged():
    """The Ask-only deployment: the same six services, each on `ragnet` only.
    Slice 2 adds one declared network, `foundry-investigation`, for the opt-in
    gate; no default service is attached to it (and the frontend, also opt-in,
    stays on `ragnet` only)."""
    config = load("docker-compose.yml")
    default = {name for name, s in config["services"].items() if not s.get("profiles")}
    assert default == DEFAULT_SERVICES
    for name in DEFAULT_SERVICES | {"frontend"}:
        assert config["services"][name]["networks"] == ["ragnet"], name
    assert set(config["networks"]) == {"ragnet", "foundry-investigation"}
    attached = {
        name
        for name, s in config["services"].items()
        if "foundry-investigation" in s.get("networks", [])
    }
    assert attached == {"investigation_gate"}


def test_no_default_service_depends_on_an_optional_profile_service():
    config = load("docker-compose.yml")
    optional = {n for n, s in config["services"].items() if s.get("profiles")}
    for name in DEFAULT_SERVICES:
        depends = config["services"][name].get("depends_on", [])
        assert not (set(depends) & optional), name


def test_the_new_volume_does_not_change_what_ask_needs():
    # The gateway's own mounts and policy path are as before; the volume is an
    # addition, not a replacement.
    llm = load("docker-compose.yml")["services"]["llm_service"]
    assert "./llm_service/src:/app/llm_service/src" in _volume_mounts(llm)
    assert "./volumes/llm-runtime:/runtime" in _volume_mounts(llm)
    assert llm["environment"]["MODEL_POLICY_PATH"] == "/runtime/model-policy.json"


# --- the rendered configuration (needs the Docker CLI, not a daemon) --------------

DOCKER = shutil.which("docker")


def _render(tmp_path, files, env=None, profiles=()):
    """`docker compose config` in a scratch copy with an empty `.env`."""
    for name in files:
        shutil.copy(FILES[name], tmp_path / name)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    command = ["docker", "compose"]
    for name in files:
        command += ["-f", name]
    for profile in profiles:
        command += ["--profile", profile]
    command += ["config", "--format", "json"]
    environment = {
        **{
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("FOUNDRY_", "PERIAGENT_"))
        },
        "GIT_SHA": "0000000",
        "BUILD_DATE": "2026-01-01T00:00:00Z",
        "MSYS_NO_PATHCONV": "1",
        **(env or {}),
    }
    done = subprocess.run(
        command,
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-400:]
    return json.loads(done.stdout)


needs_docker = pytest.mark.skipif(
    DOCKER is None, reason="the Docker CLI is not installed; static tests above ran"
)


def _host_ips(config):
    return {
        p.get("host_ip")
        for s in config["services"].values()
        for p in s.get("ports", [])
    }


@needs_docker
def test_rendered_default_binds_every_port_to_loopback(tmp_path):
    config = _render(tmp_path, ["docker-compose.yml"])
    assert set(config["services"]) == DEFAULT_SERVICES
    assert _host_ips(config) == {"127.0.0.1"}


@needs_docker
def test_rendered_override_applies_to_every_port_and_a_blank_falls_back(tmp_path):
    config = _render(
        tmp_path, ["docker-compose.yml"], {"FOUNDRY_BIND_ADDRESS": "192.0.2.10"}
    )
    assert _host_ips(config) == {"192.0.2.10"}
    blank = _render(tmp_path, ["docker-compose.yml"], {"FOUNDRY_BIND_ADDRESS": ""})
    assert _host_ips(blank) == {"127.0.0.1"}


@needs_docker
def test_rendered_test_stack_binds_to_loopback(tmp_path):
    config = _render(tmp_path, ["docker-compose.test.yml"])
    assert _host_ips(config) == {"127.0.0.1"}


@needs_docker
def test_rendered_production_config_keeps_the_token_volume(tmp_path):
    config = _render(tmp_path, ["docker-compose.yml", "docker-compose.prod.yml"])
    volumes = {
        (v.get("type"), v.get("source"), v["target"])
        for v in config["services"]["llm_service"]["volumes"]
    }
    assert ("volume", GATEWAY_VOLUME, "/gateway-token") in volumes
    assert config["volumes"][GATEWAY_VOLUME]["name"] == GATEWAY_VOLUME
    assert _host_ips(config) == {"127.0.0.1"}
    holders = [
        n
        for n, s in config["services"].items()
        if any(v.get("source") == GATEWAY_VOLUME for v in s.get("volumes", []))
    ]
    assert holders == ["llm_service"]


def _working_bash() -> Optional[str]:
    """A bash that can run the checker (it needs python3), or None. On Windows
    `bash` may be WSL's launcher with no distribution, so each candidate is tried."""
    candidates = [
        shutil.which("bash"),
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    ]
    for candidate in candidates:
        if not candidate or not Path(candidate).exists():
            continue
        try:
            done = subprocess.run(
                [candidate, "-c", "command -v python3"],
                capture_output=True,
                text=True,
                timeout=30,
                env={**os.environ, "MSYS_NO_PATHCONV": "1"},
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0 and done.stdout.strip():
            return candidate
    return None


BASH = _working_bash()


@needs_docker
@pytest.mark.skipif(
    BASH is None,
    reason="no bash with python3 here; scripts/prod-refresh.sh's checker needs both",
)
def test_the_production_mount_checker_passes_the_rendered_production_config(tmp_path):
    assert BASH is not None
    config = _render(tmp_path, ["docker-compose.yml", "docker-compose.prod.yml"])
    script = ROOT / "scripts" / "prod-refresh.sh"
    done = subprocess.run(
        [
            BASH,
            "-c",
            f"source '{script.as_posix()}'; "
            "check_mounts_json compose 'rendered production config'",
        ],
        input=json.dumps(config),
        capture_output=True,
        text=True,
        env={**os.environ, "MSYS_NO_PATHCONV": "1"},
        timeout=120,
    )
    assert done.returncode == 0, done.stdout[-300:] + done.stderr[-300:]


@needs_docker
def test_rendered_output_in_this_test_contains_no_credential_value(tmp_path):
    config = _render(tmp_path, ["docker-compose.yml", "docker-compose.prod.yml"])
    text = json.dumps(config)
    environment = config["services"]["llm_service"].get("environment", {})
    assert "LLM_GATEWAY_TOKEN" not in environment
    assert "caller-token" not in text  # the rendering used an empty .env


@needs_docker
@pytest.mark.parametrize("prod", [False, True])
@pytest.mark.parametrize("investigate", [False, True])
def test_linux_clients(tmp_path, prod, investigate):
    files = ["docker-compose.yml"]
    if prod:
        files.append("docker-compose.prod.yml")
    if investigate:
        files.append("docker-compose.investigation.yml")
    files.append("docker-compose.linux.yml")
    config = _render(
        tmp_path,
        files,
        profiles=["investigation"] if investigate else [],
        env={
            "FOUNDRY_OLLAMA_SUBNET": "172.30.219.0/29",
            "FOUNDRY_OLLAMA_GATEWAY": "172.30.219.1",
        },
    )
    clients = {"ingestion_service", "llm_service", "rag_orchestrator"}
    bridge = config["networks"]["ollama-clients"]
    assert bridge["internal"]
    assert bridge["driver_opts"]["com.docker.network.bridge.name"] == "br-fdy-ollama"
    assert bridge["ipam"]["config"] == [
        {"subnet": "172.30.219.0/29", "gateway": "172.30.219.1"}
    ]
    assert set(config["services"]) == DEFAULT_SERVICES | (
        {"investigation_gate"} if investigate else set()
    )
    for name, service in config["services"].items():
        assert ("ollama-clients" in service["networks"]) == (name in clients)
        if name in clients:
            assert set(service["networks"]) == {"ragnet", "ollama-clients"}
            assert service["extra_hosts"] == ["host.docker.internal=172.30.219.1"]
        else:
            assert not service.get("extra_hosts")


@needs_docker
@pytest.mark.parametrize("production", [True, False])
@pytest.mark.parametrize("tag", ["", "0.8.1-pg15-bookworm@sha256:" + "a" * 64])
def test_pgvector_image_selection(tmp_path, production, tag):
    files = ["docker-compose.yml"]
    if production:
        files.append("docker-compose.prod.yml")
    config = _render(tmp_path, files, env={"FOUNDRY_PGVECTOR_TAG": tag})
    expected = tag if production and tag else "pg15"
    assert config["services"]["postgres"]["image"] == f"pgvector/pgvector:{expected}"
