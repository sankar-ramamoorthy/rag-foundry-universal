#!/usr/bin/env python3
"""Read-only preflight for the investigation integration (spec 023, T306).

Run it on the Docker host of the deployment. It only reads: container, network
and file inspection, and one authenticated `GET /v1/capabilities` made from
inside the orchestrator container. It creates, restarts and changes nothing.
No credential or environment value is ever printed, on success or failure.

    python3 scripts/investigation_preflight.py --stage infrastructure \\
        --policy-file <operator env file>
    python3 scripts/investigation_preflight.py --stage integrated \\
        --policy-file <operator env file>

Exit codes:

    0  the integrated preflight passed: every check ran and passed
    3  the infrastructure checks passed. This is NOT an integrated preflight
       pass: the runtime has not been checked
    1  at least one check failed or could not run
    2  the command line was wrong

See DOCS/deployment/production-docker-compose.md for each check and its manual
equivalent. Standard library only.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import secrets
import subprocess
import sys
from functools import cached_property
from pathlib import Path
from typing import Any, Callable

PASSED_INTEGRATED = 0
FAILED = 1
PASSED_INFRASTRUCTURE = 3

INFRASTRUCTURE = "infrastructure"
INTEGRATED = "integrated"

MIN_COMPOSE = (2, 36)
MIN_ENGINE = (28, 0)

GATE_SERVICE = "investigation_gate"
ORCHESTRATOR_SERVICE = "rag_orchestrator"
LLM_SERVICE = "llm_service"
RUNTIME_ALIAS = "periagent"
TOKEN_MOUNT = "/gateway-token"
GATE_URL = "http://investigation-gate:8081"
CAPABILITIES_URL = GATE_URL + "/v1/capabilities"
GATE_UPSTREAMS = {
    "ORCHESTRATOR_URL": "http://rag_orchestrator:8000",
    "LLM_SERVICE_URL": "http://llm_service:8000",
    "RUNTIME_URL": "http://periagent:8088",
}
REVISION_LABEL = "org.opencontainers.image.revision"
# What the gate's startup hook (gate/policy.awk) writes, and nothing else.
KEYS_HEADER = "# Validated repository keys\n"
FORWARD_HEADER = "# Evidence forwarding\n"
# Spec 030: with no repository list, one pattern for any canonical ID, and every
# evidence read forwarded to the routes that require a per-run pass.
_HEX4 = "[0-9a-f]" * 4
ANY_REPOSITORY_KEY = (
    f'"~^{_HEX4 * 2}-{_HEX4}-{_HEX4}-{_HEX4}-{_HEX4 * 3}$" 1;\n'
)
PASS_FORWARD = (
    '"~^evidence\\." "/v1/investigation-evidence$gate_suffix";\n'
)
CONTRACTS = ("0.12.0-draft", "0.13.0-draft")
LISTED_CONTRACT = CONTRACTS[0]

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# --- programs run inside containers -------------------------------------------
# Each prints one JSON line. None prints a credential: token values are reduced
# to a keyed digest (the key arrives on stdin and lives for one run), and every
# error is a fixed code, because exception texts can quote header values.

_DIGEST = """
import hashlib, hmac, json, sys
def digest(key, value):
    value = (value or "").strip()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest() if value else None
"""

RUNTIME_TOKEN_PROBE = (
    _DIGEST
    + """
import os
try:
    key = bytes.fromhex(sys.stdin.readline().strip())
    token = os.environ.get("INVESTIGATION_SERVICE_TOKEN")
    print(json.dumps({"runtime": digest(key, token)}))
except Exception:
    print(json.dumps({"error": "probe-failed"}))
"""
)

# The model service's own resolution: the supplied variable, else the file it
# generated. Reading creates nothing (credentials.ensure() is never called).
# Capture and a supplied token are read after the import, as the service sees
# them: a library it loads can read a .env file `docker inspect` does not show.
GATEWAY_SECRETS_PROBE = (
    _DIGEST
    + """
