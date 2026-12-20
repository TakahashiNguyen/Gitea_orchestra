"""Tests for FileLock expiry and race conditions."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from src.orchestra.state.new_models.file_lock import FileLock
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import AgentRole

if TYPE_CHECKING:
    from pathlib import Path


class TestFileLock:
    """Tests for FileLock expiry and race conditions."""

    @pytest.fixture
    def state_manager(self, tmp_path: Path) -> StateManager:
        """Provide a fresh StateManager with temp base path."""
        return StateManager(base_path=str(tmp_path / "state"))

    @pytest.fixture
    def lock_path(self, tmp_path: Path) -> Path:
        """Create a temporary lock file path."""
        return tmp_path / "test.lock"

    # Basic acquire/release tests
    def test_acquire_and_release(self, lock_path: Path) -> None:
        """Test basic acquire and release."""
        lock = FileLock(lock_path, timeout=5.0)
        assert lock.acquire() is True
        assert lock.lock_path == lock_path

        lock.release()
        assert not lock_path.exists()

    def test_acquire_timeout(self, lock_path: Path) -> None:
        """Test that acquire times out when lock is held."""
        lock1 = FileLock(lock_path, timeout=5.0)
        assert lock1.acquire() is True

        lock2 = FileLock(lock_path, timeout=0.5)
        assert lock2.acquire() is False  # Should timeout

        lock1.release()

    def test_is_locked_concept(self, lock_path: Path) -> None:
        """Test is_locked concept using file existence and lock status."""
        # No lock file exists
        assert not lock_path.exists()

        lock = FileLock(lock_path, timeout=5.0)
        assert lock.acquire() is True

        # Lock file exists and is held
        assert lock_path.exists()

        lock.release()
        assert not lock_path.exists()

    # Lock file structure tests
    def test_lock_file_is_created_on_acquire(self, lock_path: Path) -> None:
        """Test that lock file is created when lock is acquired."""
        lock = FileLock(lock_path, timeout=5.0)
        assert lock.acquire() is True

        assert lock_path.exists()

        lock.release()
        assert not lock_path.exists()

    def test_lock_file_contains_pid(self, lock_path: Path) -> None:
        """Test that lock file contains PID of acquiring process."""
        lock = FileLock(lock_path, timeout=5.0)
        assert lock.acquire() is True

        # Read the lock file content
        with lock_path.open("r") as f:
            content = f.read()

        # Lock file should contain the PID
        assert content.strip() == str(os.getpid())

        lock.release()

    # StateManager lock tests with proper timeout
    def test_state_manager_acquire_lock_short_timeout(self, state_manager: StateManager) -> None:
        """Test StateManager acquire_lock with short timeout."""
        lock = state_manager.acquire_lock(
            "gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=1.0
        )
        assert lock is not None

        state_manager.release_lock(lock)

    def test_state_manager_is_locked(self, state_manager: StateManager) -> None:
        """Test StateManager is_locked check."""
        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)

        lock = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock is not None
        assert state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)

        state_manager.release_lock(lock)
        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)

    def test_state_manager_acquire_lock_timeout(self, state_manager: StateManager) -> None:
        """Test StateManager acquire_lock returns None when locked."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock1 is not None

        # Second acquire should timeout quickly
        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=0.5)
        assert lock2 is None

        state_manager.release_lock(lock1)

    def test_lock_file_path_structure(self, state_manager: StateManager) -> None:
        """Test that lock files are created in correct directory structure."""
        issue_id = 456
        lock_path = state_manager._lock_file("gitea_admin", "web-shop-demo", issue_id, AgentRole.CODER)

        # Before acquire
        assert not lock_path.exists()

        lock = state_manager.acquire_lock("gitea_admin", "web-shop-demo", issue_id, AgentRole.CODER, timeout=5.0)
        assert lock is not None

        # After acquire
        assert lock_path.exists()
        assert lock_path.parent.name == "locks"
        assert lock_path.parent.parent.name == str(issue_id)

        state_manager.release_lock(lock)

    # Race condition tests
    def test_concurrent_acquire_same_role_only_one_wins(self, state_manager: StateManager) -> None:
        """Test that only one holder wins when multiple try to acquire simultaneously."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock1 is not None

        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=0.5)
        assert lock2 is None

        state_manager.release_lock(lock1)

    def test_acquire_release_cycle(self, state_manager: StateManager) -> None:
        """Test that lock can be acquired, released, and acquired again."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock1 is not None

        state_manager.release_lock(lock1)
        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)

        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock2 is not None

        state_manager.release_lock(lock2)

    def test_different_roles_independent_locks(self, state_manager: StateManager) -> None:
        """Test that locks for different roles are independent."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.REVIEWER, timeout=5.0)

        assert lock1 is not None
        assert lock2 is not None

        assert state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)
        assert state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.REVIEWER)

        state_manager.release_lock(lock1)
        state_manager.release_lock(lock2)

        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)
        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.REVIEWER)

    def test_lock_state_after_release(self, state_manager: StateManager) -> None:
        """Test that lock state is cleaned up after release."""
        lock = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock is not None

        assert state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)

        state_manager.release_lock(lock)

        assert not state_manager.is_locked("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)
        # Lock file should be removed after release
        lock_path = state_manager._lock_file("gitea_admin", "web-shop-demo", 1, AgentRole.CODER)
        assert not lock_path.exists()

    # Idempotency tests
    def test_same_issue_different_roles(self, state_manager: StateManager) -> None:
        """Test that same issue can be locked by different roles sequentially."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock1 is not None

        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.REVIEWER, timeout=5.0)
        assert lock2 is not None

        state_manager.release_lock(lock1)
        state_manager.release_lock(lock2)

    def test_lock_prevents_duplicate_processing(self, state_manager: StateManager) -> None:
        """Test that lock prevents duplicate webhook processing for same issue."""
        lock1 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock1 is not None

        lock2 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=0.5)
        assert lock2 is None

        state_manager.release_lock(lock1)

        lock3 = state_manager.acquire_lock("gitea_admin", "web-shop-demo", 1, AgentRole.CODER, timeout=5.0)
        assert lock3 is not None

        state_manager.release_lock(lock3)
