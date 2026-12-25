"""The adapter against the published product API artifact (spec 027 FR-021, FR-023).

Three things are checked, none by eye:

1. the artifact is the pinned product API (hash);
2. every body the fake Foundry serves, in every variant the tests use, validates
   against the artifact's JSON Schemas (types, enums, constants, required fields,
   nesting), and the validator is shown to reject the values it must reject;
3. the adapter's own models (``foundry_mcp.models``) say the same thing as the
   artifact: same fields, same required set, same nullability, same enums and
   constants. A change to either side fails here.
"""

import hashlib
import json
from pathlib import Path

import pytest
from fake_foundry import (
    ARTIFACT,
    GEN_ID,
    REPO_ID,
    FakeFoundry,
    assert_conforms,
    schema_validator,
)

from foundry_mcp import models

pytestmark = pytest.mark.contract

PINNED = Path(__file__).with_name("PRODUCT_API.sha256")
Q = {"generation_id": GEN_ID}


@pytest.fixture(scope="module")
def spec():
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


def test_artifact_is_the_pinned_product_api(spec):
    digest = hashlib.sha256(
        ARTIFACT.read_bytes().replace(b"\r\n", b"\n")  # LF-normalised
    ).hexdigest()
    assert spec["info"]["version"] == "0.14.0"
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
    "symbols": ["repo_id", "generation_id", "query", "path", "limit", "cursor"],
    "relationships": [
        "repo_id",
        "generation_id",
        "canonical_id",
        "direction",
        "relation_types",
        "limit",
        "cursor",
    ],
    "trace": [
        "repo_id",
        "generation_id",
        "canonical_id",
        "direction",
        "relation_types",
        "max_depth",
        "max_nodes",
    ],
}


@pytest.mark.parametrize("route,params", ROUTES.items())
def test_each_route_is_a_get_with_the_parameters_the_adapter_sends(spec, route, params):
    item = spec["paths"][f"/v1/product/repos/{{repo_id}}/{route}"]
    assert list(item) == ["get"]
    assert sorted(p["name"] for p in item["get"]["parameters"]) == sorted(params)


# --- 2. the fake conforms, and the validator bites -------------------------------

VARIANTS = [
    ("readiness", {}),
    ("orient", Q),
    ("files", {**Q, "pattern": "**", "limit": "50"}),
    ("files", {**Q, "pattern": "**", "limit": "3"}),  # a page with a next cursor
    ("files", {**Q, "pattern": "nothing/**"}),  # an empty page
    ("declarations", {**Q, "path": "httpx/_client.py"}),  # partial
    ("declarations", {**Q, "path": "Case.py"}),  # verified_empty
    ("declarations", {**Q, "path": "README.md"}),  # unavailable
    ("source", {**Q, "path": "README.md", "start_line": "1", "end_line": "80"}),
    ("source", {**Q, "path": "httpx/_client.py", "start_line": "1", "end_line": "1"}),
    ("source", {**Q, "path": "big/long.py", "start_line": "1", "end_line": "80"}),
    ("symbols", {**Q, "query": "Client"}),  # unique, verified range, a kind
    ("symbols", {**Q, "query": "get"}),  # ambiguous, every location state
    ("symbols", {**Q, "query": "get", "limit": "1"}),  # a page with a next cursor
    ("symbols", {**Q, "query": "get", "path": "other/mod.py"}),
    ("symbols", {**Q, "query": "nothing_here"}),  # none
    # relationships: every evidence shape and resolution state the fake can serve
    ("relationships", {**Q, "canonical_id": "httpx/_client.py#Client.get"}),
    (
        "relationships",
        {**Q, "canonical_id": "httpx/_client.py#Client.get", "direction": "incoming"},
    ),
    (
        "relationships",
        {
            **Q,
            "canonical_id": "httpx/_client.py#Client.get",
            "direction": "incoming",
            "limit": "1",
        },
    ),  # a page with a next cursor, a capped site list
    (
        "relationships",
        {
            **Q,
            "canonical_id": "httpx/_client.py#Client",
            "relation_types": "DEFINES,INHERITS",
        },
    ),
    (
        "relationships",
        {**Q, "canonical_id": "httpx/_client.py", "relation_types": "IMPORTS"},
    ),
    ("relationships", {**Q, "canonical_id": "httpx/_client.py#Client._send"}),  # none
    # trace: hops with evidence, gaps with call sites, both limits, both directions
    ("trace", {**Q, "canonical_id": "httpx/_client.py#Client.get"}),
    (
        "trace",
        {**Q, "canonical_id": "httpx/_client.py#Client.get", "direction": "incoming"},
    ),
    (
        "trace",
        {
            **Q,
            "canonical_id": "httpx/_client.py#Client",
            "relation_types": "CALL,DEFINES,INHERITS",
            "max_depth": "1",
            "max_nodes": "1",
        },
    ),
    (
        "trace",
        {**Q, "canonical_id": "httpx/_client.py", "relation_types": "IMPORTS"},
    ),
    ("trace", {**Q, "canonical_id": "httpx/_client.py#Client._send"}),  # none reached
]


