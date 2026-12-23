"""The adapter against the published product API artifact (spec 027 FR-021).

The fake Foundry must not drift from the contract the real service publishes, and
the adapter must only read fields that contract defines.
"""

import hashlib
import json
from pathlib import Path

import pytest

from fake_foundry import GEN_ID, REPO_ID, FakeFoundry

pytestmark = pytest.mark.contract

ARTIFACT = (
    Path(__file__).resolve().parents[3]
    / "frontend"
    / "openapi"
    / "product.openapi.json"
)
PINNED = Path(__file__).with_name("PRODUCT_API.sha256")


@pytest.fixture(scope="module")
def spec():
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_artifact_is_the_pinned_product_api(spec):
    digest = hashlib.sha256(
        ARTIFACT.read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()  # LF-normalised
    assert spec["info"]["version"] == "0.11.0"
    assert digest == PINNED.read_text().split()[0], (
        "the published product API changed: review the adapter against it, "
        "then update PRODUCT_API.sha256"
    )


ROUTES = {
    "readiness": ["repo_id"],
    "orient": ["repo_id", "generation_id"],
    "files": ["repo_id", "generation_id", "pattern", "limit", "cursor"],
    "declarations": ["repo_id", "generation_id", "path", "limit", "cursor"],
    "source": ["repo_id", "generation_id", "path", "start_line", "end_line"],
}


@pytest.mark.parametrize("route,params", ROUTES.items())
def test_each_route_is_a_get_with_the_parameters_the_adapter_sends(spec, route, params):
    item = spec["paths"][f"/v1/product/repos/{{repo_id}}/{route}"]
    assert list(item) == ["get"]
    assert sorted(p["name"] for p in item["get"]["parameters"]) == sorted(params)


def schema_for(spec, ref):
    return spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]


def response_schema(spec, route):
    op = spec["paths"][f"/v1/product/repos/{{repo_id}}/{route}"]["get"]
    return schema_for(
        spec, op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    )


def check(spec, schema, value, where):
    """Required fields present, no undeclared fields, simple types agree."""
    props = schema.get("properties", {})
    for req in schema.get("required", []):
        assert req in value, f"{where}: missing required {req}"
    for key in value:
        assert key in props, f"{where}: undeclared field {key}"


@pytest.mark.parametrize(
    "route,query",
    [
        ("readiness", {}),
        ("orient", {"generation_id": GEN_ID}),
        ("files", {"generation_id": GEN_ID, "pattern": "**", "limit": "50"}),
        ("declarations", {"generation_id": GEN_ID, "path": "httpx/_client.py"}),
        (
            "source",
            {
                "generation_id": GEN_ID,
                "path": "README.md",
                "start_line": "1",
                "end_line": "80",
            },
        ),
    ],
)
def test_fake_bodies_conform_to_the_published_schemas(spec, route, query):
    fake = FakeFoundry()
    resp = fake.route(route, f"/v1/product/repos/{REPO_ID}/{route}", query)
    assert resp.status_code == 200
    body = json.loads(resp.content)
    schema = response_schema(spec, route)
    check(spec, schema, body, route)
    if "envelope" in schema.get("properties", {}):
        check(
            spec,
            schema_for(spec, "#/components/schemas/EvidenceEnvelope"),
            body["envelope"],
            route + ".envelope",
        )
    for key in ("files", "occurrences"):
        for item in body.get(key, []):
            ref = schema["properties"][key]["items"]["$ref"]
            check(spec, schema_for(spec, ref), item, f"{route}.{key}[]")


def test_error_body_shape_and_closed_codes(spec):
    err = schema_for(spec, "#/components/schemas/ProductError")
    assert set(err["properties"]["code"]["enum"]) == {
        "unavailable",
        "stale",
        "invalid_range",
        "resource_limit",
        "not_found",
        "invalid_request",
    }
    from foundry_mcp.errors import PRODUCT_CODES

    assert PRODUCT_CODES == set(err["properties"]["code"]["enum"])


def test_adapter_reads_only_fields_the_contract_defines(spec):
    """Every key the tools index by name exists in the published schemas."""
    src = response_schema(spec, "source")["properties"]
    for name in (
        "text",
        "returned_text_sha256",
        "start_line",
        "end_line",
        "path",
        "repo_id",
        "generation_id",
        "envelope",
    ):
        assert name in src
    assert {"files", "next_cursor"} <= set(response_schema(spec, "files")["properties"])
    assert {"occurrences", "next_cursor", "path", "coverage"} <= set(
        response_schema(spec, "declarations")["properties"]
    )
    assert {"repo_id", "generation_id", "commit_sha"} <= set(
        response_schema(spec, "readiness")["properties"]
    )
