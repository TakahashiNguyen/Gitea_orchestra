"""In-process deduplication lock registry for per-issue orchestra runs.

Single-process async lock keyed by (owner, repo, issue_number).
No external dependencies — uses asyncio.Lock.

Note: Locks are tied to the event loop they were created on. This module
provides a function to reset the registry for testing purposes.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any


class LockRegistry:
    """Registry of asyncio locks for deduplicating concurrent webhook processing.

    Locks are scoped to (owner, repo, issue_number) so different issues/PRs
    can be processed concurrently while preventing duplicate processing of
    the same issue/PR.

    Attributes:
        _locks: Internal mapping from key to asyncio.Lock.
        _acquire_timeout: Maximum seconds to wait for lock acquisition.
        _lock_owners: Mapping from key to task that currently holds the lock.
    """

    # Timeout for lock acquisition - configurable via environment in production
    # Default 5 seconds to allow for GC pauses and contention
    _acquire_timeout: float = 5.0

    def __init__(self) -> None:
        """Initialize the lock registry."""
        self._locks: dict[tuple[str, str, int], asyncio.Lock] = {}
        self._lock_owners: dict[tuple[str, str, int], asyncio.Task[Any]] = {}

    def _make_key(self, owner: str, repo: str, issue_number: int) -> tuple[str, str, int]:
        """Create a normalized lock key."""
        return (owner.lower(), repo.lower(), issue_number)

    def _get_or_create_lock(self, key: tuple[str, str, int]) -> asyncio.Lock:
        """Get or create a lock for the given key in the current event loop.

        Locks are reused within a registry instance. The conftest autouse
        fixture calls reset() before each test so locks are created fresh in
        each test's event loop, avoiding "bound to a different event loop"
        errors across pytest-asyncio tests while preserving dedup semantics
        within a test.
        """
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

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
        lock = self._get_or_create_lock(key)

        try:
            await asyncio.wait_for(lock.acquire(), timeout=self._acquire_timeout)
        except TimeoutError:
            return None
        else:
            # Track ownership by current task
            current_task = asyncio.current_task()
            if current_task is not None:
                self._lock_owners[key] = current_task
            return lock

    def release(self, owner: str, repo: str, issue_number: int) -> None:
        """Release the lock for the given issue/PR.

        Verifies the caller owns the lock before releasing.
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

        # Verify ownership: only the task that acquired the lock can release it
        current_task = asyncio.current_task()
        lock_owner = self._lock_owners.get(key)
        if lock_owner is not current_task:
            # Not the owner - don't release someone else's lock
            return

        # Release the lock (we own it)
        if lock.locked():
            with contextlib.suppress(RuntimeError):
                lock.release()

        # Clean up ownership tracking
        self._lock_owners.pop(key, None)

        # Clean up if the lock is now unlocked and has no waiters.
        # Note: asyncio.Lock.locked() returns True if held OR if there are waiters.
        # We can only safely pop when the lock is fully unlocked (not held, no waiters).
        # Since we just released and were the owner, if locked() is False now,
        # there are no waiters.
        if not lock.locked():
            self._locks.pop(key, None)

    def reset(self) -> None:
        """Clear all locks. Useful for testing to avoid event loop conflicts."""
        self._locks.clear()
        self._lock_owners.clear()


# Module-level singleton
lock_registry = LockRegistry()
