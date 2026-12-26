"""#548 (spec 026 FR-017, FR-018; SC-009): where unscreened content may sit."""

import os
import stat
import subprocess
import sys
import tempfile
from uuid import uuid4

import pytest

from src.core import workspace

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    path = tmp_path / "ws"
    monkeypatch.setenv("INGESTION_WORKSPACE_ROOT", str(path))
    # activate() redirects the process's temporary directory; restore it.
    monkeypatch.setattr(tempfile, "tempdir", tempfile.tempdir)
    monkeypatch.setenv("TMPDIR", os.environ.get("TMPDIR", "/tmp"))
    return path


def _mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_workspaces_are_private(root):
    with workspace.run_workspace(uuid4()) as run:
        assert _mode(root) == 0o700
        assert _mode(run) == 0o700


@pytest.mark.parametrize("error", [None, ValueError, KeyboardInterrupt])
def test_removed_on_success_failure_and_cancellation(error):
    seen = []
    try:
        with workspace.run_workspace(uuid4()) as run:
            seen.append(run)
            (run / "clone").mkdir()
            (run / "clone" / "a.py").write_text("x")
            if error:
                raise error()
    except BaseException as exc:
        assert error and isinstance(exc, error)
    assert not seen[0].exists()


def test_read_only_files_are_removed():
    with workspace.run_workspace(uuid4()) as run:
        locked = run / "pack"
        locked.mkdir()
        (locked / "a").write_text("x")
        (locked / "a").chmod(0o400)
        locked.chmod(0o500)
    assert not run.exists()


def test_temporary_files_land_under_the_root(root):
    workspace.activate(is_live=lambda run_id: False)
    with tempfile.NamedTemporaryFile() as handle:
        assert handle.name.startswith(str(root))
    spooled = tempfile.SpooledTemporaryFile(max_size=1)
    spooled.write(b"unscreened")  # rolls over to disk
    assert os.environ["TMPDIR"].startswith(str(root))
    spooled.close()


def test_startup_removes_leftovers_but_not_a_live_run(root):
    dead, live = str(uuid4()), str(uuid4())
    for run_id in (dead, live):
        (root / "runs" / run_id).mkdir(parents=True)
    finished = subprocess.Popen([sys.executable, "-c", ""])
    finished.wait()
    stale_spool = root / "spool" / f"p{finished.pid}"
    stale_spool.mkdir(parents=True)
    (stale_spool / "upload").write_text("unscreened")

    workspace.activate(is_live=lambda run_id: run_id == live)

    assert not (root / "runs" / dead).exists()
    assert (root / "runs" / live).exists()
    assert not stale_spool.exists()


def test_a_sweep_keeps_this_process_spool_and_other_live_processes(root):
    workspace.activate(is_live=lambda run_id: False)
    mine = root / "spool" / f"p{os.getpid()}" / "upload"
    mine.write_text("in use")
    other = root / "spool" / f"p{os.getppid()}"
    other.mkdir()
    workspace.sweep(is_live=lambda run_id: False)
    assert mine.exists() and other.exists()


def test_when_ownership_cannot_be_checked_nothing_is_removed(root):
    run = root / "runs" / str(uuid4())
    run.mkdir(parents=True)

    def broken(run_id):
        raise RuntimeError("database away")

    workspace.sweep(is_live=broken)
    assert run.exists()


def test_a_failed_removal_is_recorded_without_content_and_retried(
    monkeypatch, caplog
):
    real = workspace.shutil.rmtree

    def refuse(*args, **kwargs):
        raise OSError("secret-file-name.py")

    run_id = uuid4()
    monkeypatch.setattr(workspace.shutil, "rmtree", refuse)
    with workspace.run_workspace(run_id) as run:
        (run / "secret-file-name.py").write_text("x")
    assert run.exists()
    assert "workspace_removal_failed" in caplog.text and str(run_id) in caplog.text
    assert "secret-file-name" not in caplog.text

    monkeypatch.setattr(workspace.shutil, "rmtree", real)
    workspace.sweep(is_live=lambda run_id: False)
    assert not run.exists()


def test_a_root_that_is_a_link_is_refused(root, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    root.symlink_to(elsewhere)
    with pytest.raises(RuntimeError):
        workspace.activate(is_live=lambda run_id: False)


def test_a_repository_is_cloned_into_the_run_workspace_and_removed(
    root, monkeypatch
):
    from src.api.v1 import codebase_ingest

    targets = []

    def clone(url, target):
        targets.append(target)
        os.makedirs(target, exist_ok=True)
        raise RuntimeError("stop after the clone")

    class Status:
        def __init__(self, session):
            pass

        def mark_running(self, ingestion_id):
            pass

        def mark_failed(self, ingestion_id, error):
            pass

    class Session:
        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(codebase_ingest, "StatusManager", Status)
    monkeypatch.setattr(codebase_ingest, "SessionLocal", Session)
    monkeypatch.setattr(codebase_ingest, "_clone_repository", clone)
    monkeypatch.setattr(
        codebase_ingest,
        "_resolve_reuse_eligibility",
        lambda *args: (None, False, {}, False),
    )
    ingestion_id = uuid4()
    codebase_ingest._background_ingest_repo(
        ingestion_id, "https://h.example/r.git", None, None
    )
    assert targets[0].startswith(str(root / "runs" / str(ingestion_id)))
    assert not (root / "runs" / str(ingestion_id)).exists()
