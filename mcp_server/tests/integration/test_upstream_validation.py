"""Successful upstream answers are validated, and adapter-owned fields are protected
(review of PR #574, finding 3; spec 027 FR-023)."""

import json

import httpx
import pytest
from fake_foundry import GEN_ID, NEW_GEN_ID, REPO_ID, FakeFoundry
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

OTHER = "44444444-4444-4444-8444-444444444444"

CASES = {
    "orient": ("orient_repository", {}, {"generation_id": GEN_ID}),
    "files": ("find_files", {"glob": "**"}, {"generation_id": GEN_ID, "pattern": "**"}),
    "declarations": (
        "list_declarations",
        {"path": "httpx/_client.py"},
        {"generation_id": GEN_ID, "path": "httpx/_client.py"},
    ),
    "source": (
        "read_source",
        {"path": "README.md"},
        {
            "generation_id": GEN_ID,
            "path": "README.md",
            "start_line": "1",
            "end_line": "80",
        },
    ),
}


def serve(fake: FakeFoundry, route: str, mutate) -> None:
    """Serve the fake's valid body for ``route`` after ``mutate`` has altered it."""
    real = fake.route

    def respond(request):
        resp = real(route, request.url.path, dict(request.url.params))
        body = json.loads(resp.content)
        mutate(body)
        return httpx.Response(200, json=body)

    fake.overrides[route] = respond


@pytest.mark.parametrize("route", CASES)
async def test_an_upstream_pin_cannot_overwrite_the_approved_pin(server, fake, route):
    tool, args, _ = CASES[route]
    serve(
        fake,
        route,
        lambda b: b.update(
            pin={"repo_id": OTHER, "generation_id": NEW_GEN_ID, "commit_sha": "evil"},
            ok=False,
            still_current=False,
            next_cursor_extra="x",
        ),
    )
    body = ok(await call(server, tool, {**PIN, **args}))
    assert body["pin"] == {
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": body["pin"]["commit_sha"],
    }
    assert body["pin"]["repo_id"] == REPO_ID and body["ok"] is True
    assert "next_cursor_extra" not in body and "still_current" not in body


async def test_open_repository_ignores_upstream_extras(server, fake):
    serve(
        fake,
        "readiness",
        lambda b: b.update(pin={"x": 1}, still_current=False, alias="evil", ok=False),
    )
    body = ok(await call(server, "open_repository"))
    assert body["still_current"] is True and body["alias"] == "httpx-dev"
    assert body["pin"]["repo_id"] == REPO_ID


def required_paths(route):
    """Every required field of the route's body, top level and nested, from the
    published schema (the fake serves each variant that has them)."""
    from fake_foundry import _SPEC

    schemas = _SPEC["components"]["schemas"]
    top = {
        "orient": "ProductOrient",
        "files": "ProductFiles",
        "declarations": "ProductDeclarations",
        "source": "ProductSource",
    }[route]
    paths = [(name,) for name in schemas[top]["required"]]
    paths += [("envelope", name) for name in schemas["EvidenceEnvelope"]["required"]]
    if route == "files":
        paths += [("files", 0, n) for n in schemas["ProductFile"]["required"]]
    if route == "declarations":
        paths += [("occurrences", 0, n) for n in schemas["DeclarationItem"]["required"]]
    return paths


def drop(body, path):
    node = body
    for step in path[:-1]:
        node = node[step]
    del node[path[-1]]


@pytest.mark.parametrize(
    "route,path",
    [(r, p) for r in CASES for p in required_paths(r)],
    ids=lambda v: v if isinstance(v, str) else ".".join(map(str, v)),
)
async def test_a_missing_required_field_is_rejected(server, fake, route, path):
    tool, args, _ = CASES[route]
    serve(fake, route, lambda b: drop(b, path))
    body = failed(await call(server, tool, {**PIN, **args}))
    assert body["code"] == "invalid_upstream"
    assert path[-1] not in json.dumps(body)  # nothing upstream is echoed


@pytest.mark.parametrize(
    "route,mutate",
    [
        ("source", lambda b: b.update(source_kind="source")),
        ("source", lambda b: b.update(representation="exact")),
        ("source", lambda b: b.update(complete_file="yes")),
        ("source", lambda b: b.update(total_lines="2")),
        ("declarations", lambda b: b.update(coverage="complete")),
        ("declarations", lambda b: b["occurrences"][0].update(ordinal="0")),
        ("files", lambda b: b["files"][0].update(source_status="gone")),
        ("files", lambda b: b["files"][0].update(total_lines=True)),
        ("orient", lambda b: b["languages"].update(python="many")),
        ("orient", lambda b: b.update(manifests="none")),
        ("source", lambda b: b["envelope"].update(coverage="everything")),
        ("source", lambda b: b["envelope"].update(limitations="none")),
    ],
)
async def test_wrong_types_enums_and_constants_are_rejected(
    server, fake, route, mutate
):
    tool, args, _ = CASES[route]
    serve(fake, route, mutate)
    body = failed(await call(server, tool, {**PIN, **args}))
    assert body["code"] == "invalid_upstream"


async def test_readiness_must_say_ready_with_a_generation(server, fake):
    serve(fake, "readiness", lambda b: b.update(status="pending"))
    assert failed(await call(server, "open_repository"))["code"] == "invalid_upstream"
    serve(fake, "readiness", lambda b: b.pop("generation_id"))
    assert failed(await call(server, "open_repository"))["code"] == "invalid_upstream"


async def test_absent_optional_fields_stay_absent_and_nulls_stay_null(server, fake):
    def strip(b):
        b.pop("next_start_line", None)
        b.pop("source_kind", None)
        b.pop("text_sha256", None)

    serve(fake, "source", strip)
    body = ok(await call(server, "read_source", {**PIN, "path": "README.md"}))
    assert "source_kind" not in body and "text_sha256" not in body  # not invented
    listing = ok(await call(server, "find_files", {**PIN, "glob": "README.md"}))
    assert listing["files"][0]["unavailable_reason"] is None  # null kept as sent


@pytest.mark.parametrize(
    "mutate",
    [
        # an inventory that says it is verified empty cannot list or continue
        lambda b: b.update(coverage="verified_empty"),
        lambda b: b.update(coverage="verified_empty", occurrences=[], next_cursor="x"),
        # nor can one that says it is unavailable
        lambda b: b.update(coverage="unavailable"),
        lambda b: b.update(coverage="unavailable", occurrences=[], next_cursor="x"),
    ],
)
async def test_contradictory_empty_inventories_are_rejected(server, fake, mutate):
    """Review of dce02cc, finding 4: `httpx/_client.py` has declarations, so
    claiming it is verified empty or unavailable is demonstrably inconsistent."""
    tool, args, _ = CASES["declarations"]
    serve(fake, "declarations", mutate)
    body = failed(await call(server, tool, {**PIN, **args}))
    assert body["code"] == "invalid_upstream"


async def test_honest_empty_inventories_are_still_accepted(server, fake):
    tool, _, _ = CASES["declarations"]
    for path in ("Case.py", "README.md"):  # verified_empty, unavailable
        body = ok(await call(server, tool, {**PIN, "path": path}))
        assert body["occurrences"] == [] and body["next_cursor"] is None
