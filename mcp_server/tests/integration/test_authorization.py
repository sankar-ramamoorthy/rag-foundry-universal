import pytest
from mcp import Client

from fake_foundry import GEN_ID, NEW_GEN_ID, OTHER_REPO_ID, REPO_ID
from helpers import PIN, call, failed

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ALL = [
    ("orient_repository", {}),
    ("find_files", {"glob": "**/*"}),
    ("list_declarations", {"path": "httpx/_client.py"}),
    ("read_source", {"path": "README.md"}),
]


@pytest.mark.parametrize("name,args", ALL)
@pytest.mark.parametrize(
    "pin",
    [
        {"repo_id": OTHER_REPO_ID, "generation_id": GEN_ID},
        {"repo_id": REPO_ID, "generation_id": NEW_GEN_ID},
        {"repo_id": OTHER_REPO_ID, "generation_id": NEW_GEN_ID},
    ],
)
async def test_unapproved_pin_denied_before_any_request(server, fake, name, args, pin):
    body = failed(await call(server, name, {**pin, **args}))
    assert body["code"] == "denied"
    assert fake.requests == []


async def test_denial_is_identical_for_every_mismatch(server):
    msgs = set()
    for pin in (
        {"repo_id": OTHER_REPO_ID, "generation_id": GEN_ID},
        {"repo_id": REPO_ID, "generation_id": NEW_GEN_ID},
    ):
        body = failed(await call(server, "orient_repository", pin))
        msgs.add((body["message"], body["recovery"], tuple(body["details"])))
    assert len(msgs) == 1


async def test_malformed_ids_are_invalid_request_before_any_request(server, fake):
    body = failed(
        await call(
            server, "orient_repository", {"repo_id": "x", "generation_id": GEN_ID}
        )
    )
    assert body["code"] == "invalid_request" and fake.requests == []


async def test_no_input_schema_accepts_url_header_origin_or_local_path(server):
    async with Client(server) as c:
        tools = (await c.list_tools()).tools
    forbidden = {
        "ctx",
        "context",
        "url",
        "uri",
        "origin",
        "host",
        "header",
        "headers",
        "local_path",
        "file",
        "base_url",
        "proxy",
    }
    for t in tools:
        assert not forbidden & set(t.input_schema.get("properties", {}))
    assert {t.name for t in tools} == {
        "find_files",
        "find_symbols",
        "get_relationships",
        "list_declarations",
        "open_repository",
        "orient_repository",
        "read_source",
        "trace_symbol",
    }


async def test_only_the_five_get_routes_are_ever_requested(server, fake):
    await call(server, "open_repository")
    for name, args in ALL:
        await call(server, name, {**PIN, **args})
    await call(server, "read_source", {**PIN, "path": ".env"})
    routes = {r.path.rsplit("/", 1)[-1] for r in fake.requests}
    assert routes == {"readiness", "orient", "files", "declarations", "source"}
    assert {r.method for r in fake.requests} == {"GET"}
    assert all(
        r.path.startswith(f"/v1/product/repos/{REPO_ID}/") for r in fake.requests
    )
    banned = (
        "ask",
        "investigat",
        "models",
        "settings",
        "ingest",
        "delete",
        "trace",
        "impact",
        "evidence",
        "gateway",
    )
    assert not any(b in r.path for r in fake.requests for b in banned)
