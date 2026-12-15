"""In-process deduplication lock registry for per-issue orchestra runs.

Single-process async lock keyed by (owner, repo, issue_number).
No external dependencies — uses asyncio.Lock.
"""

from __future__ import annotations

import asyncio
import contextlib


class LockRegistry:
    """Registry of asyncio locks for deduplicating concurrent webhook processing.

    Locks are scoped to (owner, repo, issue_number) so different issues/PRs
    can be processed concurrently while preventing duplicate processing of
    the same issue/PR.

    Attributes:
        _locks: Internal mapping from key to asyncio.Lock.
        _acquire_timeout: Maximum seconds to wait for lock acquisition.
    """

    _acquire_timeout: float = 0.1

    def __init__(self) -> None:
        """Initialize the lock registry."""
        self._locks: dict[tuple[str, str, int], asyncio.Lock] = {}

    def _make_key(self, owner: str, repo: str, issue_number: int) -> tuple[str, str, int]:
        """Create a normalized lock key."""
        return (owner.lower(), repo.lower(), issue_number)

    async def acquire(self, owner: str, repo: str, issue_number: int) -> asyncio.Lock | None:
        """Try to acquire the lock for the given issue/PR.

        Args:
            owner: Repository owner (username or org).
            repo: Repository name.
            issue_number: Issue or PR number.

        Returns:
            The acquired asyncio.Lock if successful, None if timeout.
        """
        key = self._make_key(owner, repo, issue_number)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock

        try:
            await asyncio.wait_for(lock.acquire(), timeout=self._acquire_timeout)
        except TimeoutError:
            return None
        else:
            return lock

    def release(self, owner: str, repo: str, issue_number: int) -> None:
        """Release the lock for the given issue/PR.

        Cleans up the lock from registry if no waiters remain.

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue or PR number.
        """
        key = self._make_key(owner, repo, issue_number)
        lock = self._locks.get(key)
        if lock is None:
            return

        # Only release if we hold it (locked and not by another task)
        if lock.locked():
            with contextlib.suppress(RuntimeError):
                lock.release()

        # Clean up if no waiters
        waiters = getattr(lock, "_waiters", None)
        if not lock.locked() and (waiters is None or len(waiters) == 0):
            self._locks.pop(key, None)


# Module-level singleton
lock_registry = LockRegistry()