try:
    key = bytes.fromhex(sys.stdin.readline().strip())
    import os
    from src.gateway import credentials
    def is_set(name):
        return bool(os.environ.get(name, "").strip())
    print(json.dumps({
        "caller": digest(key, credentials.caller_token()),
        "admin": digest(key, credentials.admin_secret()),
        "capture": is_set("LLM_PROVIDER_CAPTURE_DIR"),
        "supplied": is_set("LLM_GATEWAY_TOKEN"),
    }))
except Exception:
    print(json.dumps({"error": "probe-failed"}))
"""
)

# The URL is an argument so that tests can point it at a local server. No proxy,
# and no redirect: urllib would carry the Authorization header to the new host.
CAPABILITIES_PROBE = r"""
import json, os, re, signal, sys, urllib.error, urllib.request

LIMIT = 256 * 1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def read(url):
    token = os.environ.get("INVESTIGATION_SERVICE_TOKEN", "")
    if not token.strip():
        return {"error": "no-token"}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token, "Accept-Encoding": "identity"})
    try:
        with opener.open(request, timeout=10) as response:
            if response.status != 200:
                return {"error": "refused"}
            body = response.read(LIMIT + 1)
    except urllib.error.HTTPError as exc:
        return {"error": "unauthorized" if exc.code in (401, 403) else "refused"}
    if len(body) > LIMIT:
        return {"error": "too-large"}
    data = json.loads(body.decode("utf-8"))
    ids = data.get("permitted_repo_ids")
    uuid = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    if "permitted_repo_ids" in data and (
            not isinstance(ids, list) or len(ids) > 100 or not all(
            isinstance(i, str) and re.fullmatch(uuid, i) for i in ids)):
        return {"error": "bad-shape"}
    version = data.get("contract_version")
    if version not in ("0.12.0-draft", "0.13.0-draft"):
        return {"error": "contract"}
    features = data["features"]
    return {"ids": ids, "version": version,
            "per_request": features.get("per_request_repository") is True,
            "evidence_pass": features.get("evidence_pass") is True}

try:
    if hasattr(signal, "alarm"):
        signal.alarm(30)
    print(json.dumps(read(sys.argv[1])))
except Exception:
    print(json.dumps({"error": "unreadable"}))
"""

# Asks the orchestrator, from inside its container, for an evidence read with no
# pass. Only the fact of the refusal is printed.
ENFORCEMENT_PROBE = r"""
import json, sys, urllib.error, urllib.request

try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        opener.open(sys.argv[1], timeout=10)
        refused = False
    except urllib.error.HTTPError as exc:
        body = json.loads(exc.read(4096).decode("utf-8"))
        refused = exc.code == 403 and body.get("error_code") == "EVIDENCE_PASS_REFUSED"
    print(json.dumps({"refused": refused}))
except Exception:
    print(json.dumps({"error": "unreadable"}))
"""
ENFORCEMENT_URL = (
    "http://127.0.0.1:8000/v1/investigation-evidence/repos/"
    "00000000-0000-0000-0000-000000000000/orient"
)

CAPABILITY_ERRORS = {
    "no-token": "the orchestrator has no investigation service token",
    "unauthorized": "the runtime refused the orchestrator's token",
    "refused": "the runtime did not answer 200",
    "too-large": "the answer is larger than 256 KiB",
    "bad-shape": "permitted_repo_ids is not a list of at most 100 repository IDs",
    "unreadable": "the runtime could not be reached or its answer could not be read",
    "contract": "the runtime's contract version is not one Foundry accepts",
}


class CheckFailed(Exception):
    """Its text is printed, so it must never carry a value read from anywhere."""


def require(condition: object, reason: str) -> None:
    if not condition:
        raise CheckFailed(reason)


def run_docker(args: list[str], stdin: str | None = None) -> str:
    """One docker command. Its output is returned to the caller and never
    printed: inspect output holds every environment value of a container."""
    try:
        # Bytes in and out: a generated file is compared exactly, so a stray
        # carriage return must not be translated away.
        done = subprocess.run(
            ["docker", *args],
            input=None if stdin is None else stdin.encode("utf-8"),
            capture_output=True,
            timeout=60,
        )
    except FileNotFoundError:
        raise CheckFailed("the docker command is not available") from None
    except subprocess.TimeoutExpired:
        raise CheckFailed(f"docker {args[0]} timed out") from None
    require(done.returncode == 0, f"docker {args[0]} failed")
    return done.stdout.decode("utf-8", "replace")


def parse_policy(value: str) -> frozenset[str]:
    """The same rule as the gate's gate/policy.awk, and at least one ID."""
    ids = value.split(",")
    require(
        value and len(ids) <= 100 and all(_UUID.fullmatch(i) for i in ids),
        "not 1 to 100 lowercase repository UUIDs separated by commas",
    )
    require(len(set(ids)) == len(ids), "a repository ID is listed twice")
    return frozenset(ids)


