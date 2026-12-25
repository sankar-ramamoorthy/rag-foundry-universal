"""The investigation preflight (spec 023, T306; FR-044, FR-052, AC-41).

Docker is replaced by a fake that answers with structures shaped like `docker
inspect`, so every refusal can be produced. Every secret in the fake world is a
canary, and no canary may appear in the output on any path. The programs the
script runs inside containers are run here for real: against the model
service's own credential module and against a local HTTP server.

The same script against a real Docker engine: tests/gate_docker/test_preflight.py.
"""

import copy
import hashlib
import hmac
import importlib.util
import json
import re
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


P = _load("investigation_preflight", ROOT / "scripts" / "investigation_preflight.py")
M = _load("gate_matrix_preflight", ROOT / "tests" / "gate_docker" / "matrix.py")

REPO, SECOND = M.REPO, M.SECOND
SHA = "a" * 40
NET, GENERAL, VOLUME = "foundry-investigation", "proj_ragnet", "foundry-gateway-token"
CANARY = "CANARY-SECRET-7f31"
RUNTIME_TOKEN = f"{CANARY}-runtime-token"
CALLER_TOKEN = f"{CANARY}-caller-token"
ADMIN_SECRET = f"{CANARY}-admin-secret"
ALL_CHECKS = [name for name, _, _ in P.CHECKS]
RUNTIME_CHECKS = [name for name, _, needs in P.CHECKS if needs]


def _container(ident, service, env=(), nets=(), mounts=(), ports=None, project="proj"):
    labels = {P.REVISION_LABEL: SHA}
    if service:
        labels.update(
            {
                "com.docker.compose.service": service,
                "com.docker.compose.project": project,
            }
        )
    return {
        "Id": ident,
        "State": {"Running": True},
        "Config": {
            # Every container also carries an unrelated secret: nothing may
            # echo an environment.
            "Env": [f"DATABASE_URL=postgresql://u:{CANARY}-db@db/x", *env],
            "Labels": labels,
        },
        "NetworkSettings": {
            "Networks": {
                name: {"Aliases": list(aliases), "DNSNames": list(aliases)}
                for name, aliases in nets
            },
            "Ports": ports or {},
        },
        "HostConfig": {
            "NetworkMode": "bridge",
            "PortBindings": {},
            "Privileged": False,
            "CapDrop": ["NET_RAW"],
        },
        "Mounts": list(mounts),
    }


def _mount(rw=True, *, name=VOLUME, **over):
    return {
        "Type": "volume",
        "Name": name,
        "Source": f"/volumes/{name}/_data",
        "Destination": "/gateway-token",
        "RW": rw,
        **over,
    }


