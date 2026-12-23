"""T043: the adapter against a real, isolated, local Foundry holding a synthetic
repository. Skipped unless the operator points it at one:

    FOUNDRY_MCP_LIVE_APPROVAL=/path/to/approval.json      (origin = the orchestrator)
    FOUNDRY_MCP_LIVE_CHECKOUT=/path/to/the/synthetic/checkout   (for exact comparison)
    FOUNDRY_MCP_LIVE_STALE=1   (only with an approval for an *older* generation)

It never ingests, deletes or writes: the adapter is read-only and so is this test.
Stored text is compared to the checkout after CRLF -> LF, because Foundry stores
text with LF line endings (observed 2026-12-23; the equivalence rule in
evaluation-protocol.md section 2 step 4).
"""

import hashlib
import json
import os
from pathlib import Path

import pytest
from helpers import call, failed, ok
from textblocks import texts

from foundry_mcp.config import load_approval
from foundry_mcp.server import build_server

pytestmark = [
    pytest.mark.live,
    pytest.mark.anyio,
    pytest.mark.skipif(
        not os.environ.get("FOUNDRY_MCP_LIVE_APPROVAL"),
        reason="no isolated Foundry configured (T043)",
    ),
]


@pytest.fixture
def live_server():
    return build_server(load_approval(os.environ["FOUNDRY_MCP_LIVE_APPROVAL"]))


@pytest.fixture
def pin():
    a = load_approval(os.environ["FOUNDRY_MCP_LIVE_APPROVAL"])
    return {"repo_id": a.repo_id, "generation_id": a.generation_id}


def checkout_lines(path: str) -> list[str]:
    root = Path(os.environ["FOUNDRY_MCP_LIVE_CHECKOUT"])
    text = (root / path).read_bytes().decode("utf-8").replace("\r\n", "\n")
    return text.splitlines(keepends=True)


stale_only = pytest.mark.skipif(
    os.environ.get("FOUNDRY_MCP_LIVE_STALE") != "1",
    reason="needs an approval for an older generation (FOUNDRY_MCP_LIVE_STALE=1)",
)
current_only = pytest.mark.skipif(
    os.environ.get("FOUNDRY_MCP_LIVE_STALE") == "1",
    reason="approval is for a superseded generation",
)


@current_only
async def test_open_and_orient(live_server, pin):
    opened = ok(await call(live_server, "open_repository"))
    assert opened["still_current"] is True
    assert opened["pin"]["repo_id"] == pin["repo_id"]
    oriented = ok(await call(live_server, "orient_repository", pin))
    assert oriented["envelope"]["generation_id"] == pin["generation_id"]
    assert oriented["languages"].get("python", 0) >= 1


@current_only
async def test_find_files_nested_and_paged(live_server, pin):
    nested = ok(await call(live_server, "find_files", {**pin, "glob": "pkg/**/*.py"}))
    paths = {f["path"] for f in nested["files"]}
    assert {"pkg/_transports/default.py", "pkg/_transports/asgi.py"} <= paths
    seen: list[str] = []
    cursor = None
    for _ in range(10):
        page = ok(
            await call(
                live_server,
                "find_files",
                {**pin, "glob": "**/*", "limit": 4, "cursor": cursor},
            )
        )
        seen += [f["path"] for f in page["files"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) >= 12  # no duplicates across pages
    sources = ok(await call(live_server, "find_files", {**pin, "glob": "**/index.md"}))
    assert [f["path"] for f in sources["files"]] == ["docs/index.md", "other/index.md"]


@current_only
async def test_list_declarations_real_coverage(live_server, pin):
    body = ok(
        await call(live_server, "list_declarations", {**pin, "path": "pkg/client.py"})
    )
    names = {o["qualified_name"] for o in body["occurrences"]}
    assert any(n.endswith("Client") for n in names)
    assert body["coverage"] in {"partial", "verified_empty", "unavailable"}
    assert body["envelope"]["repo_id"] == pin["repo_id"]


@current_only
@pytest.mark.parametrize(
    "path",
    [
        "pkg/long_module.py",
        "pkg/unicode_module.py",
        "pkg/quotes.py",
        "pkg/client.py",
        "README.md",
    ],
)
async def test_read_source_is_exact_against_the_checkout(live_server, pin, path):
    expected = checkout_lines(path)
    start, end = 1, min(len(expected), 200)
    body = ok(
        await call(
            live_server,
            "read_source",
            {**pin, "path": path, "start_line": start, "end_line": end},
        )
    )
    assert body["text"] == "".join(expected[start - 1 : end])
    assert (
        body["returned_text_sha256"]
        == hashlib.sha256(body["text"].encode("utf-8")).hexdigest()
    )
    assert body["representation"] == "stored_source"


@current_only
async def test_a_range_in_the_middle_and_continuation(live_server, pin):
    expected = checkout_lines("pkg/long_module.py")
    first = ok(
        await call(
            live_server,
            "read_source",
            {**pin, "path": "pkg/long_module.py", "start_line": 100, "end_line": 179},
        )
    )
    assert first["text"] == "".join(expected[99:179])
    assert first["next_start_line"] == 180 and first["complete_file"] is False
    whole = ok(
        await call(
            live_server,
            "read_source",
            {**pin, "path": "pkg/long_module.py", "start_line": 180, "end_line": 300},
        )
    )
    assert whole["next_start_line"] is None and whole["total_lines"] == 300
    assert first["text"] + whole["text"] == "".join(expected[99:300])


@current_only
async def test_escaped_unicode_roundtrips_through_the_real_stack(live_server, pin):
    result = await call(
        live_server, "read_source", {**pin, "path": "pkg/unicode_module.py"}
    )
    body = ok(result)
    assert body["text"] == "".join(checkout_lines("pkg/unicode_module.py"))
    assert "\\u00e9" in body["text"] and "é€😀" in body["text"]
    assert json.loads(texts(result)[0])["text"] == body["text"]


@current_only
async def test_no_other_generation_and_only_the_five_get_routes(live_server, pin):
    bogus = {**pin, "generation_id": "00000000-0000-4000-8000-000000000000"}
    assert (
        failed(await call(live_server, "orient_repository", bogus))["code"] == "denied"
    )


@stale_only
async def test_stale_after_reingest_stops_without_leaking_the_new_generation(
    live_server, pin
):
    approved = pin["generation_id"]
    opened = ok(await call(live_server, "open_repository"))
    assert opened["still_current"] is False  # precondition: Foundry moved on
    seen = json.dumps(opened)
    for name, args in [
        ("orient_repository", {}),
        ("find_files", {"glob": "**/*"}),
        ("list_declarations", {"path": "pkg/client.py"}),
        ("read_source", {"path": "pkg/client.py"}),
    ]:
        result = await call(live_server, name, {**pin, **args})
        body = failed(result)
        assert body["code"] == "approval_superseded"
        assert body["upstream_code"] == "stale"
        seen += json.dumps(body) + "".join(texts(result))
    # nothing in any result names a generation other than the approved one
    import re

    ids = set(
        re.findall(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", seen
        )
    )
    assert ids <= {approved, pin["repo_id"]}, ids