def parse_setting(value: str) -> frozenset[str] | None:
    """None for no list (empty or "*"), else the list, as the gate reads it."""
    return None if value in ("", "*") else parse_policy(value)


def read_policy_file(path: Path) -> frozenset[str] | None:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise CheckFailed("the operator policy file cannot be read") from None
    values: dict[str, list[str]] = {
        "PERIAGENT_REPO_IDS": [],
        "PERIAGENT_MEALIE_REPO_ID": [],
    }
    for line in text.splitlines():
        found = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=(.*)$", line)
        if found and found.group(1) in values:
            value = found.group(2)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[found.group(1)].append(value)
    assigned = values["PERIAGENT_REPO_IDS"]
    require(len(assigned) <= 1, "PERIAGENT_REPO_IDS is assigned more than once")
    require(
        not any(values["PERIAGENT_MEALIE_REPO_ID"]),
        "PERIAGENT_MEALIE_REPO_ID must be unset or empty",
    )
    return parse_setting(assigned[0]) if assigned else None


def environment(container: dict) -> dict[str, str]:
    pairs = (item.partition("=") for item in container["Config"].get("Env") or [])
    return {name: value for name, _, value in pairs}


def labels(container: dict) -> dict[str, str]:
    return container["Config"].get("Labels") or {}


def networks(container: dict) -> dict[str, Any]:
    return container["NetworkSettings"].get("Networks") or {}


def published(container: dict) -> list[str]:
    """The host address of every published port: actual bindings while the
    container runs, configured ones otherwise."""
    bindings = (
        container["NetworkSettings"].get("Ports")
        if container["State"].get("Running")
        else container["HostConfig"].get("PortBindings")
    )
    return [
        b.get("HostIp", "") for items in (bindings or {}).values() for b in items or []
    ]


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def version_at_least(text: str, minimum: tuple[int, int], name: str) -> None:
    found = re.match(r"\s*v?(\d+)\.(\d+)", text)
    if not found:
        raise CheckFailed(f"the {name} version cannot be read")
    actual = (int(found.group(1)), int(found.group(2)))
    require(
        actual >= minimum,
        f"{name} {actual[0]}.{actual[1]} is older than {minimum[0]}.{minimum[1]}",
    )


