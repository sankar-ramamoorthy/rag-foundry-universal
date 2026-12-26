"""#548: the screening evaluation was frozen before screening was implemented.

The questions, their expected evidence and both measuring scripts may change only
by a dated amendment in the protocol, made before the screened arm is run; that
amendment updates ``FROZEN.sha256``.
"""

import hashlib
import json
from pathlib import Path

FROZEN = Path(__file__).parents[1] / "DOCS" / "evaluations" / "548-screening"


def _recorded() -> dict[str, str]:
    lines = (FROZEN / "FROZEN.sha256").read_text().splitlines()
    return {name: digest for digest, name in (line.split() for line in lines)}


def test_frozen_files_are_unchanged():
    recorded = _recorded()
    assert set(recorded) == {"questions.json", "judge.py", "degradation.py"}
    for name, digest in recorded.items():
        assert hashlib.sha256((FROZEN / name).read_bytes()).hexdigest() == digest, name


def test_the_suite_has_seventeen_questions_with_expected_evidence():
    spec = json.loads((FROZEN / "questions.json").read_text())
    questions = [
        q for repo in spec["repositories"].values() for q in repo["questions"]
    ]
    assert len(questions) == 17
    assert len({q["id"] for q in questions}) == 17
    assert all(q["evidence"] for q in questions)
