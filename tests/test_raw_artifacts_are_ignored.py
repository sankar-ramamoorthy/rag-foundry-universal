"""Issue #514: raw runtime artifacts must be ignored by Git.

Ignore rules stop accidental `git add`; they do not stop `git add -f` or a copy
under another name. See DOCS/proposals/raw-artifact-commit-enforcement.md.
"""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _ignored(path: str) -> bool:
    done = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", path], cwd=ROOT
    )
    assert done.returncode in (0, 1), f"git check-ignore failed for {path}"
    return done.returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        # provider captures: the Compose runtime mount, and a local run
        "volumes/llm-runtime/provider-captures/2026-01-01/record.json",
        "provider-captures/2026-01-01/record.json",
        "llm_service/provider-capture/2026-01-01/record.json",
        # replay records: by default written next to the capture
        "record.replay-20260101T000000Z.json",
        "DOCS/test_results/record.replay-20260101T000000Z.json",
        # indexed raw evaluation evidence
        "DOCS/test_results/_raw/run.json",
        # raw investigation records
        "investigation-records/run.json",
        "rag_orchestrator/investigation-records/run.json",
        # runtime logs
        "service.log",
        "logs/service.txt",
        "rag_orchestrator/logs/run.out",
        "llm-log-review/all.txt",
    ],
)
def test_raw_artifact_locations_are_ignored(path):
    assert _ignored(path)


@pytest.mark.parametrize(
    "path",
    [
        "llm_service/src/core/provider_capture.py",
        "llm_service/tests/core/test_provider_capture.py",
        "scripts/replay_llm_capture.py",
        "llm_service/src/core/logging_config.py",
        "DOCS/deployment/llm-provider-request-capture.md",
    ],
)
def test_source_and_documentation_stay_tracked(path):
    assert not _ignored(path)