class Preflight:
    def __init__(
        self,
        stage: str,
        policy_file: Path | None = None,
        *,
        gate: str = "investigation-gate",
        network: str = "foundry-investigation",
        volume: str = "foundry-gateway-token",
        runtime_project: str = "periagent",
        runtime_config_dir: Path | None = None,
        docker: Callable[..., str] = run_docker,
    ):
        self.stage, self.policy_file = stage, policy_file
        self.gate_name, self.network_name, self.volume = gate, network, volume
        self.runtime_project = runtime_project
        self.runtime_config_dir = runtime_config_dir
        self.docker = docker

    # --- what is read -----------------------------------------------------

    def inspect(self, *ids: str) -> list[dict]:
        return json.loads(self.docker(["container", "inspect", *ids]))

    def list_ids(self, filter_: str) -> list[str]:
        return self.docker(
            ["ps", "-a", "-q", "--no-trunc", "--filter", filter_]
        ).split()

    def network(self, name: str) -> dict:
        return json.loads(self.docker(["network", "inspect", name]))[0]

    def probe(self, container: dict, code: str, *args: str, stdin: str = "") -> dict:
        out = self.docker(
            ["exec", "-i", "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True", container["Id"]]
            + ["python", "-B", "-c", code, *args],
            stdin,
        )
        try:
            result = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise CheckFailed("a probe inside a container gave no readable answer")
        require(isinstance(result, dict), "a probe gave an unexpected answer")
        return result

    @cached_property
    def gate(self) -> dict:
        (container,) = self.inspect(self.gate_name)
        require(
            labels(container).get("com.docker.compose.service") == GATE_SERVICE,
            "the gate container is not the Compose investigation_gate service",
        )
        return container

    @cached_property
    def project(self) -> list[dict]:
        name = labels(self.gate).get("com.docker.compose.project")
        require(name, "the gate has no Compose project label")
        return self.inspect(*self.list_ids(f"label=com.docker.compose.project={name}"))

    def service(self, name: str) -> dict:
        found = [
            c
            for c in self.project
            if labels(c).get("com.docker.compose.service") == name
            and labels(c).get("com.docker.compose.oneoff", "False") != "True"
        ]
        require(len(found) == 1, f"there is not exactly one {name} container")
        require(found[0]["State"].get("Running"), f"{name} is not running")
        return found[0]

    @cached_property
    def members(self) -> list[dict]:
        """Every container attached to the investigation network, running or not."""
        ids = self.list_ids(f"network={self.network_name}")
        attached = self.inspect(*ids) if ids else []
        return [c for c in attached if self.network_name in networks(c)]

    @cached_property
    def runtime(self) -> dict:
        others = [c for c in self.members if c["Id"] != self.gate["Id"]]
        require(
            len(others) == 1 and len(self.members) == 2,
            "the investigation network does not hold exactly the gate and one runtime",
        )
        require(others[0]["State"].get("Running"), "the runtime is not running")
        return others[0]

    @cached_property
    def general_network(self) -> str:
        names = set(networks(self.gate))
        require(
            self.network_name in names and len(names) == 2,
            "the gate is not on exactly the investigation and general networks",
        )
        (general,) = names - {self.network_name}
        return general

    @cached_property
    def operator_policy(self) -> frozenset[str] | None:
        """The operator's list; None when the operator configures none."""
        if self.policy_file is None:
            return None
        return read_policy_file(self.policy_file)

    def agrees(self, ids: frozenset[str] | None) -> None:
        expected = self.operator_policy
        if expected is None:
            require(ids is None, "it has a repository list and the operator has none")
            return
        if ids is None:
            raise CheckFailed("it has no repository list and the operator has one")
        require(
            ids == expected,
            "it differs from the operator policy file "
            f"({len(expected - ids)} missing, {len(ids - expected)} additional)",
        )

    # --- compatibility ----------------------------------------------------

    def check_compose_version(self):
        out = self.docker(["compose", "version", "--short"])
        version_at_least(out, MIN_COMPOSE, "Docker Compose")

    def check_engine_version(self):
        out = self.docker(["version", "--format", "{{.Server.Version}}"])
        version_at_least(out, MIN_ENGINE, "Docker Engine")

    # --- topology ---------------------------------------------------------

    def check_gate_running(self):
        require(self.gate["State"].get("Running"), "the gate is not running")
        self.docker(
            ["exec", self.gate["Id"], "wget", "-q", "-O", "/dev/null"]
            + ["http://127.0.0.1:8082/healthz"]
        )

    def check_investigation_network(self):
        data = self.network(self.network_name)
        require(data.get("Internal") is True, "the network is not internal")
        require(data.get("Driver") == "bridge", "the network is not a bridge network")
        require(not data.get("EnableIPv6"), "the network has IPv6 enabled")
        require(
            (data.get("Options") or {}).get(
                "com.docker.network.bridge.gateway_mode_ipv4"
            )
            == "isolated",
            "the investigation bridge lacks isolated IPv4 gateway mode",
        )

    def check_membership(self):
        if self.stage == INTEGRATED:
            require(self.runtime, "there is no runtime")
            return
        require(
            [c["Id"] for c in self.members] == [self.gate["Id"]],
            "something other than the gate is attached to the investigation network",
        )

    def check_gate_networks(self):
        general = self.general_network
        require(
            self.network(general).get("Driver") == "bridge",
            "the general network is not a bridge network",
        )
        for name in (ORCHESTRATOR_SERVICE, LLM_SERVICE):
            attached = networks(self.service(name))
            require(general in attached, f"{name} is not on the gate's general network")
            require(
                self.network_name not in attached,
                f"{name} is on the investigation network",
            )

    def check_gate_peers(self):
        """The gate trusts exactly the two Docker subnets, which must not overlap.

        The file is included in an nginx `geo` block, so any further line would
        trust another network: it is compared whole, not searched.
        """
        subnet = {}
        for role, name in (
            ("investigation", self.network_name),
            ("foundry", self.general_network),
        ):
            found = [
                ipaddress.ip_network(item["Subnet"], strict=False)
                for item in self.network(name)["IPAM"]["Config"] or []
            ]
            require(
                len(found) == 1 and found[0].version == 4,
                f"the {role} network does not have exactly one IPv4 subnet",
            )
            subnet[role] = found[0]
        require(
            not subnet["investigation"].overlaps(subnet["foundry"]),
            "the investigation and general networks have overlapping subnets",
        )
        out = self.docker(
            ["exec", self.gate["Id"], "cat", "/etc/nginx/conf.d/peers.inc"]
        )
        expected = (
            f"{subnet['investigation']} investigation;\n{subnet['foundry']} foundry;\n"
        )
        require(
            out == expected,
            "the gate's peers file is not exactly the two Docker subnets; "
            "recreate the gate",
        )

    def check_gate_upstreams(self):
        env = environment(self.gate)
        for name, value in GATE_UPSTREAMS.items():
            require(env.get(name) == value, f"the gate's {name} is not the default")

    def check_published_ports(self):
        require(not published(self.gate), "the gate publishes a port")
        self.service(ORCHESTRATOR_SERVICE)
        for container in self.project:
            require(
                container["HostConfig"].get("NetworkMode") != "host",
                "a container of the project uses host networking",
            )
            require(
                all(is_loopback(address) for address in published(container)),
                "a port of the project is published beyond loopback",
            )

    # --- release identity -------------------------------------------------

    def check_release_identity(self):
        gate = labels(self.gate).get(REVISION_LABEL, "")
        app = labels(self.service(ORCHESTRATOR_SERVICE)).get(REVISION_LABEL, "")
        for name, value in (("gate", gate), ("orchestrator", app)):
            require(
                re.fullmatch(r"[0-9a-f]{40}", value),
                f"the {name} image is not labelled with a full commit SHA",
            )
        require(gate == app, "the gate was built from another release; rebuild it")

    # --- Foundry configuration --------------------------------------------

    def check_token_volume(self):
        llm = self.service(LLM_SERVICE)
        env = environment(llm)
        require(
            not env.get("LLM_GATEWAY_TOKEN", "").strip()
            and self.model_service.get("supplied") is False,
            "LLM_GATEWAY_TOKEN is set or could not be determined; "
            "a set value leaves the runtime without a token file",
        )
        require(
            env.get("LLM_GATEWAY_TOKEN_DIR") == TOKEN_MOUNT,
            f"LLM_GATEWAY_TOKEN_DIR is not {TOKEN_MOUNT}",
        )
        mounts = [
            m
            for m in llm.get("Mounts") or []
            if m.get("Type") == "volume"
            and m.get("Name") == self.volume
            and m.get("Destination") == TOKEN_MOUNT
        ]
        require(mounts, "the model service does not mount the token volume")
        require(
            all(m.get("RW") is True for m in mounts),
            "the model service's token mount is not writable, so it cannot "
            "write the token for the runtime",
        )

    @cached_property
    def probe_key(self) -> str:
        return secrets.token_hex(32) + "\n"

    @cached_property
    def model_service(self) -> dict:
        """What the model service's own code resolves: digests and capture."""
        return self.probe(
            self.service(LLM_SERVICE), GATEWAY_SECRETS_PROBE, stdin=self.probe_key
        )

    def check_capture_off(self):
        env = environment(self.service(LLM_SERVICE))
        require(
            not env.get("LLM_PROVIDER_CAPTURE_DIR", "").strip()
            and self.model_service.get("capture") is False,
            "operator-wide capture is on, or could not be determined "
            "(LLM_PROVIDER_CAPTURE_DIR)",
        )

    def check_distinct_credentials(self):
        runtime = self.probe(
            self.service(ORCHESTRATOR_SERVICE),
            RUNTIME_TOKEN_PROBE,
            stdin=self.probe_key,
        )
        found = {**self.model_service, **runtime}
        require("error" not in found, "the credentials could not be read")
        values = []
        for name, meaning in (
            ("runtime", "the runtime API token"),
            ("caller", "the gateway caller token"),
            ("admin", "the gateway admin secret"),
        ):
            require(found.get(name), f"{meaning} is not available")
            values.append(found[name])
        require(len(set(values)) == 3, "two of the three credentials are the same")

    # --- repository policy (FR-052, spec 030) -----------------------------

    def check_policy_file(self):
        # Raises for an unusable file. No list at all is a valid choice.
        self.operator_policy

    def gate_file(self, name: str) -> str:
        return self.docker(
            ["exec", self.gate["Id"], "cat", f"/etc/nginx/conf.d/{name}"]
        )

    def gate_setting(self) -> str:
        return environment(self.gate).get("GATE_PERMITTED_REPO_IDS", "")

    def check_policy_gate_environment(self):
        self.agrees(parse_setting(self.gate_setting()))

    def check_policy_gate_keys(self):
        """The generated file is the validated gate policy, whole and in order.

        It is included in an nginx `map` block, so any further line (indented or
        not) would admit another repository: it is compared whole, not searched.
        """
        value = self.gate_setting()
        ids = parse_setting(value)
        expected = KEYS_HEADER + (
            ANY_REPOSITORY_KEY
            if ids is None
            else "".join(f"{i} 1;\n" for i in value.split(","))
        )
        require(
            self.gate_file("repositories.inc") == expected,
            "the gate's generated keys are not exactly its validated policy; "
            "recreate the gate",
        )
        self.agrees(ids)

    def check_gate_forwarding(self):
        """With no list, evidence reads must go to the routes that need a pass."""
        ids = parse_setting(self.gate_setting())
        expected = FORWARD_HEADER + (PASS_FORWARD if ids is None else "")
        require(
            self.gate_file("forward.inc") == expected,
            "the gate does not forward evidence reads as its policy requires; "
            "rebuild and recreate the gate",
        )
        self.agrees(ids)

    def check_evidence_enforcement(self):
        answer = self.probe(
            self.service(ORCHESTRATOR_SERVICE), ENFORCEMENT_PROBE, ENFORCEMENT_URL
        )
        require(
            answer.get("refused") is True,
            "the orchestrator did not refuse an evidence read without a pass",
        )

    def check_policy_runtime_environment(self):
        env = environment(self.runtime)
        require(
            not env.get("PERIAGENT_MEALIE_REPO_ID", ""),
            "PERIAGENT_MEALIE_REPO_ID must be unset or empty in the runtime",
        )
        self.agrees(parse_setting(env.get("PERIAGENT_REPO_IDS", "")))

    def check_policy_capabilities(self):
        answer = self.probe(
            self.service(ORCHESTRATOR_SERVICE), CAPABILITIES_PROBE, CAPABILITIES_URL
        )
        if "error" in answer:
            raise CheckFailed(
                CAPABILITY_ERRORS.get(str(answer["error"]), "the request failed")
            )
        require(
            answer.get("per_request") is True,
            "features.per_request_repository is not true",
        )
        require(answer.get("version") in CONTRACTS, CAPABILITY_ERRORS["contract"])
        ids = answer.get("ids")
        if ids is None:
            require(
                answer.get("version") != LISTED_CONTRACT,
                "this contract version requires a repository list",
            )
            require(
                answer.get("evidence_pass") is True,
                "an unrestricted runtime does not declare features.evidence_pass",
            )
            self.agrees(None)
            return
        require(len(set(ids)) == len(ids), "a repository ID is listed twice")
        self.agrees(frozenset(ids))

    # --- the runtime's attachment -----------------------------------------

    def check_orchestrator_url(self):
        env = environment(self.service(ORCHESTRATOR_SERVICE))
        require(
            env.get("INVESTIGATION_SERVICE_URL") == GATE_URL,
            f"INVESTIGATION_SERVICE_URL is not {GATE_URL}",
        )

    def check_runtime_network(self):
        attached = networks(self.runtime)
        require(
            set(attached) == {self.network_name},
            "the runtime is attached to another network",
        )
        # Route checks assume ordinary sockets. Raw frames can bypass IP routing.
        host = self.runtime["HostConfig"]
        dropped = {c.upper().removeprefix("CAP_") for c in host.get("CapDrop") or []}
        require(
            host.get("Privileged") is False
            and not host.get("CapAdd")
            and bool(dropped.intersection({"ALL", "NET_RAW"})),
            "runtime must drop NET_RAW, be unprivileged and add no capabilities",
        )
        endpoint = attached[self.network_name]
        require(
            not any(
                endpoint.get(k) for k in ("Gateway", "IPv6Gateway", "GlobalIPv6Address")
            ),
            "unexpected runtime gateway or IPv6 address",
        )
        # Endpoint sysctls can enable link-local IPv6 without a global
        # address or a HostConfig.Sysctls entry. Check effective state too.
        require(
            "com.docker.network.endpoint.sysctls"
            not in (endpoint.get("DriverOpts") or {}),
            "the runtime endpoint overrides sysctls",
        )
        rows = self.docker(
            ["exec", self.runtime["Id"], "cat", "/proc/net/if_inet6"]
        ).splitlines()
        require(
            rows
            and all(
                re.fullmatch(r"[0-9a-f]{32}(?:\s+[0-9a-f]+){4}\s+lo", row)
                for row in rows
            ),
            "cannot confirm loopback-only IPv6 in the runtime",
        )
        names = (endpoint.get("Aliases") or []) + (endpoint.get("DNSNames") or [])
        require(RUNTIME_ALIAS in names, f"the runtime has no {RUNTIME_ALIAS} alias")
        require(not published(self.runtime), "the runtime publishes a port")

    def check_runtime_token_mount(self):
        # Pin sources independently of runtime labels and environment.
        mounts = self.runtime.get("Mounts") or []
        by_target = {m.get("Destination"): m for m in mounts}
        require(
            len(mounts) == 3
            and set(by_target) == {TOKEN_MOUNT, "/state", "/config"}
            and not self.runtime["HostConfig"].get("Tmpfs"),
            "expected exactly the runtime token, state and config mounts",
        )
        sources = {
            TOKEN_MOUNT: self.volume,
            "/state": f"{self.runtime_project}_state",
        }
        directory = self.runtime_config_dir
        if directory is None:
            sources["/config"] = f"{self.runtime_project}_config"
        else:
            config = by_target["/config"]
            require(
                config.get("Type") == "bind"
                and config.get("RW") is False
                and directory.is_absolute()
                and directory.resolve(strict=True) == directory
                and directory.is_dir()
                and directory != Path(directory.anchor)
                and directory != Path("/run")
                and not (directory / "docker.sock").exists()
                and config.get("Source") == str(directory),
                "expected the approved read-only config directory",
            )

        # A local volume can itself be a bind via driver options.
        require(len(set(sources.values())) == len(sources), "runtime volumes alias")
        volumes = json.loads(self.docker(["volume", "inspect", *sources.values()]))
        metadata = {v["Name"]: v for v in volumes}
        for target, name in sources.items():
            mount = by_target[target]
            volume = metadata.get(name, {})
            require(
                mount.get("Type") == "volume"
                and mount.get("Name") == name
                and mount.get("RW") is (target == "/state")
                and volume.get("Driver") == "local"
                and volume.get("Options") in (None, {})
                and bool(volume.get("Mountpoint"))
                and mount.get("Source") == volume["Mountpoint"],
                f"unexpected volume source, type or access at {target}",
            )
        env = environment(self.runtime)
        require(
            env.get("LLM_GATEWAY_TOKEN_DIR") == TOKEN_MOUNT
            and not env.get("LLM_GATEWAY_TOKEN", "").strip(),
            "the runtime does not read the token from the mounted file only",
        )


