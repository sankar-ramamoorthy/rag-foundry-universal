import json

import pytest
from textblocks import texts

from fake_foundry import FakeFile
from helpers import PIN, call, failed, ok

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_single_huge_line_refused_whole_with_numbers(server):
    f = failed(await call(server, "read_source", {**PIN, "path": "huge_line.py"}))
    assert f["code"] == "budget_exceeded"
    assert f["details"]["budget"] == "evidence"
    assert f["details"]["measured_bytes"] > f["details"]["limit_bytes"]
    assert "text" not in json.dumps(f)  # nothing of the source is returned


async def test_a_200_line_read_fits_and_is_measured(server, fake):
    fake.files["wide.py"] = FakeFile("".join(f"{'x' * 100}\n" for _ in range(300)))
    result = await call(
        server,
        "read_source",
        {**PIN, "path": "wide.py", "start_line": 1, "end_line": 200},
    )
    body = ok(result)
    assert body["end_line"] == 200
    total = len(
        json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    ) + sum(len(t.encode()) for t in texts(result))
    assert total <= 64 * 1024


async def test_wide_lines_over_the_evidence_budget_refused_not_clipped(server, fake):
    fake.files["wider.py"] = FakeFile("".join(f"{'y' * 200}\n" for _ in range(300)))
    f = failed(
        await call(
            server,
            "read_source",
            {**PIN, "path": "wider.py", "start_line": 1, "end_line": 200},
        )
    )
    assert f["code"] == "budget_exceeded"
    assert "fewer lines" in f["recovery"].lower()
    smaller = ok(
        await call(
            server,
            "read_source",
            {**PIN, "path": "wider.py", "start_line": 1, "end_line": 80},
        )
    )
    assert smaller["text"].count("\n") == 80


async def test_listing_over_total_budget_refused_not_skipped(server, fake):
    for i in range(50):
        fake.files[f"many/{'d' * 900}{i}.py"] = FakeFile("x\n")
    f = failed(
        await call(server, "find_files", {**PIN, "glob": "many/**", "limit": 50})
    )
    assert f["code"] == "budget_exceeded"
    smaller = ok(
        await call(server, "find_files", {**PIN, "glob": "many/**", "limit": 5})
    )
    assert len(smaller["files"]) == 5
