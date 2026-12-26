"""What a released install gets (spec 031 FR-080)."""

import re
import tomllib
from pathlib import Path

import pytest

from foundry_mcp import __version__

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def test_the_pinned_requirements_are_the_locked_versions():
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = {p["name"]: p["version"] for p in lock["package"] if "version" in p}
    pinned = dict(
        re.findall(
            r"^([A-Za-z0-9._-]+)==([^\s;]+)",
            (ROOT / "requirements.lock.txt").read_text(encoding="utf-8"),
            re.MULTILINE,
        )
    )
    assert {"mcp", "httpx", "pydantic"} <= set(pinned)
    assert pinned == {name: locked[name] for name in pinned}


def test_the_version_is_the_same_everywhere():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == __version__
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"foundry-mcp-v{__version__}" in readme