# (identifier, what it asserts, needs the runtime)
CHECKS: tuple[tuple[str, str, bool], ...] = (
    ("compose_version", "Docker Compose is 2.36 or later", False),
    ("engine_version", "Docker Engine is 28 or later", False),
    ("gate_running", "the gate is running and healthy", False),
    (
        "investigation_network",
        "internal IPv4 bridge with isolated gateway mode",
        False,
    ),
    ("membership", "only the expected containers are on that network", False),
    ("gate_networks", "the gate joins it and the general network", False),
    ("gate_peers", "the gate trusts exactly those two, disjoint, subnets", False),
    ("gate_upstreams", "the gate forwards to the default upstreams", False),
    ("published_ports", "no port beyond loopback, none on the gate", False),
    ("release_identity", "gate and orchestrator are the same release", False),
    ("token_volume", "the model service can write the token volume", False),
    ("capture_off", "operator-wide capture is off", False),
    ("distinct_credentials", "runtime token, caller token, admin secret differ", False),
    ("policy_file", "the operator's repository setting is valid", False),
    ("policy_gate_environment", "gate environment agrees with the policy", False),
    ("policy_gate_keys", "gate's generated keys are its policy, exactly", False),
    ("gate_forwarding", "gate forwards evidence reads as its policy requires", False),
    ("evidence_enforcement", "orchestrator refuses a read without a pass", False),
    ("policy_runtime_environment", "runtime environment agrees with the policy", True),
    ("policy_capabilities", "runtime capabilities agree with the policy", True),
    ("orchestrator_url", "the orchestrator reaches the runtime through the gate", True),
    ("runtime_network", "the runtime is only on the investigation network", True),
    (
        "runtime_token_mount",
        "only approved runtime token, state and config mounts",
        True,
    ),
)


