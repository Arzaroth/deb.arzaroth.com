"""File-lock helper."""

from __future__ import annotations

import fcntl
import sys
from contextlib import suppress
from pathlib import Path
from types import TracebackType
from typing import TextIO


class LockHandle:
    """Context manager for file-based locking with cleanup."""

    def __init__(self, lock_path: Path, file_handle: TextIO) -> None:
        self.lock_path = lock_path
        self.file_handle = file_handle

    def close(self) -> None:
        """Release lock and clean up lock file."""
        with suppress(Exception):
            fcntl.flock(self.file_handle, fcntl.LOCK_UN)
        with suppress(Exception):
            self.file_handle.close()
        with suppress(OSError):
            if self.lock_path.exists():
                self.lock_path.unlink()

    def __enter__(self) -> "LockHandle":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()


def acquire_lock(lock_path: Path) -> LockHandle:
    """Acquire exclusive lock on lock_path, returning a handle that cleans up on close."""
    lock_fh = open(lock_path, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(
            f"Another instance appears to be running (lock: {lock_path}).",
            file=sys.stderr,
        )
        sys.exit(1)
    return LockHandle(lock_path, lock_fh)


__all__ = ["acquire_lock", "LockHandle"]