class World:
    """A healthy integrated deployment. Tests change one thing."""

    def __init__(self):
        self.compose_version = "2.36.0\n"
        self.engine_version = "28.0.0\n"
        self.gate_healthy = True
        self.inet6 = "00000000000000000000000000000001 01 80 10 80 lo\n"
        self.containers = {
            "gate": _container(
                "gate",
                "investigation_gate",
                env=[
                    f"GATE_PERMITTED_REPO_IDS={REPO},{SECOND}",
                    *(f"{k}={v}" for k, v in P.GATE_UPSTREAMS.items()),
                ],
                nets=[(GENERAL, ["investigation-gate"]), (NET, [])],
            ),
            "orch": _container(
                "orch",
                "rag_orchestrator",
                env=[
                    f"INVESTIGATION_SERVICE_TOKEN={RUNTIME_TOKEN}",
                    "INVESTIGATION_SERVICE_URL=http://investigation-gate:8081",
                ],
                nets=[(GENERAL, [])],
                ports={"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8004"}]},
            ),
            "llm": _container(
                "llm",
                "llm_service",
                env=[
                    "LLM_GATEWAY_TOKEN_DIR=/gateway-token",
                    f"LLM_ADMIN_SECRET={ADMIN_SECRET}",
                ],
                nets=[(GENERAL, [])],
                mounts=[_mount()],
            ),
            "runtime": _container(
                "runtime",
                None,
                env=[
                    f"PERIAGENT_REPO_IDS={SECOND},{REPO}",
                    "LLM_GATEWAY_TOKEN_DIR=/gateway-token",
                    "LLM_GATEWAY_TOKEN=",
                    f"PERIAGENT_API_TOKEN={RUNTIME_TOKEN}",
                ],
                nets=[(NET, ["periagent"])],
                mounts=[
                    _mount(rw=False),
                    _mount(name="periagent_state", Destination="/state"),
                    _mount(name="periagent_config", Destination="/config", rw=False),
                ],
            ),
        }
        self.volumes = {
            name: {
                "Name": name,
                "Mountpoint": f"/volumes/{name}/_data",
                "Driver": "local",
                "Options": None,
            }
            for name in (VOLUME, "periagent_state", "periagent_config")
        }
        self.networks = {
            NET: {
                "Internal": True,
                "Options": {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"},
                "Driver": "bridge",
                "EnableIPv6": False,
                "IPAM": {"Config": [{"Subnet": "192.0.2.0/24"}]},
            },
            GENERAL: {
                "Internal": False,
                "Driver": "bridge",
                "EnableIPv6": False,
                "IPAM": {"Config": [{"Subnet": "198.51.100.0/24"}]},
            },
        }
        self.peers = "192.0.2.0/24 investigation;\n198.51.100.0/24 foundry;\n"
        self.keys = f"# Validated repository keys\n{REPO} 1;\n{SECOND} 1;\n"
        self.caller, self.admin = CALLER_TOKEN, ADMIN_SECRET
        self.capture_in_service = False
        self.supplied_in_service = False
        self.forward = "# Evidence forwarding\n"
        self.enforced = True
        self.capabilities: dict = {
            "ids": [REPO, SECOND],
            "per_request": True,
            "version": "0.12.0-draft",
            "evidence_pass": False,
        }
        self.calls: list[list[str]] = []

    # --- what a test changes ----------------------------------------------

    def set_env(self, name, variable, value):
        env = self.containers[name]["Config"]["Env"]
        env[:] = [e for e in env if not e.startswith(f"{variable}=")]
        if value is not None:
            env.append(f"{variable}={value}")

    def attach(self, name, network, aliases=()):
        self.containers[name]["NetworkSettings"]["Networks"][network] = {
            "Aliases": list(aliases),
            "DNSNames": list(aliases),
        }

    def without_list(self, value=""):
        """A healthy deployment with no repository list (spec 030)."""
        self.set_env("gate", "GATE_PERMITTED_REPO_IDS", value)
        self.keys = f"# Validated repository keys\n{P.ANY_REPOSITORY_KEY}"
        self.forward = "# Evidence forwarding\n" + P.PASS_FORWARD
        self.set_env("runtime", "PERIAGENT_REPO_IDS", value or None)
        self.capabilities.update(ids=None, version="0.13.0-draft", evidence_pass=True)
        return self

    def without_runtime(self):
        del self.containers["runtime"]
        return self

    # --- the fake docker command ------------------------------------------

    def docker(self, args, stdin=None):
        self.calls.append(list(args))
        if args[:2] == ["compose", "version"]:
            return self.compose_version
        if args[0] == "version":
            return self.engine_version
        if args[:2] == ["container", "inspect"]:
            names = ["gate" if a == "investigation-gate" else a for a in args[2:]]
            if any(n not in self.containers for n in names):
                raise P.CheckFailed("docker container failed")
            return json.dumps([self.containers[n] for n in names])
        if args[:2] == ["volume", "inspect"]:
            return json.dumps([self.volumes[name] for name in args[2:]])
        if args[:2] == ["network", "inspect"]:
            return json.dumps([self.networks[args[2]]])
        if args[0] == "ps":
            kind, _, value = args[-1].partition("=")
            key = "com.docker.compose.project="
            return "\n".join(
                name
                for name, c in self.containers.items()
                if (
                    value.startswith(key)
                    and P.labels(c).get("com.docker.compose.project")
                    == value[len(key) :]
                )
                or (kind == "network" and value in P.networks(c))
            )
        assert args[0] == "exec", args
        ident, command = _exec_parts(args)
        return self.exec_(ident, command, stdin)

    def exec_(self, ident, command, stdin):
        if command[0] == "wget":
            if not self.gate_healthy:
                raise P.CheckFailed("docker exec failed")
            return ""
        if command == ["cat", "/proc/net/if_inet6"]:
            assert ident == "runtime"
            if self.inet6 is None:
                raise P.CheckFailed("docker exec failed")
            return self.inet6
        if command[0] == "cat":
            files = {
                "peers.inc": self.peers,
                "repositories.inc": self.keys,
                "forward.inc": self.forward,
            }
            return files[command[1].rsplit("/", 1)[1]]
        assert command[:3] == ["python", "-B", "-c"], command
        program = command[3]
        env = P.environment(self.containers[ident])

        def digest(value):
            key = bytes.fromhex(stdin.strip())
            return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()

        if program == P.RUNTIME_TOKEN_PROBE:
            token = env.get("INVESTIGATION_SERVICE_TOKEN", "")
            return json.dumps({"runtime": digest(token) if token else None})
        if program == P.GATEWAY_SECRETS_PROBE:
            return "noise from an import\n" + json.dumps(
                {
                    "caller": digest(self.caller) if self.caller else None,
                    "admin": digest(self.admin) if self.admin else None,
                    "capture": self.capture_in_service,
                    "supplied": self.supplied_in_service,
                }
            )
        if program == P.ENFORCEMENT_PROBE:
            assert ident == "orch" and command[4] == P.ENFORCEMENT_URL
            return json.dumps({"refused": self.enforced})
        assert program == P.CAPABILITIES_PROBE
        assert command[4] == "http://investigation-gate:8081/v1/capabilities"
        return json.dumps(self.capabilities)


def _exec_parts(args):
    """(container, command) of `exec [-i -e NAME=value] container command...`."""
    start = 4 if args[1] == "-i" else 1
    return args[start], args[start + 1 :]


def _policy(tmp_path, text=f"# operator\nPERIAGENT_REPO_IDS={REPO},{SECOND}\n"):
    path = tmp_path / "policy.env"
    path.write_text(text, encoding="utf-8")
    return path


def _run(world, policy, stage="integrated", **options):
    lines: list[str] = []
    code = P.run(
        P.Preflight(stage, policy, docker=world.docker, **options), lines.append
    )
    output = "\n".join(lines)
    assert CANARY not in output, "a secret or environment value was printed"
    assert REPO not in output, "a policy value was printed"
    return code, output


def _status(output):
    """{check: PASS | FAIL | NOT RUN} from the printed lines."""
    found = {}
    for line in output.splitlines():
        for status in ("PASS", "FAIL", "NOT RUN"):
            if line.startswith(status + " "):
                found[line[len(status) :].split(":")[0].strip()] = status
    return found


# --- the two stages ------------------------------------------------------------


def test_a_healthy_integrated_deployment_passes_every_check(tmp_path):
    code, output = _run(World(), _policy(tmp_path))
    assert code == 0, output
    assert _status(output) == dict.fromkeys(ALL_CHECKS, "PASS")
    assert f"RESULT: INTEGRATED PREFLIGHT PASSED ({len(ALL_CHECKS)} of" in output


def test_infrastructure_success_is_not_an_integrated_pass(tmp_path):
    code, output = _run(World().without_runtime(), _policy(tmp_path), "infrastructure")
    assert code == 3, output
    status = _status(output)
    assert [n for n, s in status.items() if s == "NOT RUN"] == RUNTIME_CHECKS
    assert all(s == "PASS" for n, s in status.items() if n not in RUNTIME_CHECKS)
    assert "INFRASTRUCTURE CHECKS PASSED" in output
    assert "NOT an integrated preflight pass" in output
    assert "INTEGRATED PREFLIGHT PASSED" not in output


def test_the_integrated_stage_fails_without_the_runtime(tmp_path):
    code, output = _run(World().without_runtime(), _policy(tmp_path))
    assert code == 1
    status = _status(output)
    assert status["membership"] == "FAIL"
    for name in ("policy_runtime_environment", "runtime_network"):
        assert status[name] == "FAIL", "a check that cannot run must not pass"


def test_the_infrastructure_stage_refuses_an_attached_runtime(tmp_path):
    code, output = _run(World(), _policy(tmp_path), "infrastructure")
    assert code == 1
    assert _status(output)["membership"] == "FAIL"


# --- every refusal -------------------------------------------------------------


def _ports(world, name, host_ip, port="9999/tcp"):
    world.containers[name]["NetworkSettings"]["Ports"] = {
        port: [{"HostIp": host_ip, "HostPort": "9999"}]
    }


def _stopped_but_configured_wide(world):
    other = copy.deepcopy(world.containers["llm"])
    other["Id"] = "db"
    other["Config"]["Labels"]["com.docker.compose.service"] = "postgres"
    other["State"]["Running"] = False
    other["NetworkSettings"]["Ports"] = {}
    other["HostConfig"]["PortBindings"] = {"5432/tcp": [{"HostIp": ""}]}
    world.containers["db"] = other


def _second_orchestrator(world):
    other = copy.deepcopy(world.containers["orch"])
    other["Id"] = "orch2"
    world.containers["orch2"] = other


def _intruder(world):
    world.containers["intruder"] = _container("intruder", None, nets=[(NET, [])])


def _stopped_intruder(world):
    _intruder(world)
    world.containers["intruder"]["State"]["Running"] = False


def _same(world, first, second):
    values = {"runtime": RUNTIME_TOKEN, "caller": world.caller, "admin": world.admin}
    if first == "runtime":
        world.set_env("orch", "INVESTIGATION_SERVICE_TOKEN", values[second])
    else:
        setattr(world, first, values[second])


REFUSALS: list[tuple[str, str, Any]] = [
    ("compose_version", "old", lambda w: setattr(w, "compose_version", "2.35.1")),
    ("compose_version", "junk", lambda w: setattr(w, "compose_version", CANARY)),
    ("engine_version", "old", lambda w: setattr(w, "engine_version", "27.5.1")),
    ("gate_running", "unhealthy", lambda w: setattr(w, "gate_healthy", False)),
    (
        "gate_running",
        "stopped",
        lambda w: w.containers["gate"]["State"].update(Running=False),
    ),
    (
        "investigation_network",
        "default-gateway",
        lambda w: w.networks[NET].pop("Options"),
    ),
    (
        "investigation_network",
        "nat",
        lambda w: w.networks[NET].update(
            Options={"com.docker.network.bridge.gateway_mode_ipv4": "nat"}
        ),
    ),
    (
        "investigation_network",
        "not-internal",
        lambda w: w.networks[NET].update(Internal=False),
    ),
    (
        "investigation_network",
        "ipv6",
        lambda w: w.networks[NET].update(EnableIPv6=True),
    ),
    (
        "investigation_network",
        "overlay",
        lambda w: w.networks[NET].update(Driver="overlay"),
    ),
    ("membership", "intruder", _intruder),
    ("membership", "stopped-intruder", _stopped_intruder),
    (
        "membership",
        "runtime-stopped",
        lambda w: w.containers["runtime"]["State"].update(Running=False),
    ),
    ("gate_networks", "third", lambda w: w.attach("gate", "other")),
    ("gate_networks", "orchestrator-on-it", lambda w: w.attach("orch", NET)),
    ("gate_networks", "duplicate-service", _second_orchestrator),
    (
        "gate_networks",
        "llm-stopped",
        lambda w: w.containers["llm"]["State"].update(Running=False),
    ),
    (
        "gate_peers",
        "swapped",
        lambda w: setattr(
            w,
            "peers",
            "192.0.2.0/24 foundry;\n198.51.100.0/24 investigation;\n",
        ),
    ),
    (
        "gate_peers",
        "stale-subnet",
        lambda w: w.networks[NET]["IPAM"].update(Config=[{"Subnet": "203.0.113.0/24"}]),
    ),
    (
        "gate_upstreams",
        "redirected",
        lambda w: w.set_env("gate", "RUNTIME_URL", f"http://{CANARY}:1"),
    ),
    ("published_ports", "all-v4", lambda w: _ports(w, "orch", "0.0.0.0")),
    ("published_ports", "all-v6", lambda w: _ports(w, "orch", "::")),
    ("published_ports", "unspecified", lambda w: _ports(w, "llm", "")),
    ("published_ports", "lan", lambda w: _ports(w, "orch", "192.0.2.7")),
    ("published_ports", "gate-loopback", lambda w: _ports(w, "gate", "127.0.0.1")),
    ("published_ports", "stopped-wide", _stopped_but_configured_wide),
    (
        "published_ports",
        "host-network",
        lambda w: w.containers["llm"]["HostConfig"].update(NetworkMode="host"),
    ),
    (
        "release_identity",
        "other-release",
        lambda w: w.containers["gate"]["Config"]["Labels"].update(
            {P.REVISION_LABEL: "b" * 40}
        ),
    ),
    (
        "release_identity",
        "unknown",
        lambda w: [
            c["Config"]["Labels"].update({P.REVISION_LABEL: "unknown"})
            for c in w.containers.values()
        ],
    ),
    (
        "token_volume",
        "supplied",
        lambda w: w.set_env("llm", "LLM_GATEWAY_TOKEN", CALLER_TOKEN),
    ),
    (
        "token_volume",
        "wrong-dir",
        lambda w: w.set_env("llm", "LLM_GATEWAY_TOKEN_DIR", "/tmp/x"),
    ),
    (
        "token_volume",
        "supplied-only-inside-the-service",
        lambda w: setattr(w, "supplied_in_service", True),
    ),
    ("token_volume", "no-mount", lambda w: w.containers["llm"].update(Mounts=[])),
    (
        "token_volume",
        "bind-mount",
        lambda w: w.containers["llm"].update(Mounts=[_mount(Type="bind")]),
    ),
    (
        "capture_off",
        "on",
        lambda w: w.set_env("llm", "LLM_PROVIDER_CAPTURE_DIR", "/runtime/capture"),
    ),
    (
        "capture_off",
        "only-inside-the-service",
        lambda w: setattr(w, "capture_in_service", True),
    ),
    (
        "capture_off",
        "undeterminable",
        lambda w: setattr(w, "capture_in_service", None),
    ),
    (
        "distinct_credentials",
        "runtime-is-caller",
        lambda w: _same(w, "runtime", "caller"),
    ),
    (
        "distinct_credentials",
        "runtime-is-admin",
        lambda w: _same(w, "runtime", "admin"),
    ),
    ("distinct_credentials", "admin-is-caller", lambda w: _same(w, "admin", "caller")),
    ("distinct_credentials", "no-admin", lambda w: setattr(w, "admin", None)),
    ("distinct_credentials", "no-caller", lambda w: setattr(w, "caller", None)),
    (
        "distinct_credentials",
        "no-runtime",
        lambda w: w.set_env("orch", "INVESTIGATION_SERVICE_TOKEN", None),
    ),
    (
        "policy_gate_environment",
        "fewer",
        lambda w: w.set_env("gate", "GATE_PERMITTED_REPO_IDS", REPO),
    ),
    (
        "policy_gate_environment",
        "empty",
        lambda w: w.set_env("gate", "GATE_PERMITTED_REPO_IDS", ""),
    ),
    (
        "policy_gate_keys",
        "fewer",
        lambda w: setattr(w, "keys", f"# keys\n{REPO} 1;\n"),
    ),
    ("policy_gate_keys", "deny-all", lambda w: setattr(w, "keys", "# keys\n")),
    (
        "gate_forwarding",
        "stale",
        lambda w: setattr(w, "forward", "# Evidence forwarding\n" + P.PASS_FORWARD),
    ),
    ("evidence_enforcement", "not-refused", lambda w: setattr(w, "enforced", False)),
    (
        "policy_runtime_environment",
        "divergent",
        lambda w: w.set_env("runtime", "PERIAGENT_REPO_IDS", M.HUNDRED[2]),
    ),
    (
        "policy_runtime_environment",
        "absent",
        lambda w: w.set_env("runtime", "PERIAGENT_REPO_IDS", None),
    ),
    (
        "policy_runtime_environment",
        "mealie",
        lambda w: w.set_env("runtime", "PERIAGENT_MEALIE_REPO_ID", REPO),
    ),
    (
        "policy_capabilities",
        "fewer",
        lambda w: w.capabilities.update(ids=[REPO]),
    ),
    (
        "policy_capabilities",
        "more",
        lambda w: w.capabilities.update(ids=[REPO, SECOND, M.HUNDRED[2]]),
    ),
    ("policy_capabilities", "empty", lambda w: w.capabilities.update(ids=[])),
    (
        "policy_capabilities",
        "repeated",
        lambda w: w.capabilities.update(ids=[REPO, REPO, SECOND]),
    ),
    (
        "policy_capabilities",
        "not-per-request",
        lambda w: w.capabilities.update(per_request=False),
    ),
    *[
        (
            "policy_capabilities",
            code,
            lambda w, code=code: setattr(w, "capabilities", {"error": code}),
        )
        for code in P.CAPABILITY_ERRORS
    ],
    (
        "policy_capabilities",
        "unexpected-error",
        lambda w: setattr(w, "capabilities", {"error": CANARY}),
    ),
    (
        "orchestrator_url",
        "direct",
        lambda w: w.set_env("orch", "INVESTIGATION_SERVICE_URL", f"http://{CANARY}"),
    ),
    (
        "runtime_network",
        "raw",
        lambda w: w.containers["runtime"]["HostConfig"].update(CapDrop=None),
    ),
    (
        "runtime_network",
        "privileged",
        lambda w: w.containers["runtime"]["HostConfig"].update(Privileged=True),
    ),
    (
        "runtime_network",
        "net-admin",
        lambda w: w.containers["runtime"]["HostConfig"].update(CapAdd=["NET_ADMIN"]),
    ),
    (
        "runtime_network",
        "gateway",
        lambda w: P.networks(w.containers["runtime"])[NET].update(Gateway="192.0.2.1"),
    ),
    (
        "runtime_network",
        "endpoint-sysctls",
        lambda w: P.networks(w.containers["runtime"])[NET].update(
            DriverOpts={
                "com.docker.network.endpoint.sysctls": (
                    "net.ipv6.conf.IFNAME.disable_ipv6=0"
                )
            }
        ),
    ),
    (
        "runtime_network",
        "link-local-without-inspect-hint",
        lambda w: setattr(
            w, "inet6", w.inet6 + "fe800000000000000000000000000001 02 40 20 80 eth0\n"
        ),
    ),
    ("runtime_network", "unreadable", lambda w: setattr(w, "inet6", None)),
    ("runtime_network", "empty", lambda w: setattr(w, "inet6", "")),
    ("runtime_network", "malformed", lambda w: setattr(w, "inet6", "bad lo")),
    ("runtime_network", "second", lambda w: w.attach("runtime", GENERAL)),
    ("runtime_network", "no-alias", lambda w: w.attach("runtime", NET, ["other"])),
    ("runtime_network", "publishes", lambda w: _ports(w, "runtime", "127.0.0.1")),
    (
        "runtime_token_mount",
        "writable",
        lambda w: w.containers["runtime"]["Mounts"][0].update(RW=True),
    ),
    (
        "runtime_token_mount",
        "missing",
        lambda w: w.containers["runtime"].update(Mounts=[]),
    ),
    (
        "runtime_token_mount",
        "other-volume",
        lambda w: w.containers["runtime"]["Mounts"][0].update(Name="other"),
    ),
    (
        "runtime_token_mount",
        "env-token",
        lambda w: w.set_env("runtime", "LLM_GATEWAY_TOKEN", CALLER_TOKEN),
    ),
    (
        "runtime_token_mount",
        "no-dir",
        lambda w: w.set_env("runtime", "LLM_GATEWAY_TOKEN_DIR", None),
    ),
]


# False passes found in independent review (2026-12-16): each of these exited 0.
EXTRA = M.HUNDRED[2]


def _overlapping(world, investigation, general="198.51.100.0/24", *, listed=None):
    """Two Docker subnets that overlap, with a peers file that matches them."""
    world.networks[NET]["IPAM"]["Config"] = [{"Subnet": investigation}]
    world.networks[GENERAL]["IPAM"]["Config"] = [{"Subnet": general}]
    world.peers = f"{investigation} investigation;\n{general} foundry;\n"


FALSE_PASSES: list[tuple[str, str, Any]] = [
    # The generated keys are included in an nginx `map`: any further line widens it.
    (
        "policy_gate_keys",
        "indented-extra-directive",
        lambda w: setattr(w, "keys", w.keys + f"    {EXTRA} 1;\n"),
    ),
    (
        "policy_gate_keys",
        "tab-indented-extra-directive",
        lambda w: setattr(w, "keys", w.keys + f"\t{EXTRA} 1;\n"),
    ),
    (
        "policy_gate_keys",
        "extra-directive-altered-whitespace",
        lambda w: setattr(w, "keys", w.keys + f"{EXTRA}  1;\n"),
    ),
    (
        "policy_gate_keys",
        "extra-directive",
        lambda w: setattr(w, "keys", w.keys + f"{EXTRA} 1;\n"),
    ),
    (
        "policy_gate_keys",
        "extra-comment",
        lambda w: setattr(w, "keys", w.keys + "# anything\n"),
    ),
    (
        "policy_gate_keys",
        "blank-line",
        lambda w: setattr(w, "keys", w.keys + "\n"),
    ),
    (
        "policy_gate_keys",
        "indented-listed-entry",
        lambda w: setattr(w, "keys", w.keys.replace(f"{SECOND} 1;", f" {SECOND} 1;")),
    ),
    (
        "policy_gate_keys",
        "carriage-return",
        lambda w: setattr(w, "keys", w.keys.replace("\n", "\r\n")),
    ),
    (
        "policy_gate_keys",
        "no-header",
        lambda w: setattr(w, "keys", w.keys.split("\n", 1)[1]),
    ),
    (
        "policy_gate_keys",
        "not-in-gate-order",
        lambda w: setattr(
            w, "keys", f"# Validated repository keys\n{SECOND} 1;\n{REPO} 1;\n"
        ),
    ),
    (
        "policy_gate_keys",
        "no-final-newline",
        lambda w: setattr(w, "keys", w.keys.rstrip("\n")),
    ),
    # The generated peers are included in an nginx `geo`: any further line trusts more.
    (
        "gate_peers",
        "indented-extra-peer",
        lambda w: setattr(w, "peers", w.peers + "    203.0.113.0/24 investigation;\n"),
    ),
    (
        "gate_peers",
        "extra-peer",
        lambda w: setattr(w, "peers", w.peers + "203.0.113.0/24 foundry;\n"),
    ),
    (
        "gate_peers",
        "altered-whitespace",
        lambda w: setattr(
            w, "peers", w.peers.replace(" investigation;", "  investigation;")
        ),
    ),
    (
        "gate_peers",
        "comment",
        lambda w: setattr(w, "peers", "# note\n" + w.peers),
    ),
    (
        "gate_peers",
        "carriage-return",
        lambda w: setattr(w, "peers", w.peers.replace("\n", "\r\n")),
    ),
    (
        "gate_peers",
        "wrong-order",
        lambda w: setattr(
            w, "peers", "198.51.100.0/24 foundry;\n192.0.2.0/24 investigation;\n"
        ),
    ),
    # Overlapping subnets whose generated entries match them were accepted.
    (
        "gate_peers",
        "overlapping-subnets-matching-entries",
        lambda w: _overlapping(w, "198.51.100.0/25"),
    ),
    (
        "gate_peers",
        "identical-subnets",
        lambda w: _overlapping(w, "198.51.100.0/24"),
    ),
    (
        "gate_peers",
        "investigation-contains-general",
        lambda w: _overlapping(w, "198.51.0.0/16"),
    ),
    # The model service writes the caller token into the volume.
    (
        "token_volume",
        "model-service-mount-read-only",
        lambda w: w.containers["llm"].update(Mounts=[_mount(rw=False)]),
    ),
]
REFUSALS += FALSE_PASSES


@pytest.mark.parametrize(
    "check, change",
    [(c, f) for c, _, f in REFUSALS],
    ids=[f"{c}-{n}" for c, n, _ in REFUSALS],
)
def test_each_fault_is_refused_by_name(tmp_path, check, change):
    world = World()
    change(world)
    code, output = _run(world, _policy(tmp_path))
    assert code == 1, output
    assert _status(output)[check] == "FAIL", output
    assert "INTEGRATED PREFLIGHT FAILED" in output


@pytest.mark.parametrize("name", ["orch", "llm"])
def test_other_networks_of_the_orchestrator_and_model_service_are_allowed(
    tmp_path, name
):
    """The accepted topology forbids the investigation network for these two
    services, not a second ordinary network (a proxy, monitoring). Pinned so a
    later tightening is a decision, not an accident."""
    world = World()
    world.attach(name, "monitoring")
    code, output = _run(world, _policy(tmp_path))
    assert code == 0, output
    assert _status(output)["gate_networks"] == "PASS"
    guide = (ROOT / "DOCS/deployment/production-docker-compose.md").read_text(
        encoding="utf-8"
    )
    assert "their other networks are not restricted" in guide


@pytest.mark.parametrize("rw", [True, False])
def test_socket_mount_never_passes(tmp_path, rw):
    world = World()
    runtime = world.containers["runtime"]
    runtime["Config"]["User"] = "0"
    runtime["Mounts"].append(
        {
            "Type": "bind",
            "Source": "/var/run/docker.sock",
            "Destination": "/control",
            "RW": rw,
        }
    )
    code, output = _run(world, _policy(tmp_path))
    assert code == 1 and _status(output)["runtime_token_mount"] == "FAIL"
    assert "docker.sock" not in output


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.pop(1),
        lambda m: m.pop(2),
        lambda m: m.append(m[1]),
        lambda m: m[1].update(Destination="/config"),
        lambda m: m[1].update(RW=False),
        lambda m: m[2].update(RW=True),
        lambda m: m[1].update(Name="other_state"),
        lambda m: m[2].update(Name="other_config"),
        lambda m: m[2].update(Source="/var/run"),
        lambda m: m[0].update(Type="bind", Source="/var/run"),
        lambda m: m[1].update(Type="bind", Source="/var/run"),
        lambda m: m[2].update(Type="bind", Source="/var/run"),
    ],
)
def test_runtime_mount_substitution(tmp_path, change):
    world = World()
    change(world.containers["runtime"]["Mounts"])
    code, output = _run(world, _policy(tmp_path))
    assert code == 1 and _status(output)["runtime_token_mount"] == "FAIL"


