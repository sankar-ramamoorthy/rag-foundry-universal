"""Disposable Docker lab for the investigation gate tests (spec 023, T305, T308).

Everything is created with a unique name and a label, on throw-away networks,
and removed afterwards. Nothing here touches an existing Foundry or PeriAgent
container, network or volume, and nothing leaves the machine: the networks are
local, the upstreams are mocks, and every credential is a synthetic string.

Topology (names mirror the real ones, so the gate's defaults apply unchanged):

    network "rag"  (bridge)   : mock orchestrator  alias rag_orchestrator:8000
                                mock gateway       alias llm_service:8000
                                client c-rag, the gate(s)
    network "inv"  (internal) : mock runtime       alias periagent:8088
                                client c-inv, the gate(s)
"""

import json
import os
import secrets
import subprocess
import time

from matrix import REPO
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON_IMAGE = os.environ.get("GATE_TEST_PYTHON_IMAGE", "python:3.12-alpine")
GATE_CONTEXT = Path(os.environ.get("FOUNDRY_GATE_CONTEXT", ROOT / "gate"))


def docker(*args, input=None, check=True, timeout=240):
    done = subprocess.run(
        ["docker", *args],
        input=input,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and done.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args[:3])} failed: {done.stderr[-600:]}")
    return done


def engine_available():
    try:
        return docker("info", check=False, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Lab:
    def __init__(self):
        self.id = secrets.token_hex(4)
        self.label = f"foundry-gate-test={self.id}"
        self.rag = f"fgt-{self.id}-rag"
        self.inv = f"fgt-{self.id}-inv"
        self.image = f"fgt-{self.id}-gate:test"
        self.containers = []
        self.tokens = {
            "gateway": "synthetic-gateway-token-" + secrets.token_hex(8),
            "runtime": "synthetic-runtime-token-" + secrets.token_hex(8),
        }

    # --- lifecycle ---------------------------------------------------------

    def start(self):
        docker(
            "build", "-q", "-t", self.image, "--label", self.label, str(GATE_CONTEXT)
        )
        docker("network", "create", "--label", self.label, self.rag)
        docker(
            "network",
            "create",
            "--internal",
            "-o",
            "com.docker.network.bridge.gateway_mode_ipv4=isolated",
            "--label",
            self.label,
            self.inv,
        )
        self.mock(
            "orch",
            self.rag,
            "rag_orchestrator",
            8000,
            "orchestrator",
            body_canary="CANARY_SOURCE_9f3a",
        )
        self.mock(
            "llm", self.rag, "llm_service", 8000, "llm", token=self.tokens["gateway"]
        )
        self.mock(
            "runtime",
            self.inv,
            "periagent",
            8088,
            "runtime",
            token=self.tokens["runtime"],
        )
        self.client("c-rag", self.rag)
        self.client("c-inv", self.inv)
        self.gate("gate", {}, "investigation-gate")
        self.gate(
            "gatefast",
            {"GATE_GATEWAY_READ_TIMEOUT": "3s", "GATE_FOUNDRY_SIDE_READ_TIMEOUT": "3s"},
            "gate-fast",
        )
        # No upstream exists for this one: it must still start, and answer 502.
        self.gate(
            "gatenoup",
            {
                "ORCHESTRATOR_URL": "http://no-such-orchestrator:8000",
                "LLM_SERVICE_URL": "http://no-such-llm:8000",
                "RUNTIME_URL": "http://no-such-runtime:8088",
            },
            "gate-noup",
        )

    def stop(self):
        for name in reversed(self.containers):
            docker("rm", "-f", name, check=False)
        for net in (self.rag, self.inv):
            docker("network", "rm", net, check=False)
        docker("rmi", "-f", self.image, check=False)

    def _name(self, short):
        return f"fgt-{self.id}-{short}"

    def _create(self, short, network, args, command=None, alias=None):
        name = self._name(short)
        if network == self.rag and self.image in args:
            network = (
                f"name={network},driver-opt=com.docker.network.endpoint.ifname=foundry0"
            )
        cmd = ["create", "--name", name, "--label", self.label, "--network", network]
        if alias:
            cmd += ["--network-alias", alias]
        docker(*cmd, *args, *(command or []))
        self.containers.append(name)
        return name

    def mock(self, short, network, alias, port, mock_name, token="", body_canary=""):
        env = ["-e", f"MOCK_NAME={mock_name}", "-e", f"MOCK_PORT={port}"]
        if token:
            env += ["-e", f"MOCK_TOKEN={token}"]
        if body_canary:
            env += ["-e", f"MOCK_BODY_CANARY={body_canary}"]
        name = self._create(
            short,
            network,
            env + [PYTHON_IMAGE],
            ["python", "-u", "/mock_upstream.py"],
            alias,
        )
        docker("cp", str(HERE / "mock_upstream.py"), f"{name}:/mock_upstream.py")
        docker("start", name)
        # `docker start` returns before the mock has bound its port; a request
        # sent before then is refused and reaches no mock (#543).
        if not self.wait_for_event(short, "listening", 1):
            raise RuntimeError(f"{name} did not start listening: {self.logs(name)}")
        return name

    def client(self, short, network):
        name = self._create(short, network, [PYTHON_IMAGE], ["sleep", "3600"])
        docker("cp", str(HERE / "client.py"), f"{name}:/client.py")
        docker("start", name)
        return name

    def gate(
        self,
        short,
        env,
        alias,
        *,
        policy=REPO,
        healthy=True,
        interface="invest0",
        labels=(),
    ):
        args = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges:true"]
        for label in labels:
            args += ["--label", label]
        if policy is not None:
            args += ["-e", f"GATE_PERMITTED_REPO_IDS={policy}"]
        for key, value in env.items():
            args += ["-e", f"{key}={value}"]
        name = self._create(short, self.rag, args + [self.image], alias=alias)
        docker(
            "network",
            "connect",
            "--driver-opt",
            f"com.docker.network.endpoint.ifname={interface}",
            "--alias",
            alias,
            self.inv,
            name,
        )
        docker("start", name)
        if healthy:
            self.wait_healthy(name)
        return name

    def wait_healthy(self, name, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            done = docker(
                "exec",
                name,
                "wget",
                "-q",
                "-O",
                "/dev/null",
                "http://127.0.0.1:8082/healthz",
                check=False,
            )
            if done.returncode == 0:
                return
            time.sleep(0.5)
        raise RuntimeError(f"{name} did not become healthy: {self.logs(name)[-500:]}")

    def remove(self, short):
        name = self._name(short)
        docker("rm", "-f", name, check=False)
        if name in self.containers:
            self.containers.remove(name)

    # --- observation -------------------------------------------------------

    def full(self, short):
        return self._name(short)

    def logs(self, short_or_name):
        name = (
            short_or_name
            if short_or_name.startswith("fgt-")
            else self._name(short_or_name)
        )
        done = docker("logs", name)
        return done.stdout + done.stderr

    def events(self, short):
        out = []
        for line in self.logs(short).splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    def requests(self, *shorts):
        return [e for s in shorts for e in self.events(s) if e.get("ev") == "request"]

    def mark(self, *shorts):
        return {s: len(self.requests(s)) for s in shorts}

    def seen_since(self, mark):
        return {s: self.requests(s)[n:] for s, n in mark.items()}

    # --- traffic -----------------------------------------------------------

    def send(self, client, jobs, timeout=240):
        done = docker(
            "exec",
            "-i",
            self._name(client),
            "python",
            "/client.py",
            input=json.dumps(jobs),
            timeout=timeout,
        )
        return json.loads(done.stdout)

    def exec(self, short, *args, check=False):
        return docker("exec", self._name(short), *args, check=check)

    def inspect(self, short):
        done = docker("inspect", self._name(short))
        return json.loads(done.stdout)[0]

    def network_members(self, network):
        done = docker("network", "inspect", network)
        data = json.loads(done.stdout)[0]
        return sorted(
            c["Name"].split("-", 2)[2] for c in data["Containers"].values()
        ), data

    def ip(self, short, network):
        return self.inspect(short)["NetworkSettings"]["Networks"][network]["IPAddress"]

    def wait_for_event(self, short, event, count, seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            if len([e for e in self.events(short) if e.get("ev") == event]) >= count:
                return True
            time.sleep(0.25)
        return False

    def count_events(self, short, event):
        return len([e for e in self.events(short) if e.get("ev") == event])
