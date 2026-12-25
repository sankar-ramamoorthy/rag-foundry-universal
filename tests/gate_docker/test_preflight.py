"""The investigation preflight against a real Docker engine (spec 023, T306).

A disposable stand-in for a deployment: the real gate image, a mock runtime, and
Python containers for the orchestrator and the model service. The model service
carries the real gateway credential module, so credentials are resolved by the
same code as in Foundry. Every name is unique and every credential synthetic.

It shows that the script reads real `docker inspect`, network and container
output correctly. It says nothing about a real runtime or deployment.
"""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

import harness
from harness import HERE, PYTHON_IMAGE, ROOT, docker
from matrix import REPO, SECOND

SCRIPT = ROOT / "scripts" / "investigation_preflight.py"
SHA = "c" * 40
POLICY = f"{REPO},{SECOND}"
REVISION = f"org.opencontainers.image.revision={SHA}"
CANARY = "CANARY9f3a"
# Stands in for the orchestrator's refusal of an evidence read with no pass.
REFUSING = """
from http.server import BaseHTTPRequestHandler, HTTPServer
class Refuse(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"error_code": "EVIDENCE_PASS_REFUSED"}'
        self.send_response(403)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
HTTPServer(("0.0.0.0", 8000), Refuse).serve_forever()
"""
RUNTIME_TOKEN = f"synthetic-runtime-{CANARY}"
CALLER_TOKEN = (f"caller{CANARY}" + "t" * 43)[:43]
ADMIN_SECRET = (f"admin{CANARY}" + "a" * 43)[:43]


def compose_labels(project, service):
    return [
        f"com.docker.compose.project={project}",
        f"com.docker.compose.service={service}",
    ]