@pytest.mark.parametrize("name", [VOLUME, "periagent_state", "periagent_config"])
def test_local_volume_cannot_alias_host_directory(tmp_path, name):
    world = World()
    world.volumes[name]["Options"] = {"type": "none", "o": "bind", "device": "/var/run"}
    code, output = _run(world, _policy(tmp_path))
    assert code == 1 and _status(output)["runtime_token_mount"] == "FAIL"


def test_config_bind_requires_independent_exact_source_and_read_only(tmp_path):
    world = World()
    config = tmp_path.resolve() / CANARY
    config.mkdir()
    mounts = world.containers["runtime"]["Mounts"]
    mounts[2] = {
        "Type": "bind",
        "Source": str(config),
        "Destination": "/config",
        "RW": False,
    }
    mounts.reverse()
    policy = _policy(tmp_path)
    assert _run(world, policy)[0] == 1
    assert _run(world, policy, runtime_config_dir=config)[0] == 0
    for change in ({"Source": "/var/run"}, {"RW": True}, {"Type": "volume"}):
        original = mounts[0].copy()
        mounts[0].update(change)
        assert _run(world, policy, runtime_config_dir=config)[0] == 1
        mounts[0] = original


def test_every_check_has_a_refusal_test():
    covered = {check for check, _, _ in REFUSALS} | {"policy_file"}
    assert set(ALL_CHECKS) == covered


