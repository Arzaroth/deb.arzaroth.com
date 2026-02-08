import os
import sys
from pathlib import Path

import pytest


ROOT = os.getcwd()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import apt_mirror.locking as locking  # noqa: E402


def test_acquire_lock_and_close_removes_file(tmp_path: Path):
    lock_path = tmp_path / ".lock"

    handle = locking.acquire_lock(lock_path)
    assert lock_path.exists()
    handle.close()
    assert not lock_path.exists()


def test_lock_handle_context_manager(tmp_path: Path):
    lock_path = tmp_path / ".lock"
    with locking.acquire_lock(lock_path) as handle:
        assert handle.lock_path == lock_path
        assert lock_path.exists()
    assert not lock_path.exists()


def test_acquire_lock_blocking_exits(monkeypatch, tmp_path: Path):
    lock_path = tmp_path / ".lock"

    def fake_flock(*args, **kwargs):
        raise BlockingIOError

    monkeypatch.setattr(locking.fcntl, "flock", fake_flock)

    with pytest.raises(SystemExit) as exc:
        locking.acquire_lock(lock_path)
    assert exc.value.code == 1
