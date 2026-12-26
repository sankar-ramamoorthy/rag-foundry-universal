"""#548 (spec 026 FR-019): rules and decision code cannot change unnoticed."""

import hashlib
from pathlib import Path

import pytest

import shared.source_kind
from src.core import screening
from src.core.screening import versions

pytestmark = pytest.mark.unit

PACKAGE = Path(screening.__file__).parent

# Change a version in versions.py, then record the new digest here.
RECORDED = {
    ("1", "1"): "5a408bfb57c4f222200a5d2cb9e5b10ceb8b1ec1d94d4462817ed0c51805f895"
}


def _digest() -> str:
    digest = hashlib.sha256()
    for path in (
        PACKAGE / "rules.py",
        PACKAGE / "context.py",
        PACKAGE / "decision.py",
        PACKAGE.parent / "codebase" / "screened_tree.py",
    ):
        digest.update(path.read_bytes())
    # Which files are code, configuration or secret by name decides the outcome.
    digest.update(Path(shared.source_kind.__file__).read_bytes())
    return digest.hexdigest()


def test_sources_match_the_recorded_versions():
    key = (versions.POLICY_VERSION, versions.IMPLEMENTATION_VERSION)
    assert RECORDED.get(key) == _digest(), (
        "screening sources changed: raise a version in versions.py and record "
        f"{_digest()} for it"
    )