# --- no repository list (spec 030) ----------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        f"OTHER={CANARY}\n",
        f"#PERIAGENT_REPO_IDS={REPO}\n",
        "PERIAGENT_REPO_IDS=\n",
        "PERIAGENT_REPO_IDS=*\n",
        "PERIAGENT_REPO_IDS='*'\n",
    ],
    ids=["no-file", "empty", "unassigned", "commented", "blank", "star", "quoted"],
)
@pytest.mark.parametrize("setting", ["", "*"], ids=["empty", "star"])
def test_a_deployment_with_no_list_passes(tmp_path, text, setting):
    policy = None if text is None else _policy(tmp_path, text)
    code, output = _run(World().without_list(setting), policy)
    assert code == 0, output
    assert "repository list: none" in output


@pytest.mark.parametrize("text", [None, "PERIAGENT_REPO_IDS=\n"])
def test_a_listed_deployment_fails_when_the_operator_has_no_list(tmp_path, text):
    policy = None if text is None else _policy(tmp_path, text)
    code, output = _run(World(), policy)
    assert code == 1, output
    assert _status(output)["policy_gate_environment"] == "FAIL"


@pytest.mark.parametrize(
    "check,change",
    [
        ("policy_gate_keys", lambda w: setattr(w, "keys", "# keys\n")),
        ("gate_forwarding", lambda w: setattr(w, "forward", "# Evidence forwarding\n")),
        ("evidence_enforcement", lambda w: setattr(w, "enforced", False)),
        (
            "policy_runtime_environment",
            lambda w: w.set_env("runtime", "PERIAGENT_REPO_IDS", REPO),
        ),
        ("policy_capabilities", lambda w: w.capabilities.update(ids=[REPO])),
        (
            "policy_capabilities",
            lambda w: w.capabilities.update(evidence_pass=False),
        ),
        (
            "policy_capabilities",
            lambda w: w.capabilities.update(version="0.12.0-draft"),
        ),
        (
            "policy_capabilities",
            lambda w: w.capabilities.update(version="0.99.0"),
        ),
    ],
    ids=[
        "keys",
        "forwarding",
        "enforcement",
        "runtime-list",
        "capabilities-list",
        "no-pass",
        "old-contract",
        "unknown-contract",
    ],
)
def test_a_mixed_state_without_a_list_fails(tmp_path, check, change):
    world = World().without_list()
    change(world)
    code, output = _run(world, None)
    assert code == 1, output
    assert _status(output)[check] == "FAIL", output


