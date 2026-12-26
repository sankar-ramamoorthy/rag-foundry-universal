"""#191: the head the gate expects is Alembic's own, read without Alembic."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from shared import schema_version

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def alembic_scripts():
    return ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))


def test_head_and_history_match_alembic(alembic_scripts):
    assert [schema_version.expected_head()] == alembic_scripts.get_heads()
    revisions = [s.revision for s in alembic_scripts.walk_revisions()]
    assert set(schema_version.migrations()) == set(revisions)
    state, pending = schema_version.compare(None)
    assert state == "behind"
    assert pending == revisions[::-1]


def test_states():
    head = schema_version.expected_head()
    previous = schema_version.migrations()[head][0]
    assert schema_version.compare(head) == ("current", [])
    assert schema_version.compare(previous) == ("behind", [head])
    assert schema_version.compare("99999999_later") == ("unknown", [])


def write(directory, revision, down):
    path = directory / f"{revision}.py"
    path.write_text(f"revision: str = {revision!r}\ndown_revision = {down!r}\n")


def test_branches_and_merges(tmp_path):
    write(tmp_path, "a", None)
    write(tmp_path, "b", "a")
    write(tmp_path, "c", "a")
    with pytest.raises(schema_version.SchemaMismatch, match="one migration head"):
        schema_version.expected_head(tmp_path)
    write(tmp_path, "d", ("b", "c"))
    assert schema_version.compare("b", tmp_path) == ("behind", ["c", "d"])


@pytest.mark.parametrize(
    "current, says",
    [(None, "no migration"), ("99999999_later", "newer than the code")],
)
def test_the_refusal_says_what_to_do(monkeypatch, current, says):
    monkeypatch.setattr(schema_version, "database_head", lambda engine: current)
    with pytest.raises(schema_version.SchemaMismatch, match=says):
        schema_version.require_current(object())
