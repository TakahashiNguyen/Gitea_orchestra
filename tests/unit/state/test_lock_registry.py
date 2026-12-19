"""Tests for LockRegistry deduplication lock.

Module under test: src/orchestra/locks.py (LockRegistry class)
Behavior: In-process asyncio.Lock registry keyed by (owner, repo, issue_number)
Existing test files: None - this is a new module
User instruction: "thêm cơ chế ngăn chặn 2 orchestra chạy trên cùng 1 issue/pr cho tôi"
"""

from __future__ import annotations

import asyncio

import pytest

from src.orchestra.locks import LockRegistry, lock_registry


class TestLockRegistry:
    """Test LockRegistry behavior."""

    @pytest.fixture
    def registry(self) -> LockRegistry:
        """Fresh registry for each test."""
        return LockRegistry()

    @pytest.mark.asyncio
    async def test_acquire_returns_lock(self, registry: LockRegistry) -> None:
        """First acquire returns a lock."""
        lock = await registry.acquire("owner", "repo", 1)
        assert lock is not None
        assert isinstance(lock, asyncio.Lock)
        assert lock.locked()

    @pytest.mark.asyncio
    async def test_second_acquire_times_out(self, registry: LockRegistry) -> None:
        """Second concurrent acquire returns None (timeout)."""
        lock1 = await registry.acquire("owner", "repo", 1)
        assert lock1 is not None

        # Second acquire should timeout
        lock2 = await registry.acquire("owner", "repo", 1)
        assert lock2 is None

        # Release first lock
        registry.release("owner", "repo", 1)

    @pytest.mark.asyncio
    async def test_release_allows_new_acquire(self, registry: LockRegistry) -> None:
        """After release, new acquire succeeds."""
        lock1 = await registry.acquire("owner", "repo", 1)
        assert lock1 is not None

        registry.release("owner", "repo", 1)

        lock2 = await registry.acquire("owner", "repo", 1)
        assert lock2 is not None
        assert lock2.locked()

    @pytest.mark.asyncio
    async def test_different_keys_independent(self, registry: LockRegistry) -> None:
        """Different (owner, repo, issue) keys are independent."""
        lock1 = await registry.acquire("owner", "repo", 1)
        assert lock1 is not None

        lock2 = await registry.acquire("owner", "repo", 2)
        assert lock2 is not None

        lock3 = await registry.acquire("other", "repo", 1)
        assert lock3 is not None

    @pytest.mark.asyncio
    async def test_release_cleans_up_empty_lock(self, registry: LockRegistry) -> None:
        """Release cleans up lock when no waiters."""
        lock = await registry.acquire("owner", "repo", 1)
        assert lock is not None

        registry.release("owner", "repo", 1)

        # Lock should be removed from registry
        key = ("owner", "repo", 1)
        assert key not in registry._locks

    @pytest.mark.asyncio
    async def test_case_insensitive_keys(self, registry: LockRegistry) -> None:
        """Keys are normalized to lowercase."""
        lock1 = await registry.acquire("OWNER", "REPO", 1)
        assert lock1 is not None

        # Same key in different case should conflict
        lock2 = await registry.acquire("owner", "repo", 1)
        assert lock2 is None

    @pytest.mark.asyncio
    async def test_singleton_registry(self) -> None:
        """Module-level singleton works."""
        lock = await lock_registry.acquire("test", "test", 1)
        assert lock is not None
        lock_registry.release("test", "test", 1)


class TestLockRegistryIntegration:
    """Integration-style tests simulating webhook flow."""

    @pytest.mark.asyncio
    async def test_lock_prevents_duplicate_processing(self) -> None:
        """Simulate two rapid webhooks for same issue - second rejected."""
        # Acquire lock (first webhook)
        lock = await lock_registry.acquire("owner", "repo", 42)
        assert lock is not None

        # Second webhook tries to acquire - should fail
        lock2 = await lock_registry.acquire("owner", "repo", 42)
        assert lock2 is None

        # Release first
        lock_registry.release("owner", "repo", 42)

        # Third should succeed
        lock3 = await lock_registry.acquire("owner", "repo", 42)
        assert lock3 is not None
        lock_registry.release("owner", "repo", 42)