@pytest.mark.parametrize("route,query", VARIANTS)
def test_fake_bodies_conform_to_the_published_schemas(route, query):
    fake = FakeFoundry()
    resp = fake.route(route, f"/v1/product/repos/{REPO_ID}/{route}", query)
    assert resp.status_code == 200
    assert_conforms(route, 200, json.loads(resp.content))


def test_fake_error_bodies_conform():
    fake = FakeFoundry()
    for status, code in [
        (400, "invalid_request"),
        (404, "not_found"),
        (409, "stale"),
        (413, "resource_limit"),
        (416, "invalid_range"),
        (503, "unavailable"),
    ]:
        resp = fake.error(status, code, details={"reason": "secret_file_name"})
        assert_conforms("source", status, json.loads(resp.content))
    stale = fake.stale(GEN_ID)
    assert_conforms("source", stale.status_code, json.loads(stale.content))


def served(fake, route, query):
    resp = fake.route(route, f"/v1/product/repos/{REPO_ID}/{route}", query)
    return json.loads(resp.content)


@pytest.mark.parametrize(
    "route,query,mutate",
    [
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b.update(source_kind="source"),
        ),  # not in the enum
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b.update(representation="exact"),
        ),  # not the constant
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b.update(start_line="1"),
        ),  # wrong type
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b.pop("text"),
        ),  # missing required
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b["envelope"].pop("repo_id"),
        ),  # nested required
        (
            "source",
            {**Q, "path": "README.md", "start_line": "1", "end_line": "9"},
            lambda b: b["envelope"].update(coverage="complete!"),
        ),  # nested enum
        (
            "declarations",
            {**Q, "path": "httpx/_client.py"},
            lambda b: b.update(coverage="complete"),
        ),
        (
            "declarations",
            {**Q, "path": "httpx/_client.py"},
            lambda b: b["occurrences"][0].pop("owner_ordinal"),
        ),  # nullable but required
        (
            "files",
            {**Q, "pattern": "**", "limit": "2"},
            lambda b: b["files"][0].update(source_status="gone"),
        ),
        (
            "files",
            {**Q, "pattern": "**", "limit": "2"},
            lambda b: b["files"][0].update(total_lines="12"),
        ),
        (
            "symbols",
            {**Q, "query": "get"},
            lambda b: b.update(resolution="several"),
        ),  # not in the enum
        (
            "symbols",
            {**Q, "query": "get"},
            lambda b: b["candidates"][0]["location"].update(status="exact"),
        ),
        (
            "symbols",
            {**Q, "query": "get"},
            lambda b: b["candidates"][0]["location"].pop("declaration_check"),
        ),  # required
        (
            "symbols",
            {**Q, "query": "get"},
            lambda b: b.update(candidate_count="2"),
        ),  # wrong type
        (
            "relationships",
            {**Q, "canonical_id": "httpx/_client.py#Client.get"},
            lambda b: b["edges"][0].update(target_resolution="external"),
        ),  # not in the enum
        (
            "relationships",
            {**Q, "canonical_id": "httpx/_client.py#Client.get"},
            lambda b: b["edges"][0].update(relation_type="DOCUMENTS"),
        ),
        (
            "relationships",
            {**Q, "canonical_id": "httpx/_client.py#Client.get"},
            lambda b: b.pop("limited_visibility"),
        ),  # required
        (
            "relationships",
            {**Q, "canonical_id": "httpx/_client.py#Client.get"},
            lambda b: b["edges"][0]["evidence"].update(call_sites=["12"]),
        ),  # wrong item type
        (
            "relationships",
            {**Q, "canonical_id": "httpx/_client.py#Client.get"},
            lambda b: b.update(total_edges="2"),
        ),
        ("readiness", {}, lambda b: b.update(status="pending")),
        ("orient", Q, lambda b: b["languages"].update(python="many")),
    ],
)
def test_the_validator_rejects_what_the_real_api_could_not_send(route, query, mutate):
    body = served(FakeFoundry(), route, query)
    mutate(body)
    with pytest.raises(AssertionError):
        assert_conforms(route, 200, body)


