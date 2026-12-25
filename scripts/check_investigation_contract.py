"""
Compare Foundry's investigation adapter with the service's private contract file
(spec 023, FR-051). The file is not stored in this repository.

    cd rag_orchestrator
    ../.venv/bin/python ../scripts/check_investigation_contract.py <openapi.json>

Two files are pinned while spec 030's transition lasts: the current contract and
the previous one, which Foundry still accepts with a repository list.

Exit code 0 only if the file is a pinned one and Foundry is compatible with it,
1 if it differs or is incompatible, 2 if it cannot be read. It never skips.
Nothing from the file is printed except route, schema and member names.
"""

import asyncio
import copy
import hashlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONSUMER = ROOT / "rag_orchestrator/tests/contracts/investigation_consumer.json"
for _path in (ROOT, ROOT / "rag_orchestrator", ROOT / "rag_orchestrator/tests"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


PASS_HEADER = "X-Foundry-Evidence-Pass"


def adapter_request():
    """The body and headers the adapter really sends."""
    import httpx
    import investigation_bodies as bodies  # pyright: ignore[reportMissingImports]
    from src.core.config import get_settings  # pyright: ignore[reportMissingImports]
    from src.core.investigation_http import HttpInvestigationBackend  # pyright: ignore[reportMissingImports]

    sent = []

    def answer(request):
        sent.append(request)
        return httpx.Response(202, json={"run_id": bodies.RUN, "status": "queued"})

    backend = HttpInvestigationBackend(
        "https://service.invalid",
        "t",
        bodies.ALIAS,
        transport=httpx.MockTransport(answer),
    )
    # A synthetic secret, so that the adapter sends a pass to be checked.
    with patch.dict(os.environ, {"INVESTIGATE_RUN_SECRET": "synthetic"}):
        get_settings.cache_clear()
        try:
            asyncio.run(backend.submit(bodies.REPO, bodies.GEN, "Where is reset?"))
        finally:
            get_settings.cache_clear()
    (request,) = sent
    return json.loads(request.content), request.headers


def _branches(schema, schemas):
    """A schema with `$ref` and `oneOf`/`anyOf` followed."""
    if "$ref" in schema:
        yield from _branches(schemas[schema["$ref"].rsplit("/", 1)[-1]], schemas)
        return
    options = schema.get("oneOf") or schema.get("anyOf")
    if options:
        for option in options:
            yield from _branches(option, schemas)
        return
    yield schema


def _undeclared(mine, theirs, schemas, path):
    """Members Foundry reads that the contract does not declare, and members
    Foundry requires that the contract does not require."""
    if "$ref" in mine:
        return  # compared once, under its own name
    for branch in _branches(theirs, schemas):
        if "items" in mine and "items" in branch:
            yield from _undeclared(mine["items"], branch["items"], schemas, f"{path}[]")
        declared = branch.get("properties")
        for name in mine.get("required", []):
            if name not in branch.get("required", []):
                yield f"{path}.{name}: Foundry requires it, the contract does not"
        for name, member in mine.get("properties", {}).items():
            if declared is None or name not in declared:
                yield f"{path}.{name}: read by Foundry, not declared by the contract"
            else:
                yield from _undeclared(
                    member, declared[name], schemas, f"{path}.{name}"
                )


def _request_problems(mine, theirs, schemas):
    """The other direction: Foundry must send everything the contract requires,
    and nothing it does not declare. Foundry may require more of itself."""
    for branch in _branches(theirs, schemas):
        for name in branch.get("required", []):
            if name not in mine.get("required", []):
                yield f"SubmitRequest.{name}: required by the contract, not sent"
        for name in mine.get("properties", {}):
            if name not in branch.get("properties", {}):
                yield f"SubmitRequest.{name}: sent by Foundry, not declared"


def _route_problems(paths, consumer):
    errata = {
        (e["method"], e["served"]): e["declared"] for e in consumer["pinned"]["errata"]
    }
    for method, served in consumer["routes"]:
        declared = errata.get((method, served))
        if declared is None:
            if method not in paths.get(served, {}):
                yield f"route missing: {method.upper()} {served}"
        elif method in paths.get(served, {}) or method not in paths.get(declared, {}):
            yield f"listed erratum no longer matches: {method.upper()} {served}"


def _member_problems(schemas, consumer):
    for name, definition in consumer["definitions"].items():
        if name not in schemas:
            yield f"schema missing: {name}"
        elif name == "SubmitRequest":
            yield from _request_problems(definition, schemas[name], schemas)
        else:
            yield from _undeclared(definition, schemas[name], schemas, name)


def _body_problems(spec, schemas, pass_declared):
    """What the adapter sends and reads, validated against the file."""
    import investigation_bodies as bodies  # pyright: ignore[reportMissingImports]
    from jsonschema import Draft202012Validator

    request, headers = adapter_request()
    for name, body in [("SubmitRequest", request), *bodies.examples()]:
        if name not in schemas:
            yield f"schema missing: {name}"
            continue
        root = {
            "$ref": f"#/components/schemas/{name}",
            "components": spec["components"],
        }
        for item in Draft202012Validator(root).iter_errors(body):
            where = "/".join(str(p) for p in item.absolute_path)
            yield f"{name}: example invalid at '{where}' ({item.validator})"
    submit = spec.get("paths", {}).get("/v1/investigations", {}).get("post", {})
    declared = {
        p.get("name"): p.get("schema", {})
        for p in submit.get("parameters", [])
        if p.get("in") == "header"
    }
    wanted = ["Idempotency-Key", *([PASS_HEADER] if pass_declared else [])]
    for name in wanted:
        if name not in declared:
            yield f"the submit route declares no {name}"
        elif not Draft202012Validator(declared[name]).is_valid(headers.get(name)):
            yield f"the adapter's {name} does not match its schema"


def _vocabulary_problems(schemas, consumer):
    for name, mine, complete in (
        ("StopReason", "stop_reasons", True),
        ("ErrorCode", "error_codes", False),
    ):
        theirs = set(schemas.get(name, {}).get("enum", []))
        ours = set(consumer[mine])
        if complete and theirs - ours:
            yield f"{name} without handling: {sorted(theirs - ours)}"
        if ours - theirs:
            yield f"{name} the contract does not list: {sorted(ours - theirs)}"
    statuses = set(
        schemas.get("SubmitResponse", {})
        .get("properties", {})
        .get("status", {})
        .get("enum", [])
    )
    if statuses - set(consumer["statuses"]):
        yield f"status without handling: {sorted(statuses)}"


def _without(consumer, undeclared):
    """`consumer` without the members an older contract does not declare."""
    consumer = copy.deepcopy(consumer)
    for dotted in undeclared:
        name, *path, member = dotted.split(".")
        node = consumer["definitions"][name]
        for part in path:
            node = node["properties"][part]
        del node["properties"][member]
    return consumer


def problems(spec, consumer, undeclared=()):
    """Every way `spec` disagrees with what Foundry sends and reads."""
    pass_declared = not undeclared
    consumer = _without(consumer, undeclared)
    schemas = spec.get("components", {}).get("schemas", {})
    return [
        *_route_problems(spec.get("paths", {}), consumer),
        *_member_problems(schemas, consumer),
        *_body_problems(spec, schemas, pass_declared),
        *_vocabulary_problems(schemas, consumer),
    ]


def main(argv, consumer=None):
    if len(argv) != 1:
        print(__doc__)
        return 2
    consumer = consumer or json.loads(CONSUMER.read_text(encoding="utf-8"))
    accepted = [consumer["pinned"], consumer.get("transition")]
    try:
        raw = Path(argv[0]).read_bytes()
    except OSError as exc:
        print(f"FAIL: the contract file cannot be read ({type(exc).__name__})")
        return 2
    digest = hashlib.sha256(raw).hexdigest()
    pinned = next((p for p in accepted if p and p["sha256"] == digest), None)
    if pinned is None:
        print(f"FAIL: SHA-256 {digest} is not the pinned {accepted[0]['sha256']}")
        return 1
    spec = json.loads(raw.decode("utf-8"))
    version = spec.get("info", {}).get("version")
    found = problems(
        spec, {**consumer, "pinned": pinned}, pinned.get("undeclared", ())
    )
    if version != pinned["version"]:
        found.append(f"version {version} is not {pinned['version']}")
    for line in found:
        print(f"FAIL: {line}")
    if not found:
        print(
            f"OK: compatible with {version}, SHA-256 {digest}, "
            f"with {len(pinned['errata'])} listed erratum applied"
        )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
