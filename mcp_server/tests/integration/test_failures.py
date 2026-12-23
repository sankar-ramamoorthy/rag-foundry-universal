import json

import httpx
import pytest

from fake_foundry import NEW_GEN_ID, sha
from helpers import PIN, call, failed

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def body_of(fake, route, mutate):
    real = fake.route

    def respond(request):
        resp = real(route, request.url.path, dict(request.url.params))
        data = json.loads(resp.content)
        mutate(data)
        return httpx.Response(200, json=data)

    fake.overrides[route] = respond


@pytest.mark.parametrize(
    "status,code",
    [
        (400, "invalid_request"),
        (404, "not_found"),
        (413, "resource_limit"),
        (416, "invalid_range"),
        (503, "unavailable"),
    ],
)
async def test_each_product_error_code_is_preserved(server, fake, status, code):
    fake.overrides["orient"] = fake.error(status, code)
    f = failed(await call(server, "orient_repository", PIN))
    assert f["code"] == "upstream" and f["upstream_code"] == code
    assert f["message"] and "upstream words" not in f["message"]


async def test_resource_limit_details_keep_numbers(server, fake):
    fake.overrides["source"] = fake.error(
        413,
        "resource_limit",
        details={
            "limit_type": "lines",
            "max_lines": 500,
            "requested_lines": 900,
            "generation_id": NEW_GEN_ID,
        },
    )
    f = failed(await call(server, "read_source", {**PIN, "path": "README.md"}))
    assert f["details"] == {
        "limit_type": "lines",
        "max_lines": 500,
        "requested_lines": 900,
    }


async def test_malformed_upstream_body(server, fake):
    fake.overrides["orient"] = httpx.Response(200, json={"hello": "world"})
    assert (
        failed(await call(server, "orient_repository", PIN))["code"]
        == "invalid_upstream"
    )


@pytest.mark.parametrize(
    "route,args,mutate",
    [
        (
            "orient",
            {},
            lambda d: d.update(repo_id="44444444-4444-4444-8444-444444444444"),
        ),
        ("orient", {}, lambda d: d.update(generation_id=NEW_GEN_ID)),
        ("orient", {}, lambda d: d.pop("envelope")),
        ("orient", {}, lambda d: d["envelope"].update(generation_id=NEW_GEN_ID)),
        ("source", {"path": "README.md"}, lambda d: d.update(path="other.md")),
        ("source", {"path": "README.md"}, lambda d: d.update(text="tampered\n")),
        ("source", {"path": "README.md"}, lambda d: d.update(start_line=2)),
        ("files", {"glob": "**"}, lambda d: d["files"][0].update(path="/etc/passwd")),
        ("declarations", {"path": "httpx/_client.py"}, lambda d: d.update(path="x.py")),
    ],
)
async def test_upstream_identity_and_integrity_mismatches_rejected(
    server, fake, route, args, mutate
):
    tool = {
        "orient": "orient_repository",
        "source": "read_source",
        "files": "find_files",
        "declarations": "list_declarations",
    }[route]
    body_of(fake, route, mutate)
    f = failed(await call(server, tool, {**PIN, **args}))
    assert f["code"] == "invalid_upstream"


async def test_too_many_rows_rejected(server, fake):
    body_of(fake, "files", lambda d: d["files"].extend(d["files"] * 60))
    f = failed(await call(server, "find_files", {**PIN, "glob": "**", "limit": 2}))
    assert f["code"] == "invalid_upstream"


async def test_wrong_hash_rejected_with_correct_text(server, fake):
    body_of(fake, "source", lambda d: d.update(returned_text_sha256=sha("other")))
    assert (
        failed(await call(server, "read_source", {**PIN, "path": "README.md"}))["code"]
        == "invalid_upstream"
    )


async def test_timeout_is_reported_and_not_retried(server, fake):
    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    fake.overrides["source"] = slow
    f = failed(await call(server, "read_source", {**PIN, "path": "README.md"}))
    assert f["code"] == "timeout" and len(fake.requests) == 1


async def test_framework_type_errors_are_not_disguised(server):
    from mcp import Client

    async with Client(server) as c:
        r = await c.call_tool("find_files", {**PIN, "glob": "**", "limit": "many"})
    assert r.is_error is True


@pytest.mark.parametrize(
    "args",
    [
        {"path": "../x"},
        {"path": "/abs"},
        {"path": "a\\b"},
        {"path": ""},
        {"path": "README.md", "start_line": 0},
        {"path": "README.md", "start_line": 5, "end_line": 4},
        {"path": "README.md", "end_line": 500},
    ],
)
async def test_bad_inputs_rejected_before_any_request(server, fake, args):
    f = failed(await call(server, "read_source", {**PIN, **args}))
    assert f["code"] == "invalid_request" and fake.requests == []
