import json

import httpx
import pytest
from textblocks import texts
from mcp import Client

from fake_foundry import COMMIT, GEN_ID, REPO_ID, encode_cursor
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_exactly_eight_read_only_tools(server):
    async with Client(server) as c:
        tools = (await c.list_tools()).tools
    assert sorted(t.name for t in tools) == [
        "find_files",
        "find_symbols",
        "get_relationships",
        "list_declarations",
        "open_repository",
        "orient_repository",
        "read_source",
        "trace_symbol",
    ]
    for t in tools:
        assert t.annotations is not None
        assert t.annotations.read_only_hint is True
        assert t.annotations.destructive_hint is False


async def test_descriptions_state_their_limitations(server):
    async with Client(server) as c:
        d = {t.name: t.description or "" for t in (await c.list_tools()).tools}
    assert "`*` matches within one path component" in d["find_files"]
    assert "recursive only as a complete component" in d["find_files"]
    assert "FILES, not symbols" in d["find_files"]
    assert "NOT proof that a file has no declarations" in d["list_declarations"]
    assert "at most 200 lines" in d["read_source"]
    assert "does not search" in d["read_source"]


async def test_open_returns_pin_and_still_current_without_envelope(server, fake):
    body = ok(await call(server, "open_repository", {"alias": "httpx-dev"}))
    assert body["pin"] == {
        "repo_id": REPO_ID,
        "generation_id": GEN_ID,
        "commit_sha": COMMIT,
    }
    assert body["still_current"] is True and "envelope" not in body
    assert fake.paths_requested() == [("GET", f"/v1/product/repos/{REPO_ID}/readiness")]


async def test_open_with_other_alias_denied_before_any_request(server, fake):
    body = failed(await call(server, "open_repository", {"alias": "other"}))
    assert body["code"] == "denied" and fake.requests == []


async def test_orient_keeps_envelope_and_heuristic_fields(server):
    body = ok(await call(server, "orient_repository", PIN))
    assert body["envelope"]["schema_version"] == "1"
    assert body["heuristic_fields"] == ["services"]
    assert body["pin"]["generation_id"] == GEN_ID


async def test_find_files_defaults_and_both_cases_and_nested_dirs(server, fake):
    body = ok(await call(server, "find_files", {**PIN, "glob": "httpx/**/*.py"}))
    paths = [f["path"] for f in body["files"]]
    assert paths == [
        "httpx/_client.py",
        "httpx/_transports/asgi.py",
        "httpx/_transports/default.py",
    ]
    assert fake.requests[0].query["limit"] == "20"
    both = ok(await call(server, "find_files", {**PIN, "glob": "*.py"}))
    assert {"Case.py", "case.py"} <= {f["path"] for f in both["files"]}


async def test_find_files_single_star_does_not_cross_directories(server):
    body = ok(await call(server, "find_files", {**PIN, "glob": "httpx/*.py"}))
    assert [f["path"] for f in body["files"]] == ["httpx/_client.py"]


async def test_duplicate_file_names_in_different_folders(server):
    body = ok(await call(server, "find_files", {**PIN, "glob": "**/index.md"}))
    assert [f["path"] for f in body["files"]] == ["docs/index.md", "other/index.md"]


async def test_withheld_files_stay_withheld_with_reason(server):
    body = ok(await call(server, "find_files", {**PIN, "glob": "**/*", "limit": 50}))
    by = {f["path"]: f for f in body["files"]}
    assert by[".env"]["source_status"] == "unavailable"
    assert by[".env"]["unavailable_reason"] == "secret_file_name"
    assert by["config/token.py"]["unavailable_reason"] == "credential_detected"
    f = failed(await call(server, "read_source", {**PIN, "path": ".env"}))
    assert f["upstream_code"] == "unavailable"
    assert f["details"] == {"reason": "secret_file_name"}


async def test_find_files_pagination_with_bound_cursor(server, fake):
    first = ok(await call(server, "find_files", {**PIN, "glob": "**/*", "limit": 5}))
    assert len(first["files"]) == 5 and first["next_cursor"]
    assert first["next_cursor"] != encode_cursor(5)  # wrapped, opaque
    second = ok(
        await call(
            server,
            "find_files",
            {**PIN, "glob": "**/*", "limit": 5, "cursor": first["next_cursor"]},
        )
    )
    first_paths = {f["path"] for f in first["files"]}
    second_paths = {f["path"] for f in second["files"]}
    assert not first_paths & second_paths
    assert fake.requests[-1].query["cursor"] == encode_cursor(5)


async def test_cursor_for_another_glob_refused_before_any_request(server, fake):
    first = ok(await call(server, "find_files", {**PIN, "glob": "**/*", "limit": 5}))
    n = len(fake.requests)
    f = failed(
        await call(
            server,
            "find_files",
            {**PIN, "glob": "**/*.md", "cursor": first["next_cursor"]},
        )
    )
    assert f["code"] == "invalid_request" and len(fake.requests) == n