@pytest.mark.anyio
async def test_the_fake_refuses_to_serve_a_body_the_real_api_could_not():
    """The fake validates what it serves, so a drifted fake fails every test that
    uses it rather than quietly teaching the adapter the wrong shape."""
    import httpx

    fake = FakeFoundry()
    real = fake.source_response

    def drifted(q, gen):
        resp = real(q, gen)
        body = json.loads(resp.content)
        body["source_kind"] = "source"  # the value the first version served
        return httpx.Response(200, json=body)

    fake.source_response = drifted  # type: ignore[method-assign]
    async with httpx.AsyncClient(
        transport=fake.transport(), base_url="http://foundry.test"
    ) as http:
        with pytest.raises(AssertionError, match="source_kind"):
            await http.get(
                f"/v1/product/repos/{REPO_ID}/source",
                params={**Q, "path": "README.md", "start_line": 1, "end_line": 5},
            )


# --- 3. the adapter's models say what the artifact says --------------------------

PAIRS = {
    "Readiness": "Readiness",
    "Orient": "ProductOrient",
    "OrientGap": "OrientGap",
    "OrientManifest": "OrientManifest",
    "OrientService": "OrientService",
    "Files": "ProductFiles",
    "FileEntry": "ProductFile",
    "Declarations": "ProductDeclarations",
    "DeclarationItem": "DeclarationItem",
    "Source": "ProductSource",
    "Envelope": "EvidenceEnvelope",
    "Symbols": "ProductSymbols",
    "SymbolCandidate": "SymbolCandidate",
    "SymbolLocation": "SymbolLocation",
    "Relationships": "ProductRelationships",
    "RelationshipEdge": "RelationshipEdge",
    "RelationshipAnchor": "RelationshipAnchor",
    "EdgeEvidence": "EdgeEvidence",
    "ImportedName": "ImportedName",
    "Trace": "ProductTrace",
    "TraceLimits": "TraceLimits",
    "TraceEdge": "TraceEdge",
    "TraceHop": "TraceHop",
    "TraceGap": "TraceGap",
}
BY_ARTIFACT = {v: k for k, v in PAIRS.items()}


def shape(prop, names):
    """Comparable essentials of one property: kinds, enum/const, item and ref names."""
    if "anyOf" in prop:
        return (
            "any",
            tuple(sorted(map(repr, (shape(p, names) for p in prop["anyOf"])))),
        )
    if "$ref" in prop:
        return ("ref", names(prop["$ref"].rsplit("/", 1)[-1]))
    kind = prop.get("type")
    out = [kind]
    if "enum" in prop:
        out.append(("enum", tuple(sorted(prop["enum"]))))
    if "const" in prop:
        out.append(("const", prop["const"]))
    if kind == "array":
        out.append(("items", shape(prop["items"], names)))
    if kind == "object" and "additionalProperties" in prop:
        out.append(("values", shape(prop["additionalProperties"], names)))
    return tuple(out)


@pytest.mark.parametrize("mine,theirs", PAIRS.items())
def test_each_model_matches_its_published_schema(spec, mine, theirs):
    artifact = spec["components"]["schemas"][theirs]
    model = getattr(models, mine).model_json_schema()
    to_mine = lambda n: BY_ARTIFACT.get(n, n)  # noqa: E731 - artifact name -> mine
    from_pydantic = lambda n: n  # noqa: E731 - pydantic $defs already use my names
    assert set(model["properties"]) == set(artifact["properties"]), "fields differ"
    assert set(model.get("required", [])) == set(artifact.get("required", [])), (
        "required fields differ"
    )
    for name, prop in artifact["properties"].items():
        assert shape(model["properties"][name], from_pydantic) == shape(
            prop, to_mine
        ), f"{mine}.{name} differs from {theirs}.{name}"


def test_models_ignore_unknown_fields_and_keep_nothing_adapter_owned():
    body = served(FakeFoundry(), "orient", Q)
    body["pin"] = {"repo_id": "x"}
    body["ok"] = False
    body["surprise"] = 1
    assert set(models.dump(models.parse(models.Orient, body))).isdisjoint(
        {"pin", "ok", "surprise"}
    )


def test_error_body_shape_and_closed_codes(spec):
    err = spec["components"]["schemas"]["ProductError"]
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
    assert schema_validator("ProductErrorResponse") is not None
