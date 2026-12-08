"""#507: one LiteLLM version, installed from the service lockfile at build.

Before this, `llm_service/uv.lock` had no LiteLLM entry and the container
resolved whatever was newest when it was created.
"""

from pathlib import Path
import re
import tomllib

import yaml


ROOT = Path(__file__).resolve().parents[1]
PROJECTS = {
    "root": ROOT,
    "llm_service": ROOT / "llm_service",
}


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _declared_litellm(project: Path) -> str:
    dependencies = _toml(project / "pyproject.toml")["project"]["dependencies"]
    return next(d for d in dependencies if re.match(r"litellm\b", d))


def _locked_litellm(project: Path) -> list[str]:
    return [
        package["version"]
        for package in _toml(project / "uv.lock")["package"]
        if package["name"] == "litellm"
    ]


def _dockerfile_instructions() -> list[str]:
    text = (ROOT / "llm_service" / "Dockerfile").read_text(encoding="utf-8")
    joined = text.replace("\\\n", " ")
    return [
        line.strip()
        for line in joined.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_both_projects_pin_the_same_exact_litellm_version() -> None:
    declared = {name: _declared_litellm(path) for name, path in PROJECTS.items()}

    assert all(re.fullmatch(r"litellm==[0-9][0-9.]*", d) for d in declared.values()), (
        declared
    )
    assert len(set(declared.values())) == 1, declared


def test_both_lockfiles_resolve_the_pinned_version() -> None:
    pinned = _declared_litellm(PROJECTS["llm_service"]).partition("==")[2]

    locked = {name: _locked_litellm(path) for name, path in PROJECTS.items()}

    assert locked == {"root": [pinned], "llm_service": [pinned]}


def test_image_installs_from_the_service_lockfile_at_build_time() -> None:
    instructions = _dockerfile_instructions()

    assert any(
        i.startswith("COPY llm_service/pyproject.toml llm_service/uv.lock ")
        for i in instructions
    )
    syncs = [i for i in instructions if i.startswith("RUN ") and "uv sync" in i]
    # --locked fails the build if the lockfile no longer matches pyproject.
    assert syncs == ["RUN uv sync --locked --no-dev"]


def test_container_start_resolves_nothing() -> None:
    command = next(i for i in _dockerfile_instructions() if i.startswith("CMD "))

    assert '"uv"' not in command, command
    assert command.startswith('CMD ["/app/llm_service/.venv/bin/uvicorn"')


def test_ci_runs_llm_service_tests_against_the_service_lockfile() -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    )
    commands = [
        step["run"]
        for step in workflow["jobs"]["unit-tests"]["steps"]
        if step.get("working-directory") == "llm_service" and "run" in step
    ]

    assert any("uv sync --locked" in c for c in commands), commands
    assert any("uv run --locked pytest tests/" in c for c in commands), commands