async def test_list_declarations_keeps_nullables_and_coverage(server):
    body = ok(
        await call(server, "list_declarations", {**PIN, "path": "httpx/_client.py"})
    )
    assert body["occurrences"][1]["owner_ordinal"] == 0
    assert body["occurrences"][1]["start_line"] is None
    assert body["coverage"] == "partial" and body["scope"] == "file"


async def test_no_inventory_reported_unavailable_never_as_empty(server):
    body = ok(await call(server, "list_declarations", {**PIN, "path": "README.md"}))
    assert body["occurrences"] == []
    assert body["coverage"] == "unavailable" and body["reason"]


async def test_read_source_defaults_to_80_lines_and_sends_both_bounds(server, fake):
    body = ok(await call(server, "read_source", {**PIN, "path": "big/long.py"}))
    q = fake.requests[0].query
    assert (q["start_line"], q["end_line"]) == ("1", "80")
    assert (body["start_line"], body["end_line"]) == (1, 80)
    assert body["next_start_line"] == 81 and body["complete_file"] is False
    assert body["source_kind"] == "code"
    assert body["representation"] == "stored_source"


async def test_direct_reread_of_a_range_is_exact(server):
    body = ok(
        await call(
            server,
            "read_source",
            {**PIN, "path": "big/long.py", "start_line": 494, "end_line": 571},
        )
    )
    lines = body["text"].splitlines()
    assert len(lines) == 78 and lines[0] == "line 494" and lines[-1] == "line 571"
    import hashlib

    assert (
        body["returned_text_sha256"]
        == hashlib.sha256(body["text"].encode()).hexdigest()
    )


async def test_citation_across_contiguous_pages_versus_a_gap(server):
    a = ok(
        await call(
            server,
            "read_source",
            {**PIN, "path": "big/long.py", "start_line": 1, "end_line": 80},
        )
    )
    b = ok(
        await call(
            server,
            "read_source",
            {
                **PIN,
                "path": "big/long.py",
                "start_line": a["next_start_line"],
                "end_line": 160,
            },
        )
    )
    c = ok(
        await call(
            server,
            "read_source",
            {**PIN, "path": "big/long.py", "start_line": 162, "end_line": 200},
        )
    )
    assert b["start_line"] == a["end_line"] + 1  # contiguous
    assert c["start_line"] == b["end_line"] + 2  # a one-line gap is visible
    joined = a["text"] + b["text"]
    assert joined.splitlines()[-1] == "line 160"


async def test_end_of_file_gives_total_lines_and_complete_digest(server):
    body = ok(await call(server, "read_source", {**PIN, "path": "README.md"}))
    assert body["source_kind"] == "documentation"
    assert body["complete_file"] is True and body["total_lines"] == 2
    assert body["text_sha256"] == body["returned_text_sha256"]
    assert body["next_start_line"] is None


async def test_empty_file_read_reports_invalid_range_as_foundry_does(server):
    f = failed(await call(server, "read_source", {**PIN, "path": "empty.py"}))
    assert f["code"] == "upstream" and f["upstream_code"] == "invalid_range"


async def test_escaped_unicode_roundtrips_exactly(server):
    body = ok(await call(server, "read_source", {**PIN, "path": "unicode.py"}))
    assert body["text"] == 's = "\\u00e9"\nt = "é€😀"\n'
    again = await call(server, "read_source", {**PIN, "path": "unicode.py"})
    block = json.loads(texts(again)[0])
    assert block["text"] == body["text"]


async def test_mixed_case_paths_are_distinct(server):
    a = ok(await call(server, "read_source", {**PIN, "path": "Case.py"}))
    b = ok(await call(server, "read_source", {**PIN, "path": "case.py"}))
    assert a["text"] == "x = 1\n" and b["text"] == "y = 2\n"


async def test_a_long_upstream_cursor_is_continued_under_its_original_scope(
    server, fake
):
    """Regression (review of PR #574): follow a 3,306-character upstream cursor
    through the tool and back, and Foundry receives the original cursor."""
    long_cursor = "A" * 3306
    real = fake.route

    def respond(request):
        q = dict(request.url.params)
        had_cursor = bool(q.pop("cursor", None))  # the fake cannot decode this one
        body = json.loads(real("files", request.url.path, q).content)
        body["next_cursor"] = None if had_cursor else long_cursor
        return httpx.Response(200, json=body)

    fake.overrides["files"] = respond
    first = ok(await call(server, "find_files", {**PIN, "glob": "**/*", "limit": 5}))
    assert first["next_cursor"] and first["next_cursor"] != long_cursor
    second = ok(
        await call(
            server,
            "find_files",
            {**PIN, "glob": "**/*", "limit": 5, "cursor": first["next_cursor"]},
        )
    )
    assert second["pin"]["generation_id"] == GEN_ID
    assert fake.requests[-1].query["cursor"] == long_cursor
