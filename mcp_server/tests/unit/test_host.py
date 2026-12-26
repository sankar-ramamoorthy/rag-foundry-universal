"""The platform module (spec 031 FR-010, FR-013, FR-016, FR-082).

Runs on Linux and Windows in CI.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from foundry_mcp import host

pytestmark = pytest.mark.unit

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")


# --- where the store is --------------------------------------------------------


def test_default_path_is_under_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.setattr(host, "WINDOWS", False)
    path = host.default_store_path({"XDG_CONFIG_HOME": str(tmp_path)})
    assert path == tmp_path / "foundry-mcp" / "approvals.json"


def test_default_path_without_xdg_config_home_is_under_dot_config(monkeypatch):
    monkeypatch.setattr(host, "WINDOWS", False)
    path = host.default_store_path({})
    assert path == Path.home() / ".config" / "foundry-mcp" / "approvals.json"


def test_default_path_on_windows_is_under_localappdata(monkeypatch, tmp_path):
    monkeypatch.setattr(host, "WINDOWS", True)
    path = host.default_store_path({"LOCALAPPDATA": str(tmp_path)})
    assert path == tmp_path / "foundry-mcp" / "approvals.json"


def test_explicit_path_wins(tmp_path):
    assert host.store_path(str(tmp_path / "mine.json")) == tmp_path / "mine.json"
    assert host.store_path(None) == host.default_store_path()


# --- locking -------------------------------------------------------------------

_HOLD = """
import sys, time
from pathlib import Path
from foundry_mcp import host

with host.lock(Path(sys.argv[1]), timeout=5):
    print("locked", flush=True)
    time.sleep(60)
"""


def test_a_lock_held_by_another_process_times_out(tmp_path):
    store = tmp_path / "approvals.json"
    other = subprocess.Popen(
        [sys.executable, "-c", _HOLD, str(store)], stdout=subprocess.PIPE, text=True
    )
    try:
        assert other.stdout is not None
        assert other.stdout.readline().strip() == "locked"
        with pytest.raises(host.LockTimeout):
            with host.lock(store, timeout=0.3):
                pass
    finally:
        other.kill()
        other.wait(timeout=30)
    with host.lock(store, timeout=5):  # released when its holder dies
        pass


def test_the_lock_is_released_after_an_error(tmp_path):
    store = tmp_path / "approvals.json"
    with pytest.raises(RuntimeError):
        with host.lock(store, timeout=1):
            raise RuntimeError("inside")
    with host.lock(store, timeout=1):
        pass


# --- atomic replace ------------------------------------------------------------


def test_a_concurrent_reader_never_sees_partial_content(tmp_path):
    store = tmp_path / "approvals.json"
    versions = (b"a" * 300_000, b"b" * 200_000)
    host.atomic_write(store, versions[0])
    stop = threading.Event()
    seen: set[bytes] = set()
    bad: list[int] = []

    def read():
        while not stop.is_set():
            try:
                content = host.read_private(store)
            except OSError:  # Windows: the file is being replaced
                continue
            if content in versions:
                seen.add(content)
            else:
                bad.append(len(content))

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for i in range(200):
            host.atomic_write(store, versions[i % 2])
    finally:
        stop.set()
        reader.join(timeout=30)
    assert not bad and seen


def test_a_failed_write_leaves_the_old_file_and_nothing_else(tmp_path, monkeypatch):
    store = tmp_path / "approvals.json"
    host.atomic_write(store, b"old")

    def refuse(*_args):
        raise OSError("no")

    monkeypatch.setattr(host.os, "replace", refuse)
    with pytest.raises(OSError):
        host.atomic_write(store, b"new")
    assert host.read_private(store) == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["approvals.json"]


def test_a_replace_refused_while_a_reader_holds_the_file_is_retried(
    tmp_path, monkeypatch
):
    store = tmp_path / "approvals.json"
    real, calls = os.replace, []

    def busy_once(src, dst):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("in use")
        real(src, dst)

    monkeypatch.setattr(host.os, "replace", busy_once)
    host.atomic_write(store, b"new")
    assert host.read_private(store) == b"new" and len(calls) == 2


def test_writing_creates_the_directory(tmp_path):
    store = tmp_path / "new" / "approvals.json"
    host.atomic_write(store, b"x")
    assert host.read_private(store) == b"x"


# --- who may write the store ---------------------------------------------------


def test_a_missing_file_is_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        host.read_private(tmp_path / "none.json")


def test_a_directory_is_not_a_store(tmp_path):
    with pytest.raises((OSError, host.UnsafeStore)):
        host.read_private(tmp_path)


@posix_only
def test_a_new_store_is_readable_and_writable_by_its_owner_only(tmp_path):
    store = tmp_path / "d" / "approvals.json"
    host.atomic_write(store, b"x")
    assert store.stat().st_mode & 0o777 == 0o600
    assert store.parent.stat().st_mode & 0o777 == 0o700


@posix_only
@pytest.mark.parametrize("mode", [0o620, 0o602, 0o666])
def test_a_store_others_can_write_is_unsafe(tmp_path, mode):
    store = tmp_path / "approvals.json"
    host.atomic_write(store, b"x")
    store.chmod(mode)
    with pytest.raises(host.UnsafeStore):
        host.read_private(store)


@posix_only
def test_a_store_owned_by_another_user_is_unsafe(tmp_path, monkeypatch):
    store = tmp_path / "approvals.json"
    host.atomic_write(store, b"x")
    monkeypatch.setattr(host.os, "getuid", lambda: store.stat().st_uid + 1)
    with pytest.raises(host.UnsafeStore):
        host.read_private(store)


@posix_only
def test_a_fifo_is_refused_without_blocking(tmp_path):
    pipe = tmp_path / "approvals.json"
    os.mkfifo(pipe, 0o600)
    with pytest.raises(host.UnsafeStore):
        host.read_private(pipe)