def run(preflight: Preflight, out: Callable[[str], None] = print) -> int:
    integrated = preflight.stage == INTEGRATED
    out(f"Investigation preflight, stage: {preflight.stage}")
    out(
        f"  gate={preflight.gate_name} network={preflight.network_name} "
        f"volume={preflight.volume}"
    )
    try:
        mode = "none" if preflight.operator_policy is None else "configured"
    except CheckFailed:
        mode = "unreadable"
    out(f"  repository list: {mode}")
    failed = ran = 0
    for name, meaning, needs_runtime in CHECKS:
        if needs_runtime and not integrated:
            out(f"NOT RUN {name}: {meaning} (integrated stage only)")
            continue
        ran += 1
        try:
            getattr(preflight, f"check_{name}")()
        except CheckFailed as exc:
            failed += 1
            out(f"FAIL    {name}: {meaning} -- {exc}")
        except Exception as exc:  # the type only: a message can quote a value
            failed += 1
            out(f"FAIL    {name}: {meaning} -- could not run ({type(exc).__name__})")
        else:
            out(f"PASS    {name}: {meaning}")
    label = "INTEGRATED PREFLIGHT" if integrated else "INFRASTRUCTURE CHECKS"
    if failed:
        out(f"RESULT: {label} FAILED ({failed} of {ran} did not pass)")
        return FAILED
    if integrated:
        out(f"RESULT: INTEGRATED PREFLIGHT PASSED ({ran} of {ran})")
        return PASSED_INTEGRATED
    out(
        f"RESULT: INFRASTRUCTURE CHECKS PASSED ({ran} of {ran}). This is NOT an "
        "integrated preflight pass: do not enable investigation on this result."
    )
    return PASSED_INFRASTRUCTURE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only investigation preflight (spec 023, T306).",
        allow_abbrev=False,
    )
    parser.add_argument("--stage", required=True, choices=[INFRASTRUCTURE, INTEGRATED])
    parser.add_argument(
        "--policy-file",
        type=Path,
        help="the operator's env file that supplies PERIAGENT_REPO_IDS; "
        "leave out when no repository list is configured",
    )
    parser.add_argument("--gate", default="investigation-gate")
    parser.add_argument("--network", default="foundry-investigation")
    parser.add_argument("--volume", default="foundry-gateway-token")
    parser.add_argument(
        "--runtime-project",
        default="periagent",
        help="expected PeriAgent Compose project for state and config",
    )
    parser.add_argument(
        "--runtime-config-dir",
        type=Path,
        help="approved absolute directory instead of the config volume",
    )
    args = parser.parse_args(argv)
    return run(
        Preflight(
            args.stage,
            args.policy_file,
            gate=args.gate,
            network=args.network,
            volume=args.volume,
            runtime_project=args.runtime_project,
            runtime_config_dir=args.runtime_config_dir,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
