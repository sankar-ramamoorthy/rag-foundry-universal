"""The acceptance driver: schedule, edits and the plan-only default (#471)."""

import importlib.util
from pathlib import Path
import sys

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "run_occurrence_acceptance.py"
)
spec = importlib.util.spec_from_file_location("run_occurrence_acceptance", SCRIPT)
driver = importlib.util.module_from_spec(spec)
sys.modules["run_occurrence_acceptance"] = driver
spec.loader.exec_module(driver)


def test_trials_alternate_which_arm_runs_first():
    assert driver.trial_order(1) == ("baseline", "candidate")
    assert driver.trial_order(2) == ("candidate", "baseline")
    assert driver.trial_order(3) == ("baseline", "candidate")


@pytest.mark.parametrize(
    "name,expected",
    [("a.py", ".py"), ("b.ts", ".ts"), ("C.java", ".java"), ("d.rs", ".rs")],
)
def test_edit_adds_one_declaration_and_even_edits_restore(tmp_path, name, expected):
    original = b"// original\n"
    added = driver.edited_bytes(original, expected, 1)
    assert added.startswith(original) and b"cceptance" in added
    assert driver.edited_bytes(original, expected, 2) == original
    assert driver.edited_bytes(original, expected, 3) != added  # distinct names


def test_edit_target_is_the_first_sorted_eligible_source_file(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "readme.md").write_text("x")
    (tmp_path / "types.d.ts").write_text("x")
    (tmp_path / "z.py").write_text("x")
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "a.ts").write_text("x")
    assert driver.edit_target(tmp_path) == Path("m/a.ts")


def test_edit_target_fails_clearly_without_source(tmp_path):
    (tmp_path / "notes.md").write_text("x")
    with pytest.raises(SystemExit):
        driver.edit_target(tmp_path)


def _args(tmp_path, *extra):
    corpus = tmp_path / "c"
    corpus.mkdir()
    (corpus / "k.py").write_text("def k(): pass\n")
    return [
        "--baseline", str(tmp_path / "b"), "--candidate", str(tmp_path / "n"),
        "--corpus", f"foundry={corpus}",
        "--admin-url", "postgresql://u:p@127.0.0.1:5432/postgres",
        "--results", str(tmp_path / "out"), *extra,
    ]  # fmt: skip


def test_default_is_a_plan_that_touches_nothing(tmp_path, capsys):
    assert driver.main(_args(tmp_path, "--trials", "2", "--churn-edits", "4")) == 0
    out = capsys.readouterr().out
    assert not (tmp_path / "out").exists()
    assert out.count("[plan] ") == len(out.strip().splitlines())
    assert out.count("CREATE DATABASE") == 2 * 2 + 1  # trials x arms + churn
    assert out.count("measure_occurrence_reads.py") == 1
    assert out.count("--vacuum") == 1
    assert out.count("churn edit") == 4
    first = out.index("start vector service (baseline)")
    assert first < out.index("start vector service (candidate)")  # trial 1 order


def test_executing_off_linux_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(driver.sys, "platform", "win32")
    with pytest.raises(SystemExit):
        driver.main(_args(tmp_path, "--execute"))


def test_a_remote_database_is_refused(tmp_path):
    args = _args(tmp_path)
    args[args.index("--admin-url") + 1] = "postgresql://u:p@db.example.com/postgres"
    with pytest.raises(SystemExit):
        driver.main(args)


def test_plan_never_prints_the_database_password(tmp_path, capsys):
    driver.main(_args(tmp_path, "--trials", "1", "--churn-edits", "2"))
    out = capsys.readouterr().out
    assert "u:p@" not in out and "u:***@" in out


def test_corpus_names_are_restricted_to_safe_identifiers(tmp_path):
    args = _args(tmp_path)
    args[args.index("--corpus") + 1] = f'bad"name={tmp_path / "c"}'
    with pytest.raises(SystemExit):
        driver.main(args)


def test_every_planned_database_name_passes_the_runner_guard(tmp_path, capsys):
    import re

    from scripts import occurrence_cost_lib as lib

    driver.main(_args(tmp_path, "--trials", "2", "--churn-edits", "2"))
    names = re.findall(r'CREATE DATABASE "([^"]+)"', capsys.readouterr().out)
    assert len(names) == 5 and len(set(names)) == 5
    assert all(len(n) <= 63 and lib.is_benchmark_database(n) for n in names)


def test_repeating_trials_continues_numbering_and_skips_reads_and_churn(
    tmp_path, capsys
):
    driver.main(_args(tmp_path, "--first-trial", "6", "--trials", "5"))
    out = capsys.readouterr().out
    assert "trial6-full.json" in out and "trial10-edited.json" in out
    assert "trial5-" not in out and "trial11" not in out
    assert "measure_occurrence_reads.py" not in out and "churn edit" not in out
    assert out.count("CREATE DATABASE") == 10


def test_trials_beyond_the_bounded_maximum_are_refused(tmp_path):
    with pytest.raises(SystemExit):
        driver.main(_args(tmp_path, "--first-trial", "6", "--trials", "6"))


def test_the_fresh_churn_load_is_saved_for_the_comparison(tmp_path, capsys):
    driver.main(_args(tmp_path, "--trials", "1", "--churn-edits", "2"))
    assert "churn-00-full.json" in capsys.readouterr().out


def test_driver_and_comparison_agree_on_the_trial_maximum():
    from scripts import occurrence_cost_lib as lib

    assert driver.MAX_TRIALS == lib.MAX_TRIALS


def test_stage_pins_the_vector_setting_to_the_arms_own_service(tmp_path):
    """The stale-vector cleanup reads the setting, not --vector-url (#471)."""
    import argparse

    seen = []
    args = argparse.Namespace(
        execute=False, python="python", results=tmp_path,
        checkouts={"baseline": tmp_path / "b", "candidate": tmp_path / "n"},
    )  # fmt: skip
    ex = driver.Executor(args)
    ex.run = lambda argv, env=None, **kw: seen.append((argv, env)) or ""
    for role, port in (("baseline", "8121"), ("candidate", "8122")):
        ex.stage(role, "postgresql://u:p@127.0.0.1/d_test", port, tmp_path, "full", "s")
    assert [e["VECTOR_STORE_SERVICE_URL"] for _, e in seen] == [
        "http://127.0.0.1:8121",
        "http://127.0.0.1:8122",
    ]
    for argv, env in seen:
        flag = argv[argv.index("--vector-url") + 1]
        assert flag == env["VECTOR_STORE_SERVICE_URL"]
