"""The investigation gate's configuration, checked without starting a container
(spec 023, Phase 3 slice 2: T302, T304, T308, T309).

The Docker behavioral tests (tests/gate_docker) prove what a running gate does.
These prove, quickly and in every CI run, that the files say what the design
says: the allowlist (the gate's own patterns are run over the same matrix), no
retries, no credential handling, no request content in logs, the packaging, and
that Ask-only deployments and the production tooling are untouched.
"""

import importlib.util
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

import test_compose_exposure as compose_tests
from test_compose_exposure import DEFAULT_SERVICES, load, needs_docker, prod_merged

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "gate"
TEMPLATE = (GATE / "templates" / "default.conf.template").read_text(encoding="utf-8")
SNIPPET = (GATE / "snippets" / "proxy-common.conf").read_text(encoding="utf-8")
MAIN = (GATE / "nginx.conf").read_text(encoding="utf-8")
DOCKERFILE = (GATE / "Dockerfile").read_text(encoding="utf-8")


def _matrix() -> Any:
    spec = importlib.util.spec_from_file_location(
        "gate_matrix", ROOT / "tests" / "gate_docker" / "matrix.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M = _matrix()


def route_patterns() -> list[tuple[str, str]]:
    """(regex, label) pairs from the template's `$gate_route` map."""
    block = TEMPLATE[TEMPLATE.index('map "$server_port') :]
    block = block[: block.index("\n}")]
    return [
        (m.group(1), m.group(2))
        for m in re.finditer(r'"~(\^[^"]+\$)"\s+"([\w.]+)";', block)
    ]


def classify(listener: int, method: str, target: str) -> list[str]:
    key = f"{listener} {method} {target}"
    return [label for regex, label in route_patterns() if re.search(regex, key)]


# --- the allowlist, as the gate's own patterns state it ---------------------------


def test_the_gate_lists_exactly_the_approved_method_and_path_pairs():
    labels = [label for _, label in route_patterns()]
    assert sorted(labels) == sorted(
        [
            "evidence.orient",
            "evidence.source_files",
            "evidence.source_read",
            "evidence.locate",
            "gateway.limits",
            "gateway.pins",
            "gateway.completions",
            "runtime.submit",
            "runtime.status",
            "runtime.cancel",
            "runtime.citation",
            "runtime.capabilities",
        ]
    )


def test_every_approved_pair_matches_exactly_one_pattern_of_the_right_kind():
    expected_kind = {"orch": "evidence.", "llm": "gateway.", "runtime": "runtime."}
    for listener, method, target, mock in M.ALLOWED:
        matched = classify(listener, method, target)
        assert len(matched) == 1, (listener, method, target, matched)
        assert matched[0].startswith(expected_kind[mock]), (target, matched)


def test_no_other_method_or_listener_matches_any_approved_path():
    for listener, allowed_method, target, _ in M.ALLOWED:
        for method in M.METHODS:
            if method != allowed_method:
                assert not classify(listener, method, target), (method, target)
        other = M.FOUNDRY_SIDE if listener == M.RUNTIME_SIDE else M.RUNTIME_SIDE
        assert not classify(other, allowed_method, target), (other, target)


def test_admin_and_unlisted_routes_match_nothing():
    for listener, method, target in M.ADMIN_AND_OTHER_ROUTES:
        assert not classify(listener, method, target), (listener, method, target)


def test_every_spelling_variant_of_an_approved_path_matches_nothing():
    bases = [(p, m, t) for p, m, t, _ in M.ALLOWED if "?" not in t]
    checked = 0
    for listener, method, base in bases:
        for label, spelled in M.variants(base).items():
            if label == "suffix junk" and "/citations/" in base:
                continue  # "c1x" is itself a valid citation ID
            assert not classify(listener, method, spelled), (label, spelled)
            checked += 1
    assert checked >= 380  # a floor, so an emptied matrix cannot pass


def test_routing_judges_the_raw_request_target_not_nginxs_normalized_path():
    # `location` matching decodes and normalizes; the raw target is what the
    # upstream receives. Using $uri or $request_filename here would let a
    # request that matches after decoding be forwarded under another spelling.
    assert "$request_uri" in TEMPLATE
    code = re.sub(r"#[^\n]*", "", TEMPLATE)
    for variable in ("$uri", "$document_uri", "$request_filename", "$is_args", "$args"):
        assert variable not in code, variable
    assert re.search(r"location\s+/\s*\{", code)
    assert not re.search(r"location\s+[~^=]", code.split("listen 127.0.0.1:8082")[0])


def test_a_query_is_allowed_only_on_the_four_evidence_routes():
    for regex, label in route_patterns():
        has_query = r"\?" in regex
        assert has_query == label.startswith("evidence."), label


def test_ids_are_lowercase_canonical_uuids_and_citation_ids_cannot_be_dot_segments():
    uuid = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    for regex, label in route_patterns():
        if label.startswith("evidence.") or label in (
            "runtime.status",
            "runtime.cancel",
            "runtime.citation",
        ):
            assert uuid in regex, label
    citation = {lab: rx for rx, lab in route_patterns()}["runtime.citation"]
    assert "[A-Za-z0-9_][A-Za-z0-9._~-]{0,127}$" in citation


# --- who chooses the upstream ------------------------------------------------------


def test_the_upstream_comes_only_from_the_route_label_and_the_environment():
    code = re.sub(r"#[^\n]*", "", TEMPLATE)
    targets = re.findall(r"proxy_pass\s+([^;]+);", code)
    assert targets == ["$gate_upstream$gate_forward"] * 2
    upstream_map = code[code.index("map $gate_route $gate_upstream") :]
    upstream_map = upstream_map[: upstream_map.index("\n}")]
    assert set(re.findall(r"\$\{(\w+)\}", upstream_map)) == {
        "ORCHESTRATOR_URL",
        "LLM_SERVICE_URL",
        "RUNTIME_URL",
    }
    assert 'default ""' in upstream_map  # an unmatched route has no upstream
    for variable in ("$http_", "$host", "$arg_", "$cookie_", "$request_uri;"):
        assert variable not in upstream_map, variable
    assert "$gate_route" in code and "return 404" in code


def test_the_gate_never_rewrites_adds_or_replaces_a_header_or_credential():
    code = re.sub(r"#[^\n]*", "", TEMPLATE + SNIPPET)
    headers = re.findall(r"proxy_(?:set|add|hide|pass)_header\s+(\S+)", code)
    assert headers == ["Connection"]
    assert re.search(r'proxy_set_header\s+Connection\s+"";', code)
    for forbidden in (
        "Authorization",
        "X-Foundry-Pin",
        "Idempotency-Key",
        "auth_request",
        "auth_basic",
        "rewrite ",
        "proxy_redirect",
        "set $",
        "more_set",
    ):
        assert forbidden not in code, forbidden


def test_each_listener_serves_one_catch_all_location_and_refuses_unlisted_routes():
    code = re.sub(r"#[^\n]*", "", TEMPLATE)
    servers = re.findall(r"server\s*\{(.*?)\n\}", code, flags=re.S)
    assert len(servers) == 3
    for server in servers[:2]:
        assert "if ($gate_allowed = 0)" in server
        assert "return 404" in server
    assert "listen 8080;" in servers[0] and "listen 8081;" in servers[1]
    assert "listen 127.0.0.1:8082;" in servers[2]


# --- HTTP behaviour -----------------------------------------------------------------


def test_requests_are_never_retried_and_a_disconnect_ends_the_upstream_exchange():
    assert "proxy_next_upstream off;" in SNIPPET
    assert "proxy_next_upstream_tries 1;" in SNIPPET
    assert "proxy_ignore_client_abort off;" in SNIPPET
    assert "proxy_http_version 1.1;" in SNIPPET
    assert "proxy_cache" not in SNIPPET + TEMPLATE
    assert "limit_req" not in SNIPPET + TEMPLATE


def test_request_bodies_are_buffered_in_memory_and_responses_are_streamed():
    assert "proxy_request_buffering on;" in SNIPPET
    assert "proxy_buffering off;" in SNIPPET
    # The body buffer equals the body limit, so a permitted body never spills
    # to disk.
    for side in ("RUNTIME_SIDE", "FOUNDRY_SIDE"):
        assert f"client_max_body_size ${{GATE_{side}_MAX_BODY}};" in TEMPLATE
        assert f"client_body_buffer_size ${{GATE_{side}_MAX_BODY}};" in TEMPLATE


def _env(name: str) -> str:
    match = re.search(rf"\b{name}=(\S+)", DOCKERFILE)
    assert match, name
    return match.group(1)


def test_the_limits_have_the_documented_margins_and_values():
    gateway_limit = 1_048_576  # llm_service gateway max_request_bytes
    runtime_limit = 16 * 1024  # the runtime's own request limit

    def kib(value: str) -> int:
        assert value.endswith("k")
        return int(value[:-1]) * 1024

    assert kib(_env("GATE_RUNTIME_SIDE_MAX_BODY")) - gateway_limit == 512 * 1024
    assert kib(_env("GATE_FOUNDRY_SIDE_MAX_BODY")) - runtime_limit == 16 * 1024
    assert _env("GATE_GATEWAY_READ_TIMEOUT") == "330s"
    assert _env("GATE_FOUNDRY_SIDE_READ_TIMEOUT") == "60s"
    assert "proxy_read_timeout ${GATE_GATEWAY_READ_TIMEOUT};" in TEMPLATE
    assert "proxy_read_timeout ${GATE_FOUNDRY_SIDE_READ_TIMEOUT};" in TEMPLATE


def test_the_files_do_not_describe_buffering_or_the_read_timeout_as_enforcement():
    text = re.sub(r"\s+", " ", re.sub(r"\s*#\s*", " ", TEMPLATE + SNIPPET)).lower()
    # The comments say what these settings are not, so no reader takes nginx's
    # buffering for response-size enforcement or its read timeout for an overall
    # execution deadline.
    assert "not a deadline for the whole call" in text
    assert "not a size limit" in text
    assert "the gate does not cap a response" in text


# --- logging ------------------------------------------------------------------------


def test_the_access_log_names_the_route_and_never_the_request_or_a_credential():
    (fmt,) = re.findall(r"log_format\s+gate\s+'([^']+)'", TEMPLATE)
    variables = set(re.findall(r"\$(\w+)", fmt))
    assert variables == {
        "time_iso8601",
        "server_port",
        "gate_route",
        "request_method",
        "status",
        "upstream_status",
        "request_time",
        "body_bytes_sent",
    }
    for forbidden in (
        "request",
        "request_uri",
        "args",
        "query_string",
        "uri",
        "remote_addr",
        "http_",
        "cookie_",
        "request_body",
    ):
        assert not [
            v
            for v in variables
            if v.startswith(forbidden) and v != "request_method" and v != "request_time"
        ], forbidden


def test_the_error_log_is_critical_only_and_the_base_request_logging_is_replaced():
    assert re.findall(r"error_log\s+\S+\s+(\w+);", MAIN) == ["crit", "crit"]
    assert "access_log    off;" in MAIN
    assert "log_format  main" not in MAIN
    assert "COPY nginx.conf /etc/nginx/nginx.conf" in DOCKERFILE
    # Only the two public listeners log, and only in the `gate` format.
    assert re.findall(r"access_log\s+(\S+)(?:\s+(\w+))?;", TEMPLATE) == [
        ("/var/log/nginx/access.log", "gate"),
        ("/var/log/nginx/access.log", "gate"),
        ("off", ""),
    ]


# --- packaging ----------------------------------------------------------------------


def test_the_image_has_the_established_provenance_and_holds_no_credential():
    for needle in (
        "ARG GIT_SHA",
        "ARG BUILD_DATE",
        "ARG RELEASE_VERSION",
        "APP_GIT_SHA=",
        'org.opencontainers.image.revision="${GIT_SHA}"',
        'org.opencontainers.image.created="${BUILD_DATE}"',
        'org.opencontainers.image.version="${RELEASE_VERSION}"',
        'org.opencontainers.image.licenses="Apache-2.0"',
    ):
        assert needle in DOCKERFILE, needle
    assert re.search(
        r"^FROM nginxinc/nginx-unprivileged:\d+\.\d+-alpine$", DOCKERFILE, re.M
    )
    assert not re.search(r"(?i)token|secret|password|api_key", DOCKERFILE)
    assert (
        "EXPOSE 8080 8081" in DOCKERFILE and "8082" not in DOCKERFILE.split("EXPOSE")[1]
    )


def test_the_gate_service_is_opt_in_unpublished_and_depends_on_nothing():
    service = load("docker-compose.yml")["services"]["investigation_gate"]
    assert service["profiles"] == ["investigation"]
    assert "ports" not in service and "depends_on" not in service
    assert "env_file" not in service and "volumes" not in service
    assert service["build"]["context"] == "./gate"
    assert service["container_name"] == "investigation-gate"
    assert set(service["environment"]) == {
        "ORCHESTRATOR_URL",
        "LLM_SERVICE_URL",
        "RUNTIME_URL",
    }
    assert service["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in service["security_opt"]
    assert "healthcheck" in service


def test_the_gate_is_on_two_networks_under_one_alias_and_alone_on_the_internal_one():
    config = load("docker-compose.yml")
    networks = config["services"]["investigation_gate"]["networks"]
    assert set(networks) == {"ragnet", "foundry-investigation"}
    for name in networks:
        assert networks[name]["aliases"] == ["investigation-gate"]
    spec = config["networks"]["foundry-investigation"]
    assert spec == {"name": "foundry-investigation", "internal": True}
    # No Foundry service is on it, and nothing here puts the runtime on ragnet.
    others = [
        n
        for n, s in config["services"].items()
        if n != "investigation_gate"
        and "foundry-investigation" in s.get("networks", [])
    ]
    assert others == []
    assert "periagent" not in config["services"]  # the runtime is not ours to run


def test_no_default_service_depends_on_or_names_the_gate():
    config = load("docker-compose.yml")
    for name in DEFAULT_SERVICES | {"frontend"}:
        service = config["services"][name]
        assert "investigation_gate" not in service.get("depends_on", [])
        assert "investigation-gate" not in str(service.get("environment", {}))


def test_the_production_override_builds_the_gate_with_the_same_provenance_arguments():
    merged = prod_merged()["services"]
    gate_args = merged["investigation_gate"]["build"]["args"]
    for name in ("llm_service", "rag_orchestrator", "gradio"):
        assert gate_args == merged[name]["build"]["args"], name
    assert set(gate_args) >= {"GIT_SHA", "BUILD_DATE"}
    # ... and the production merge still gives the gate no port and no volume.
    assert "ports" not in merged["investigation_gate"]
    assert "volumes" not in merged["investigation_gate"]


def test_the_release_tooling_neither_builds_nor_removes_the_gate_nor_orphans():
    script = (ROOT / "scripts" / "prod-refresh.sh").read_text(encoding="utf-8")
    services = re.search(r"^SERVICES=\(([^)]*)\)", script, re.M)
    assert services and "investigation_gate" not in services.group(1)
    assert "--profile" not in script
    assert "--remove-orphans" not in script
    # A plain `compose up -d` leaves a running profile service alone only while
    # nothing removes orphans or runs `down`; keep it that way.
    assert not re.search(r"^\s*(?:\$\{?COMPOSE\}?|compose)\s+down\b", script, re.M)


def test_the_ci_workflow_runs_the_docker_gate_tests_in_their_own_job():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = workflow[workflow.index("  investigation-gate:") :]
    job = job[: job.index("\n  integration-tests:")]
    assert "runs-on: ubuntu-latest" in job
    assert 'FOUNDRY_GATE_DOCKER_TESTS: "1"' in job
    assert "pytest tests/gate_docker" in job
    # ... and the ordinary root run neither collects nor skips them.
    conftest = (ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "collect_ignore_glob" in conftest and "gate_docker" in conftest


def test_a_missing_list_forwards_evidence_only_to_the_routes_that_need_a_pass():
    """Spec 030: the wildcard and the pass-enforcing target are written together,
    by one branch, so one cannot be present without the other."""
    policy = (GATE / "policy.awk").read_text(encoding="utf-8")
    branch = policy[policy.index("if (unrestricted) {") :]
    branch = branch[: branch.index("\n    }")]
    assert '"repositories.inc"' in branch and '"forward.inc"' in branch
    assert "/v1/investigation-evidence$gate_suffix" in branch
    assert "include /etc/nginx/conf.d/forward.inc;" in TEMPLATE


# --- rendered ------------------------------------------------------------------------


@needs_docker
def test_rendered_default_configuration_has_no_gate_and_one_network(tmp_path):
    config = compose_tests._render(tmp_path, ["docker-compose.yml"])
    assert set(config["services"]) == DEFAULT_SERVICES
    for name, service in config["services"].items():
        assert set(service["networks"]) == {"ragnet"}, name


@needs_docker
@pytest.mark.parametrize(
    "files",
    [["docker-compose.yml"], ["docker-compose.yml", "docker-compose.prod.yml"]],
    ids=["dev", "prod"],
)
def test_rendered_investigation_profile_adds_only_the_gate(tmp_path, files):
    config = compose_tests._render(
        tmp_path,
        files + ["docker-compose.investigation.yml"],
        env={"PERIAGENT_REPO_IDS": M.REPO},
        profiles=["investigation"],
    )
    assert set(config["services"]) == DEFAULT_SERVICES | {"investigation_gate"}
    gate = config["services"]["investigation_gate"]
    assert not gate.get("ports")
    assert gate["networks"]["ragnet"]["interface_name"] == "foundry0"
    assert gate["networks"]["foundry-investigation"]["interface_name"] == "invest0"
    assert gate["environment"]["GATE_PERMITTED_REPO_IDS"] == M.REPO
    assert set(gate["environment"]) == set(
        load("docker-compose.yml")["services"]["investigation_gate"]["environment"]
    ) | {"GATE_PERMITTED_REPO_IDS"}
    assert not gate.get("volumes") and not gate.get("env_file")
    assert set(gate["networks"]) == {"ragnet", "foundry-investigation"}
    assert config["networks"]["foundry-investigation"]["internal"] is True
    options = config["networks"]["foundry-investigation"]["driver_opts"]
    assert options["com.docker.network.bridge.gateway_mode_ipv4"] == "isolated"
    assert (
        config["networks"]["foundry-investigation"]["name"] == "foundry-investigation"
    )
    for name in DEFAULT_SERVICES:
        assert set(config["services"][name]["networks"]) == {"ragnet"}, name
    if "docker-compose.prod.yml" in files:
        assert gate["build"]["args"]["GIT_SHA"] == "0000000"


@needs_docker
def test_rendered_investigation_profile_publishes_no_new_port(tmp_path):
    base = compose_tests._render(tmp_path, ["docker-compose.yml"])
    with_gate = compose_tests._render(
        tmp_path, ["docker-compose.yml"], profiles=["investigation"]
    )

    def published(config):
        return sorted(
            (n, p["published"], p["host_ip"])
            for n, s in config["services"].items()
            for p in s.get("ports", [])
        )

    assert published(with_gate) == published(base)


@pytest.mark.skipif(
    shutil.which("docker") is None, reason="the Docker CLI is not installed"
)
def test_nginx_accepts_the_rendered_configuration(tmp_path):
    """`nginx -t` on the template rendered with the image's own defaults. The
    full check (the same, inside the built image) is part of the Docker job."""
    import subprocess

    env_values = dict(re.findall(r"\b([A-Z_]+)=(\S+)", DOCKERFILE.split("COPY")[0]))
    env_values["NGINX_LOCAL_RESOLVERS"] = "127.0.0.11"
    rendered = TEMPLATE
    for name, value in env_values.items():
        rendered = rendered.replace("${" + name + "}", value)
    assert "${" not in rendered
    work = tmp_path / "conf"
    (work / "conf.d").mkdir(parents=True)
    (work / "snippets").mkdir()
    shutil.copy(GATE / "nginx.conf", work / "nginx.conf")
    shutil.copy(
        GATE / "snippets" / "proxy-common.conf", work / "snippets" / "proxy-common.conf"
    )
    for table in ("peers", "repositories", "forward"):
        (work / "conf.d" / f"{table}.inc").touch()
    (work / "conf.d" / "default.conf").write_text(rendered, encoding="utf-8")
    done = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{work}:/c:ro",
            "--entrypoint",
            "sh",
            "nginxinc/nginx-unprivileged:1.27-alpine",
            "-c",
            "mkdir -p /tmp/e/snippets /tmp/e/conf.d && cp -r /c/. /tmp/e/ && "
            "sed -i 's#/etc/nginx/conf.d#/tmp/e/conf.d#; "
            "s#/etc/nginx/snippets#/tmp/e/snippets#' "
            "/tmp/e/nginx.conf /tmp/e/conf.d/default.conf && "
            "nginx -t -c /tmp/e/nginx.conf",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        env={**__import__("os").environ, "MSYS_NO_PATHCONV": "1"},
    )
    if (
        done.returncode != 0
        and "Cannot connect to the Docker daemon" in done.stderr + done.stdout
    ):
        pytest.skip("the Docker engine is not running")
    assert done.returncode == 0, done.stderr[-500:]