# --- the operator policy file --------------------------------------------------


@pytest.mark.parametrize("value", M.MALFORMED_POLICIES, ids=M.MALFORMED_POLICY_IDS)
def test_the_policy_rule_refuses_what_the_gate_refuses(value):
    with pytest.raises(P.CheckFailed) as caught:
        P.parse_policy(value)
    assert REPO not in str(caught.value) and "CANARY" not in str(caught.value)


def test_the_policy_rule_accepts_one_to_a_hundred():
    assert P.parse_policy(REPO) == {REPO}
    assert len(P.parse_policy(",".join(M.HUNDRED))) == 100


@pytest.mark.parametrize(
    "text",
    [
        f"PERIAGENT_REPO_IDS='{REPO},{SECOND}'\n",
        f'export PERIAGENT_REPO_IDS="{SECOND},{REPO}"\r\nPERIAGENT_MEALIE_REPO_ID=\n',
        f"OTHER={CANARY}\nPERIAGENT_REPO_IDS={REPO},{SECOND}",
    ],
    ids=["single-quoted", "double-quoted-crlf", "other-lines"],
)
def test_accepted_policy_files(tmp_path, text):
    code, output = _run(World(), _policy(tmp_path, text))
    assert code == 0, output


@pytest.mark.parametrize(
    "text",
    [
        f"PERIAGENT_REPO_IDS={REPO},{SECOND}\nPERIAGENT_REPO_IDS={REPO}\n",
        f"PERIAGENT_REPO_IDS={REPO},{SECOND} # {CANARY}\n",
        f"PERIAGENT_REPO_IDS={CANARY}\n",
        f"PERIAGENT_REPO_IDS=*,{REPO}\n",
        f"PERIAGENT_REPO_IDS={REPO},{SECOND}\nPERIAGENT_MEALIE_REPO_ID={REPO}\n",
    ],
    ids=[
        "twice",
        "inline-comment",
        "junk",
        "star-and-id",
        "mealie",
    ],
)
def test_refused_policy_files(tmp_path, text):
    code, output = _run(World(), _policy(tmp_path, text))
    assert code == 1
    status = _status(output)
    assert status["policy_file"] == "FAIL", output
    # Nothing can be called "in agreement" with an unusable file.
    for name in ALL_CHECKS:
        if name.startswith("policy_"):
            assert status[name] == "FAIL"


