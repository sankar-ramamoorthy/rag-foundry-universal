# rag_orchestrator/tests/test_investigation_gateway.py
"""
Spec 023 phase 2: every submission goes through the Foundry gateway, proven
through the product routes with the backend built from the operator's settings.
The investigation service is a mock transport. No network, no model.
"""

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from investigation_bodies import GEN, REPO, RUN, active, citation, completed, error

from src.api.v1 import product_routes
from src.api.v1.main import app
from src.core import config, envelope, investigation_http
from src.core.config import Settings
from src.core.investigation_http import HttpInvestigationBackend

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
HOST = "investigation.internal.example"
CONNECTION = "gateway-connection"
QUESTION = "Where is reset?"


class GatewayService:
    """A scripted service answering as the contract describes a gateway run."""

    def __init__(self):
        self.requests = []
        # (status, code, detail), or an exception to raise
        self.refusal: Any = None
        self.runs = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "POST" and path == "/v1/investigations":
            if isinstance(self.refusal, Exception):
                raise self.refusal
            if self.refusal:
                status, code, detail = self.refusal
                return httpx.Response(status, json=error(code, **detail))
            return httpx.Response(202, json={"run_id": RUN, "status": "queued"})
        if path == f"/v1/investigations/{RUN}":
            return httpx.Response(200, json=self.runs.pop(0))
        if path == f"/v1/investigations/{RUN}/citations/c1":
            body = {
                "citation": citation(),
                "text": "def reset(): ...",
                "evidence_mode": "live",
            }
            return httpx.Response(200, json=body)
        return httpx.Response(404, json=error("run_not_found"))

    @property
    def submissions(self):
        return [json.loads(r.content) for r in self.requests if r.method == "POST"]


@pytest.fixture
def deployment(monkeypatch):
    service = GatewayService()
    sent = []  # the host of every request the orchestrator makes

    async def current(repo_id):
        return GEN

    async def no_commit(repo_id, generation_id):
        return None, []

    original = httpx.AsyncClient.send

    async def spy(client, request, **kwargs):
        sent.append(request.url.host)
        return await original(client, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", spy)
    monkeypatch.setattr(product_routes, "_current_generation", current)
    monkeypatch.setattr(envelope, "fetch_commit_sha", no_commit)
    monkeypatch.setattr(
        investigation_http,
        "HttpInvestigationBackend",
        lambda url, token, alias: HttpInvestigationBackend(
            url, token, alias, transport=httpx.MockTransport(service)
        ),
    )
    for name, value in {
        "INVESTIGATE_BACKEND": "http",
        "INVESTIGATE_RUN_SECRET": "run-secret",
        "INVESTIGATION_SERVICE_URL": f"https://{HOST}",
        "INVESTIGATION_SERVICE_TOKEN": "tok",
        "INVESTIGATION_MODEL_ALIAS": CONNECTION,
    }.items():
        monkeypatch.setenv(name, value)
    config.reset_settings_cache()
    yield service, TestClient(app), sent
    config.reset_settings_cache()


def _submit(client):
    return client.post(
        f"/v1/product/repos/{REPO}/investigations",
        json={"question": QUESTION, "generation_id": GEN},
    )


def _expected_submission():
    return {
        "repo_id": REPO,
        "question": QUESTION,
        "model_alias": CONNECTION,
        "expected_generation_id": GEN,
        "llm_endpoint": "foundry",
    }


def _gateway_run(body):
    """The members a gateway run adds, which Foundry does not read yet."""
    return {
        **body,
        "model_alias": CONNECTION,
        "gateway": {},
        "effective": {},
        "token_usage": {},
        "cost": None,
    }


def test_a_gateway_investigation_runs_end_to_end(deployment):
    service, client, sent = deployment
    service.runs = [
        _gateway_run(active("queued")),
        _gateway_run(active("running")),
        _gateway_run(completed()),
    ]

    started = _submit(client)
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    url = f"/v1/product/repos/{REPO}/investigations/{run_id}"
    seen = [client.get(url).json() for _ in range(3)]

    assert [r["status"] for r in seen] == ["running", "running", "finished"]
    assert seen[-1]["generation_id"] == GEN and seen[-1]["repo_id"] == REPO
    (finding,) = seen[-1]["findings"]
    assert finding["evidence"][0]["citation_id"] == "c1"
    excerpt = client.get(f"{url}/citations/c1")
    assert excerpt.json()["text"] == "def reset(): ..."

    assert service.submissions == [_expected_submission()]
    # Only the investigation service was contacted: no model or gateway call.
    assert set(sent) == {HOST}


@pytest.mark.parametrize(
    "refusal, says",
    [
        ((503, "llm_unavailable", {}), "model gateway is unavailable"),
        (
            (422, "unavailable_selection", {"field": "model_alias"}),
            "cannot use the configured model connection",
        ),
        (
            (422, "unavailable_selection", {"field": "llm_endpoint"}),
            "No model gateway is configured for the investigation service.",
        ),
        (
            (422, "unavailable_selection", {"field": "repo_id"}),
            "not configured to investigate this repository",
        ),
        (
            (422, "unavailable_selection", {}),
            "refused this selection",
        ),
        (
            (422, "unsupported_setting", {"field": "max_output_tokens"}),
            "refused a setting",
        ),
        ((500, "ceilings_unavailable", {}), "could not apply its limits"),
        ((422, "invalid_request", {}), None),
        (httpx.ConnectError("refused"), None),
    ],
)
def test_a_refused_gateway_submission_is_never_retried_or_rerouted(
    deployment, refusal, says
):
    service, client, sent = deployment
    service.refusal = refusal

    response = _submit(client)

    assert response.status_code == 503
    assert "run_id" not in response.text
    if says:
        assert says in response.text
    # One attempt, through the gateway, and nothing else was contacted.
    assert service.submissions == [_expected_submission()]
    assert sent == [HOST]


def test_a_gateway_failure_after_admission_is_reported_not_resubmitted(deployment):
    service, client, sent = deployment
    service.runs = [_gateway_run(active("failed", failure={"code": "llm_unavailable"}))]
    run_id = _submit(client).json()["run_id"]

    body = client.get(f"/v1/product/repos/{REPO}/investigations/{run_id}").json()

    assert (body["status"], body["failure_code"]) == ("failed", "llm_unavailable")
    assert len(service.submissions) == 1 and set(sent) == {HOST}


def test_the_example_environment_file_names_every_investigate_setting():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    named = dict(re.findall(r"^#(INVESTIGAT\w+)=(.*)$", text, re.MULTILINE))
    wanted = {n for n in Settings.model_fields if n.startswith("INVESTIGAT")}
    assert wanted <= set(named), wanted - set(named)
    # Commented out, with no address, token, secret or model name to copy.
    for name in wanted - {"INVESTIGATE_BACKEND", "INVESTIGATE_DEADLINE_SECONDS"}:
        assert named[name].strip() == "", name
