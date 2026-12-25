# rag_orchestrator/tests/test_investigation_contract.py
"""
Spec 023, FR-050 and FR-051: the adapter against Foundry's own statement of the
investigation service's shapes. It needs no external file and never skips. The
comparison with the service's private file is
scripts/check_investigation_contract.py, whose failure modes are tested here
with a synthetic stand-in.
"""

import asyncio
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

import httpx
import investigation_bodies as bodies
import pytest
from jsonschema import Draft202012Validator

from src.core.investigation_http import HttpInvestigationBackend

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_investigation_contract as checker  # noqa: E402  # pyright: ignore[reportMissingImports]

pytestmark = pytest.mark.unit

CONSUMER = json.loads(checker.CONSUMER.read_text(encoding="utf-8"))


def _invalid(name, body):
    root = {
        "$ref": f"#/components/schemas/{name}",
        "components": {"schemas": CONSUMER["definitions"]},
    }
    return [e.message for e in Draft202012Validator(root).iter_errors(body)]


def test_the_request_the_adapter_sends_matches_foundrys_definition():
    request, headers = checker.adapter_request()
    key = headers["idempotency-key"]
    assert re.fullmatch(r"[!-~]{1,1024}", headers[checker.PASS_HEADER])
    assert not _invalid("SubmitRequest", request)
    assert re.fullmatch(r"[!-~]{1,128}", key)


@pytest.mark.parametrize("name, body", bodies.examples())
def test_every_example_body_matches_foundrys_definition(name, body):
    assert not _invalid(name, body)


@pytest.mark.parametrize("status", CONSUMER["statuses"])
def test_the_adapter_reads_every_listed_status(status):
    over = {}
    if status == "failed":
        over["failure"] = {"code": "worker_failed"}
    body = completed_or_active(status, over)

    def answer(request):
        return httpx.Response(200, json=body)

    backend = HttpInvestigationBackend(
        "https://service.invalid",
        "t",
        bodies.ALIAS,
        transport=httpx.MockTransport(answer),
    )
    got = asyncio.run(backend.status(bodies.RUN))
    assert got.state in ("running", "finished", "failed", "cancelled")


def completed_or_active(status, over):
    if status == "completed":
        return bodies.completed()
    return bodies.active(status, **over)


def test_the_ui_labels_every_listed_stop_reason():
    source = (ROOT / "frontend/src/components/InvestigatePanel.tsx").read_text(
        encoding="utf-8"
    )
    table = source.split("const STOP_REASONS", 1)[1].split("};", 1)[0]
    labelled = set(re.findall(r"^\s+([a-z_]+):", table, re.MULTILINE))
    assert set(CONSUMER["stop_reasons"]) - labelled == set()


# --- the private check fails, never skips ------------------------------------


def _stand_in():
    """A file shaped like the private one, made from Foundry's definitions."""
    declared = {e["served"]: e["declared"] for e in CONSUMER["pinned"]["errata"]}
    paths = {}
    for method, served in CONSUMER["routes"]:
        paths.setdefault(declared.get(served, served), {})[method] = {}
    paths["/v1/investigations"]["post"] = {
        "parameters": [
            {"name": name, "in": "header", "schema": {"type": "string"}}
            for name in ("Idempotency-Key", checker.PASS_HEADER)
        ]
    }
    schemas = copy.deepcopy(CONSUMER["definitions"])
    schemas["StopReason"] = {"enum": list(CONSUMER["stop_reasons"])}
    schemas["ErrorCode"] = {"enum": list(CONSUMER["error_codes"])}
    return {
        "info": {"version": CONSUMER["pinned"]["version"]},
        "paths": paths,
        "components": {"schemas": schemas},
    }