@pytest.mark.parametrize("kind", ["missing", "directory", "not-utf8"])
def test_an_unreadable_policy_file_is_refused(tmp_path, kind):
    path = tmp_path / "policy.env"
    if kind == "directory":
        path.mkdir()
    elif kind == "not-utf8":
        path.write_bytes(b"\xff\xfe\x00" + CANARY.encode())
    code, output = _run(World(), path)
    assert code == 1
    assert _status(output)["policy_file"] == "FAIL"


# --- failure paths print nothing sensitive, and nothing is changed -------------


def test_an_unexpected_error_prints_only_its_type(tmp_path):
    def broken(args, stdin=None):
        raise RuntimeError(f"inspect said {CANARY}")

    lines: list[str] = []
    preflight = P.Preflight("integrated", _policy(tmp_path), docker=broken)
    assert P.run(preflight, lines.append) == 1
    output = "\n".join(lines)
    assert CANARY not in output and "RuntimeError" in output
    assert [n for n, s in _status(output).items() if s == "PASS"] == ["policy_file"]


def test_docker_output_is_returned_exactly(monkeypatch):
    """A generated file is compared whole, so no newline may be translated."""

    def fake_run(command, **kwargs):
        assert isinstance(kwargs["input"], bytes) and "text" not in kwargs
        return subprocess.CompletedProcess(command, 0, b"a\r\nb\n\xc3\xa9", b"")

    monkeypatch.setattr(P.subprocess, "run", fake_run)
    assert P.run_docker(["exec"], "x") == "a\r\nb\n\u00e9"


