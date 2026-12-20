"""File-based lock for inter-process synchronization."""

from __future__ import annotations

import fcntl
import os
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Generator


class FileLock:
    """File-based lock for inter-process synchronization."""

    def __init__(
        self,
        lock_path: Path,
        timeout: float = 30.0,
        poll_interval: float = 0.1,
    ) -> None:
        self.lock_path = lock_path
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._lock_file: Any = None

    def acquire(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        start_time = time.time()
        while time.time() - start_time < self.timeout:
            try:
                self._lock_file = self.lock_path.open("w")
                fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._lock_file.write(str(os.getpid()))
                self._lock_file.flush()
            except OSError:
                if self._lock_file:
                    self._lock_file.close()
                    self._lock_file = None
                time.sleep(self.poll_interval)
            else:
                return True
        return False

    def release(self) -> None:
        if self._lock_file:
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()
            self._lock_file = None
        with suppress(OSError):
            self.lock_path.unlink(missing_ok=True)

    def __enter__(self) -> "FileLock":
        if not self.acquire():
            msg = f"Could not acquire lock {self.lock_path} within {self.timeout}s"
            raise TimeoutError(msg)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()


@contextmanager
def file_lock(lock_path: Path, timeout: float = 30.0) -> Generator[FileLock, None, None]:
    lock = FileLock(lock_path, timeout)
    try:
        lock.acquire()
        yield lock
    finally:
        lock.release()
