"""Protocol hygiene through a real subprocess (spec 027 FR-028).

The server is started as a child process over stdio with an approval record whose
origin is a closed local port, so no Foundry (and no network beyond a refused local
connection) is involved. Stdout must carry only protocol messages, and the log on
stderr must not contain a planted path, cursor or secret.
"""

import json
import subprocess
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from fake_foundry import GEN_ID, REPO_ID, approval_data

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

PLANTED_PATH = "PLANTED_PATH_9f3a/secret_module.py"
PLANTED_SECRET = "PLANTED_SECRET_c41e"


@pytest.fixture
def approval_file(tmp_path):
    p = tmp_path / "approval.json"
    p.write_text(
        json.dumps(
            approval_data(
                foundry_origin="http://127.0.0.1:9",
                disclosure_destination=PLANTED_SECRET,
            )
        ),
        encoding="utf-8",
    )
    return p


async def test_stdio_session_lists_and_calls_and_logs_nothing_sensitive(
    approval_file, tmp_path
):
    errlog_path = tmp_path / "stderr.txt"
    with open(errlog_path, "w", encoding="utf-8") as errlog:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "foundry_mcp", "--approval", str(approval_file)],
        )
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 8
                result = await session.call_tool(
                    "read_source",
                    {"repo_id": REPO_ID, "generation_id": GEN_ID, "path": PLANTED_PATH},
                )
                assert result.is_error is True
                assert result.structured_content["code"] == "transport_error"
                result = await session.call_tool(
                    "find_files",
                    {
                        "repo_id": REPO_ID,
                        "generation_id": GEN_ID,
                        "glob": "**",
                        "cursor": "PLANTED_CURSOR_77",
                    },
                )
                assert result.is_error is True
    log = errlog_path.read_text(encoding="utf-8", errors="replace")
    for planted in (PLANTED_PATH, "secret_module", PLANTED_SECRET, "PLANTED_CURSOR_77"):
        assert planted not in log


def run_cli(*args, env_extra=None):
    import os

    env = {k: v for k, v in os.environ.items() if k != "FOUNDRY_MCP_APPROVAL"}
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, "-m", "foundry_mcp", *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )


async def test_without_any_approval_it_starts_and_denies(tmp_path):
    """User Story 1.1 (spec 031), replacing the pilot's refusal to start."""
    env = {"XDG_CONFIG_HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path)}
    server = StdioServerParameters(
        command=sys.executable, args=["-m", "foundry_mcp"], env=env
    )
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert len((await session.list_tools()).tools) == 9
            result = await session.call_tool("open_repository", {})
    assert result.is_error
    assert result.structured_content["code"] == "approvals_invalid"
    assert "foundry-mcp approve" in result.structured_content["recovery"]


def test_refuses_to_start_with_an_incomplete_record(tmp_path):
    p = tmp_path / "a.json"
    data = approval_data()
    del data["generation_id"]
    p.write_text(json.dumps(data), encoding="utf-8")
    done = run_cli("--approval", str(p))
    assert done.returncode == 2 and done.stdout == ""
    assert "generation_id" in done.stderr
    assert "foundry.test" not in done.stderr


def test_env_var_supplies_the_path(tmp_path):
    done = run_cli(env_extra={"FOUNDRY_MCP_APPROVAL": str(tmp_path / "missing.json")})
    assert done.returncode == 2 and "could not be read" in done.stderr


async def test_stdio_store_session_offers_nine_tools_and_logs_nothing_sensitive(
    tmp_path,
):
    from store_helpers import store_data, store_entry, write_data

    path = write_data(
        tmp_path / "approvals.json",
        store_data(
            store_entry(disclosure_destination=PLANTED_SECRET),
            foundry_origin="http://127.0.0.1:9",
        ),
    )
    errlog_path = tmp_path / "stderr.txt"
    with open(errlog_path, "w", encoding="utf-8") as errlog:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "foundry_mcp", "--store", str(path), "--alias", "httpx-dev"],
        )
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert len(tools) == 9
                result = await session.call_tool(
                    "read_source",
                    {"repo_id": REPO_ID, "generation_id": GEN_ID, "path": PLANTED_PATH},
                )
                assert result.is_error is True
                assert result.structured_content["code"] == "transport_error"
                listed = await session.call_tool("list_approved_repositories", {})
                assert listed.is_error is False
    log = errlog_path.read_text(encoding="utf-8", errors="replace")
    for planted in (PLANTED_PATH, "secret_module", PLANTED_SECRET, str(path)):
        assert planted not in log