@pytest.mark.parametrize("failure", ["exit", "timeout", "missing"])
def test_a_failing_docker_command_leaks_nothing(monkeypatch, failure):
    def fake_run(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 60, output=CANARY, stderr=CANARY)
        if failure == "missing":
            raise FileNotFoundError(CANARY)
        return subprocess.CompletedProcess(command, 1, CANARY.encode(), CANARY.encode())

    monkeypatch.setattr(P.subprocess, "run", fake_run)
    with pytest.raises(P.CheckFailed) as caught:
        P.run_docker(["container", "inspect", "x"])
    assert CANARY not in str(caught.value)


@pytest.mark.parametrize("stage", ["infrastructure", "integrated"])
def test_only_reading_commands_are_issued(tmp_path, stage):
    world = World() if stage == "integrated" else World().without_runtime()
    _run(world, _policy(tmp_path), stage)
    for args in world.calls:
        if args[0] == "exec":
            assert _exec_parts(args)[1][0] in ("cat", "wget", "python"), args[:6]
        else:
            assert args[0] in (
                "compose",
                "version",
                "container",
                "network",
                "volume",
                "ps",
            )
            if args[0] in ("container", "network", "volume"):
                assert args[1] == "inspect"
            if args[0] == "compose":
                assert args[1] == "version"
    # The probe key travels on stdin, never on a command line.
    assert not any(CANARY in part for args in world.calls for part in args)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--stage", "integrated", "--x"],
        ["--stage", "both", "--policy-file", "x"],
    ],
)
def test_a_wrong_command_line_exits_two(argv):
    with pytest.raises(SystemExit) as caught:
        P.main(argv)
    assert caught.value.code == 2


# --- the programs run inside containers, for real ------------------------------


def _probe(program, *args, env=None, stdin="", cwd=ROOT):
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("LLM_", "INVESTIGAT", "PERIAGENT"))
    }
    done = subprocess.run(
        [sys.executable, "-B", "-c", program, *args],
        input=stdin,
        capture_output=True,
        text=True,
        env={**base, "LITELLM_LOCAL_MODEL_COST_MAP": "True", **(env or {})},
        cwd=cwd,
        timeout=120,
    )
    assert CANARY not in done.stdout + done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


KEY = "11" * 32


def _digest(value):
    return hmac.new(bytes.fromhex(KEY), value.encode(), hashlib.sha256).hexdigest()


def test_the_runtime_token_probe():
    env = {"INVESTIGATION_SERVICE_TOKEN": RUNTIME_TOKEN}
    found = _probe(P.RUNTIME_TOKEN_PROBE, env=env, stdin=KEY + "\n")
    assert found == {"runtime": _digest(RUNTIME_TOKEN)}
    assert _probe(P.RUNTIME_TOKEN_PROBE, stdin=KEY + "\n") == {"runtime": None}
    assert _probe(P.RUNTIME_TOKEN_PROBE, env=env, stdin=CANARY) == {
        "error": "probe-failed"
    }


def _gateway_probe(env):
    llm = ROOT / "llm_service"
    env = {
        "PYTHONPATH": os.pathsep.join([str(ROOT), str(llm)]),
        # Keep a developer's own .env out of this subprocess.
        "LITELLM_MODE": "PRODUCTION",
        **env,
    }
    return _probe(P.GATEWAY_SECRETS_PROBE, env=env, stdin=KEY + "\n", cwd=llm)


def test_the_gateway_probe_uses_the_services_own_resolution(tmp_path):
    token_dir, state_dir = tmp_path / "token", tmp_path / "state"
    token_dir.mkdir()
    state_dir.mkdir()
    token, admin = "t" * 43, "a" * 43
    (token_dir / "caller-token").write_text(token, encoding="ascii")
    (state_dir / "admin-secret").write_text(admin, encoding="ascii")
    env = {
        "LLM_GATEWAY_TOKEN_DIR": str(token_dir),
        "LLM_GATEWAY_STATE_DIR": str(state_dir),
    }
    # Generated files, then supplied variables, which win.
    assert _gateway_probe(env) == {
        "caller": _digest(token),
        "admin": _digest(admin),
        "capture": False,
        "supplied": False,
    }
    supplied = {
        **env,
        "LLM_GATEWAY_TOKEN": CALLER_TOKEN,
        "LLM_ADMIN_SECRET": ADMIN_SECRET,
    }
    assert _gateway_probe(supplied) == {
        "caller": _digest(CALLER_TOKEN),
        "admin": _digest(ADMIN_SECRET),
        "capture": False,
        "supplied": True,
    }
    capturing = {**env, "LLM_PROVIDER_CAPTURE_DIR": str(tmp_path / "capture")}
    assert _gateway_probe(capturing)["capture"] is True
    assert not (tmp_path / "capture").exists()