class Deployment:
    def __init__(self, tmp):
        self.lab = harness.Lab()
        self.project = f"fgt-{self.lab.id}"
        self.volume = f"fgt-{self.lab.id}-token"
        self.runtime_project = f"runtime-{self.lab.id}"
        self.state_volume = f"{self.runtime_project}_state"
        self.config_volume = f"{self.runtime_project}_config"
        self.config_dir = tmp.resolve() / "config"
        self.config_dir.mkdir()
        self.tmp = tmp
        self.policy = tmp / "policy.env"
        self.policy.write_text(f"PERIAGENT_REPO_IDS={POLICY}\n", encoding="utf-8")

    def start(self):
        lab = self.lab
        docker(
            "build",
            "-q",
            "-t",
            lab.image,
            "--label",
            lab.label,
            "--build-arg",
            f"GIT_SHA={SHA}",
            str(harness.GATE_CONTEXT),
        )
        docker("network", "create", "--label", lab.label, lab.rag)
        docker(
            "network",
            "create",
            "--internal",
            "-o",
            "com.docker.network.bridge.gateway_mode_ipv4=isolated",
            "--label",
            lab.label,
            lab.inv,
        )
        for volume in (self.volume, self.state_volume, self.config_volume):
            docker("volume", "create", "--label", lab.label, volume)
        self._orchestrator()
        self._model_service()
        lab.gate(
            "gate",
            {},
            "investigation-gate",
            policy=POLICY,
            labels=compose_labels(self.project, "investigation_gate"),
        )

    def stop(self):
        self.lab.stop()
        for volume in (self.volume, self.state_volume, self.config_volume):
            docker("volume", "rm", "-f", volume, check=False)

    def _service(self, short, service, alias, extra):
        args = []
        command = ["sleep", "3600"]
        if service == "rag_orchestrator":
            command = ["python", "-B", "-c", REFUSING]
        for label in [*compose_labels(self.project, service), REVISION]:
            args += ["--label", label]
        return self.lab._create(
            short,
            self.lab.rag,
            [*args, *extra, PYTHON_IMAGE],
            command,
            alias,
        )

    def _orchestrator(self):
        name = self._service(
            "orch",
            "rag_orchestrator",
            "rag_orchestrator",
            [
                "-e",
                f"INVESTIGATION_SERVICE_TOKEN={RUNTIME_TOKEN}",
                "-e",
                "INVESTIGATION_SERVICE_URL=http://investigation-gate:8081",
                # A loopback publication, so real port bindings are read.
                "-p",
                "127.0.0.1::8000",
            ],
        )
        docker("start", name)

    def _model_service(self):
        source = ROOT / "llm_service" / "src" / "gateway"
        tree = self.tmp / "llm"
        files = {
            "app/llm_service/src/__init__.py": "",
            "app/llm_service/src/core/__init__.py": "",
            # Stand-in: the real one needs litellm and only redacts here.
            "app/llm_service/src/core/provider_capture.py": (
                "def register_secrets(values):\n    pass\n"
            ),
            "app/llm_service/src/gateway/__init__.py": "",
            "app/llm_service/src/gateway/credentials.py": (
                source / "credentials.py"
            ).read_text(encoding="utf-8"),
            "app/llm_service/src/gateway/store.py": (source / "store.py").read_text(
                encoding="utf-8"
            ),
            "runtime/gateway/admin-secret": ADMIN_SECRET,
        }
        for relative, text in files.items():
            path = tree / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        token = self.tmp / "caller-token"
        token.write_text(CALLER_TOKEN, encoding="utf-8", newline="\n")
        name = self._service(
            "llm",
            "llm_service",
            "llm_service",
            [
                "-e",
                "PYTHONPATH=/app/llm_service",
                "-e",
                "LLM_GATEWAY_TOKEN_DIR=/gateway-token",
                "-v",
                f"{self.volume}:/gateway-token",
            ],
        )
        docker("cp", f"{tree}/.", f"{name}:/")
        docker("cp", str(token), f"{name}:/gateway-token/caller-token")
        docker("start", name)

    def runtime(
        self,
        *,
        policy=POLICY,
        permitted=(REPO, SECOND),
        mode="ro",
        ipv6=False,
        bind=False,
        extra=False,
    ):
        self.lab.remove("runtime")
        capabilities = {
            "contract_version": "0.12.0-draft",
            "permitted_repo_ids": list(permitted),
            "features": {"per_request_repository": True},
        }
        env = {
            "MOCK_NAME": "runtime",
            "MOCK_PORT": "8088",
            "MOCK_TOKEN": RUNTIME_TOKEN,
            "MOCK_CAPABILITIES": json.dumps(capabilities),
            "PERIAGENT_REPO_IDS": policy,
            "LLM_GATEWAY_TOKEN_DIR": "/gateway-token",
            "LLM_GATEWAY_TOKEN": "",
            # The mock's own imports must not count as a change.
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        network = self.lab.inv
        if ipv6:
            network = (
                f"name={network},driver-opt=com.docker.network.endpoint.sysctls="
                "net.ipv6.conf.IFNAME.disable_ipv6=0"
            )
        args = [
            "--cap-drop",
            "ALL",
            "--user",
            "65534:65534",
            "-v",
            f"{self.volume}:/gateway-token:{mode}",
            "-v",
            f"{self.state_volume}:/state",
            "-v",
            f"{self.config_dir if bind else self.config_volume}:/config:ro",
        ]
        if extra:
            # Never expose a live Docker socket to a test container.
            args += ["-v", f"{self.config_dir}:/unexpected:ro"]
        for key, value in env.items():
            args += ["-e", f"{key}={value}"]
        name = self.lab._create(
            "runtime",
            network,
            [*args, PYTHON_IMAGE],
            ["python", "-u", "/mock_upstream.py"],
            "periagent",
        )
        docker("cp", str(HERE / "mock_upstream.py"), f"{name}:/mock_upstream.py")
        docker("start", name)
        assert self.lab.wait_for_event("runtime", "listening", 1)

    def preflight(self, stage, *, bind=False):
        done = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--stage",
                stage,
                "--policy-file",
                str(self.policy),
                "--gate",
                self.lab.full("gate"),
                "--network",
                self.lab.inv,
                "--volume",
                self.volume,
                "--runtime-project",
                self.runtime_project,
                *(["--runtime-config-dir", str(self.config_dir)] if bind else []),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = done.stdout + done.stderr
        assert CANARY not in output and REPO not in output
        failed = [
            line.split()[1].rstrip(":")
            for line in done.stdout.splitlines()
            if line.startswith("FAIL")
        ]
        return SimpleNamespace(code=done.returncode, failed=failed, output=output)

    def state(self):
        """What a read-only run must leave as it was."""
        out = []
        for name in self.lab.containers:
            data = json.loads(docker("inspect", name).stdout)[0]
            # `docker diff` lists files in no fixed order.
            changes = sorted(docker("diff", name).stdout.splitlines())
            out.append((data["Id"], data["State"]["StartedAt"], changes))
        return out


@pytest.fixture(scope="module")
def deployment(tmp_path_factory):
    if not harness.engine_available():
        pytest.fail("the Docker engine is not available to the gate test job")
    deployment = Deployment(tmp_path_factory.mktemp("preflight"))
    try:
        deployment.start()
        yield deployment
    finally:
        deployment.stop()


def test_infrastructure_stage_without_a_runtime(deployment):
    result = deployment.preflight("infrastructure")
    assert (result.code, result.failed) == (3, []), result.output
    assert "NOT an integrated preflight pass" in result.output


def test_integrated_stage_needs_the_runtime(deployment):
    result = deployment.preflight("integrated")
    assert result.code == 1
    assert "membership" in result.failed and "runtime_network" in result.failed


def test_integrated_stage_passes_and_changes_nothing(deployment):
    deployment.runtime()
    before = deployment.state()
    result = deployment.preflight("integrated")
    assert (result.code, result.failed) == (0, []), result.output
    assert "INTEGRATED PREFLIGHT PASSED" in result.output
    assert deployment.state() == before


def test_infrastructure_stage_refuses_the_attached_runtime(deployment):
    deployment.runtime()
    result = deployment.preflight("infrastructure")
    assert (result.code, result.failed) == (1, ["membership"]), result.output


@pytest.mark.parametrize(
    "change, check",
    [
        ({"policy": REPO}, "policy_runtime_environment"),
        ({"permitted": (REPO,)}, "policy_capabilities"),
        ({"mode": "rw"}, "runtime_token_mount"),
        ({"extra": True}, "runtime_token_mount"),
    ],
    ids=["runtime-environment", "capabilities", "writable-token", "extra-bind"],
)
def test_integrated_stage_refuses_a_divergent_runtime(deployment, change, check):
    deployment.runtime(**change)
    result = deployment.preflight("integrated")
    assert (result.code, result.failed) == (1, [check]), result.output


def test_integrated_stage_refuses_endpoint_sysctls(deployment):
    deployment.runtime(ipv6=True)
    lab = deployment.lab
    runtime = lab.inspect("runtime")
    assert not runtime["HostConfig"].get("Sysctls")
    endpoint = runtime["NetworkSettings"]["Networks"][lab.inv]
    assert "com.docker.network.endpoint.sysctls" in endpoint["DriverOpts"]
    result = deployment.preflight("integrated")
    assert (result.code, result.failed) == (1, ["runtime_network"]), result.output


def test_config_directory_requires_operator_approval(deployment):
    deployment.runtime(bind=True)
    result = deployment.preflight("integrated")
    assert (result.code, result.failed) == (1, ["runtime_token_mount"]), result.output
    result = deployment.preflight("integrated", bind=True)
    assert (result.code, result.failed) == (0, []), result.output