def _check(tmp_path, spec, pin=True):
    path = tmp_path / "openapi.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    consumer = copy.deepcopy(CONSUMER)
    if pin:
        consumer["pinned"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return checker.main([str(path)], consumer)


def test_the_check_accepts_a_compatible_pinned_file(tmp_path):
    assert _check(tmp_path, _stand_in()) == 0


def test_the_check_fails_when_the_file_is_missing(tmp_path):
    assert checker.main([str(tmp_path / "absent.json")]) == 2


def test_the_check_fails_when_the_file_is_not_the_pinned_one(tmp_path, capsys):
    assert _check(tmp_path, _stand_in(), pin=False) == 1
    assert "is not the pinned" in capsys.readouterr().out


def _drop_route(spec):
    del spec["paths"]["/v1/investigations/{run_id}"]["get"]


def _drop_cancel_route(spec):
    del spec["paths"]["/v1/investigations/{run_id}/cancel"]


def _drop_capabilities_route(spec):
    del spec["paths"]["/v1/capabilities"]


def _drop_permitted_list(spec):
    del spec["components"]["schemas"]["Capabilities"]["properties"][
        "permitted_repo_ids"
    ]


def _drop_pass_header(spec):
    post = spec["paths"]["/v1/investigations"]["post"]
    post["parameters"] = post["parameters"][:1]


def _drop_member(spec):
    del spec["components"]["schemas"]["Citation"]["properties"]["path"]


def _loosen_required(spec):
    spec["components"]["schemas"]["FailedInvestigation"]["required"].remove("failure")


def _require_more(spec):
    spec["components"]["schemas"]["SubmitRequest"]["required"].append("limits")


def _new_stop_reason(spec):
    spec["components"]["schemas"]["StopReason"]["enum"].append("brand_new")


def _drop_gateway_selection(spec):
    del spec["components"]["schemas"]["SubmitRequest"]["properties"]["llm_endpoint"]


def _drop_gateway_value(spec):
    properties = spec["components"]["schemas"]["SubmitRequest"]["properties"]
    properties["llm_endpoint"] = {"enum": ["direct"]}


@pytest.mark.parametrize(
    "drift",
    [
        _drop_route,
        _drop_cancel_route,
        _drop_capabilities_route,
        _drop_permitted_list,
        _drop_pass_header,
        _drop_member,
        _loosen_required,
        _require_more,
        _new_stop_reason,
        _drop_gateway_selection,
        _drop_gateway_value,
    ],
)
def test_the_check_fails_on_contract_drift(tmp_path, drift):
    spec = _stand_in()
    drift(spec)
    assert _check(tmp_path, spec) == 1


# --- the pins: 0.13.0-draft, and 0.12.0-draft for the transition ------------


def test_the_consumer_is_pinned_to_the_accepted_contracts_with_no_erratum():
    pinned, transition = CONSUMER["pinned"], CONSUMER["transition"]
    assert pinned["version"] == "0.13.0-draft"
    assert pinned["sha256"] == (
        "e6ad35319bfb56fc692fd88662cf2fc3e7b106f1cd73b1452aff1ce0c1392ca5"
    )
    assert transition["version"] == "0.12.0-draft"
    assert transition["sha256"] == (
        "57fce3a657f66f9d28df071befb5ead48e070a32023570a32df2f4e85bb39205"
    )
    assert pinned["errata"] == transition["errata"] == []


def test_the_check_accepts_the_transition_file_without_the_pass(tmp_path):
    spec = _stand_in()
    spec["info"]["version"] = CONSUMER["transition"]["version"]
    _drop_pass_header(spec)
    features = spec["components"]["schemas"]["Capabilities"]["properties"]["features"]
    del features["properties"]["evidence_pass"]
    path = tmp_path / "openapi.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    consumer = copy.deepcopy(CONSUMER)
    consumer["transition"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert checker.main([str(path)], consumer) == 0


def test_the_erratum_mechanism_is_kept_for_a_future_contract(tmp_path):
    """A listed erratum is applied only while the file still declares the route
    where the erratum says; once the file serves it as declared, the check
    fails so the stale entry is removed."""
    erratum = {
        "method": "post",
        "declared": "/v1/investigations/{run_id}/stop",
        "served": "/v1/investigations/{run_id}/cancel",
    }
    path = tmp_path / "openapi.json"

    def run(spec):
        path.write_text(json.dumps(spec), encoding="utf-8")
        consumer = copy.deepcopy(CONSUMER)
        consumer["pinned"]["errata"] = [erratum]
        consumer["pinned"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        return checker.main([str(path)], consumer)

    declared_elsewhere = _stand_in()
    paths = declared_elsewhere["paths"]
    paths["/v1/investigations/{run_id}/stop"] = paths.pop(
        "/v1/investigations/{run_id}/cancel"
    )
    assert run(declared_elsewhere) == 0
    assert run(_stand_in()) == 1