def test_the_gateway_probe_creates_nothing(tmp_path):
    env = {
        "LLM_GATEWAY_TOKEN_DIR": str(tmp_path / "token"),
        "LLM_GATEWAY_STATE_DIR": str(tmp_path / "state"),
    }
    assert _gateway_probe(env) == {
        "caller": None,
        "admin": None,
        "capture": False,
        "supplied": False,
    }
    assert list(tmp_path.iterdir()) == []


class _Server:
    """A local stand-in for the capabilities route."""

    def __init__(self, status=200, body=b"", location=None):
        seen = self.seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1/capabilities"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def _capabilities(server, token=RUNTIME_TOKEN, **env):
    return _probe(
        P.CAPABILITIES_PROBE,
        server.url,
        env={"INVESTIGATION_SERVICE_TOKEN": token, **env},
    )


def _body(ids=(REPO,), per_request: Any = True, **over):
    return json.dumps(
        {
            "contract_version": "0.12.0-draft",
            "permitted_repo_ids": list(ids),
            "features": {"per_request_repository": per_request},
            **over,
        }
    ).encode()


def test_the_capabilities_probe_reads_only_the_two_members():
    body = _body(ids=[REPO, SECOND], extra=CANARY)
    consumer = json.loads(
        (
            ROOT / "rag_orchestrator/tests/contracts/investigation_consumer.json"
        ).read_text(encoding="utf-8")
    )
    definition = consumer["definitions"]["Capabilities"]
    assert set(definition["properties"]) == {
        "contract_version",
        "permitted_repo_ids",
        "features",
    }
    assert Draft202012Validator(definition).is_valid(json.loads(body))
    with _Server(body=body) as server:
        # A proxy in the environment must not receive the token.
        found = _capabilities(server, HTTP_PROXY="http://127.0.0.1:1")
    assert found == {
        "ids": [REPO, SECOND],
        "version": "0.12.0-draft",
        "per_request": True,
        "evidence_pass": False,
    }
    assert server.seen == [("/v1/capabilities", f"Bearer {RUNTIME_TOKEN}")]


def _documented_probe():
    """The capabilities command in the release guide, as an operator runs it."""
    guide = (ROOT / "DOCS/deployment/production-docker-compose.md").read_text(
        encoding="utf-8"
    )
    found = re.findall(
        r"^docker exec <orch> python -B -c '(.*?)' (\S+)$",
        guide,
        re.M | re.S,
    )
    assert len(found) == 1, "the guide must hold exactly one capabilities command"
    return found[0]


def test_the_documented_capabilities_command_is_the_scripts_own_probe():
    """So the manual procedure has the probe's safeguards by construction:
    credential never printed, no redirect, no proxy, 256 KiB, 30 s."""
    code, url = _documented_probe()
    assert code == P.CAPABILITIES_PROBE
    assert url == P.CAPABILITIES_URL
    for safeguard in ("NoRedirect", "ProxyHandler({})", "LIMIT = 256 * 1024"):
        assert safeguard in code
    assert "signal.alarm(30)" in code and "timeout=10" in code
    assert "'" not in code, "the probe must stay embeddable in single quotes"


def test_the_documented_command_behaves_like_the_probe():
    code, _ = _documented_probe()
    with _Server(302, location="http://127.0.0.1:1/") as server:
        assert _probe(
            code, server.url, env={"INVESTIGATION_SERVICE_TOKEN": CANARY}
        ) == {"error": "refused"}
    with _Server(200, _body(ids=[REPO])) as server:
        found = _probe(
            code,
            server.url,
            env={
                "INVESTIGATION_SERVICE_TOKEN": CANARY,
                "HTTP_PROXY": "http://127.0.0.1:1",
            },
        )
    assert found == {
        "ids": [REPO],
        "version": "0.12.0-draft",
        "per_request": True,
        "evidence_pass": False,
    }


def test_the_capabilities_probe_never_follows_a_redirect():
    with _Server(body=_body()) as other:
        with _Server(302, location=other.url) as server:
            assert _capabilities(server) == {"error": "refused"}
    assert other.seen == []


@pytest.mark.parametrize(
    "status, body, error",
    [
        (401, CANARY.encode(), "unauthorized"),
        (403, CANARY.encode(), "unauthorized"),
        (503, CANARY.encode(), "refused"),
        (204, b"", "refused"),
        (200, CANARY.encode(), "unreadable"),
        (200, b"{}", "contract"),
        (200, b'{"contract_version": "0.12.0-draft"}', "unreadable"),
        (200, _body(ids=[CANARY]), "bad-shape"),
        (200, _body(ids=[REPO] * 101), "bad-shape"),
        (200, b" " * (256 * 1024) + b"{", "too-large"),
    ],
    ids=[
        "401",
        "403",
        "503",
        "204",
        "not-json",
        "no-version",
        "members-missing",
        "not-ids",
        "101-ids",
        "oversized",
    ],
)
def test_the_capabilities_probe_reports_fixed_codes(status, body, error):
    with _Server(status, body) as server:
        assert _capabilities(server) == {"error": error}


def test_the_capabilities_probe_does_not_quote_a_bad_token():
    # http.client puts a rejected header value into its exception text.
    with _Server(body=_body()) as server:
        assert _capabilities(server, token=f"{CANARY}\nx") == {"error": "unreadable"}
        assert _capabilities(server, token="  ") == {"error": "no-token"}
    assert server.seen == []


def test_truthy_is_not_true_for_per_request_repository():
    with _Server(body=_body(per_request="yes")) as server:
        assert _capabilities(server)["per_request"] is False


@pytest.mark.parametrize(
    "status, body, refused",
    [
        (403, b'{"error_code": "EVIDENCE_PASS_REFUSED"}', True),
        (403, b'{"error_code": "OTHER"}', False),
        (404, b'{"detail": "Not Found"}', False),
        (200, b"{}", False),
    ],
    ids=["refused", "another-403", "no-route", "served"],
)
def test_the_enforcement_probe(status, body, refused):
    with _Server(status, body) as server:
        assert _probe(P.ENFORCEMENT_PROBE, server.url) == {"refused": refused}
