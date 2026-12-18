"""File-based State Manager for Orchestra.

Manages persistence of workflow state to .agent-workflow/<issue_id>/
using JSON files for state and proposals, Markdown for context.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import time
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.state.new_models.workflow_state import (
    AgentRole,
    HistoryEvent,
    ProposalType,
    WorkflowConfig,
    WorkflowState,
    WorkflowStatus,
)

if TYPE_CHECKING:
    from collections.abc import Generator

logger = LoggingConfig.get_logger(__name__)


class FileLock:
    """File-based lock for inter-process synchronization."""

    def __init__(self, lock_path: Path, timeout: float = 30.0, poll_interval: float = 0.1) -> None:
        """Initialize the file lock.

        Args:
            lock_path: Path to the lock file.
            timeout: Maximum time to wait for lock acquisition.
            poll_interval: Interval between lock acquisition attempts.
        """
        self.lock_path = lock_path
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._lock_file: Any = None

    def acquire(self) -> bool:
        """Acquire the lock. Returns True if successful."""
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
        """Release the lock."""
        if self._lock_file:
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()
            self._lock_file = None
        with suppress(OSError):
            self.lock_path.unlink(missing_ok=True)

    def __enter__(self) -> FileLock:
        """Enter the lock context."""
        if not self.acquire():
            msg = f"Could not acquire lock {self.lock_path} within {self.timeout}s"
            raise TimeoutError(msg)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        """Exit the lock context."""
        self.release()


@contextmanager
def file_lock(lock_path: Path, timeout: float = 30.0) -> Generator[FileLock, None, None]:
    """Context manager for file locking."""
    lock = FileLock(lock_path, timeout)
    try:
        lock.acquire()
        yield lock
    finally:
        lock.release()


class StateManager:
    """Manages file-based workflow state persistence."""

    def __init__(self, base_path: str | None = None) -> None:
        """Initialize the state manager.

        Args:
            base_path: Base directory for state files. Defaults to ORCHESTRA_STATE_PATH.
        """
        self.base_path = Path(base_path or settings.ORCHESTRA_STATE_PATH)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _issue_dir(self, issue_id: int) -> Path:
        return self.base_path / str(issue_id)

    def _state_file(self, issue_id: int) -> Path:
        return self._issue_dir(issue_id) / "state.json"

    def _context_file(self, issue_id: int) -> Path:
        return self._issue_dir(issue_id) / "context.md"

    def _proposal_file(self, issue_id: int, role: AgentRole) -> Path:
        return self._issue_dir(issue_id) / "proposals" / f"{role.value}.json"

    def _lock_file(self, issue_id: int, role: AgentRole) -> Path:
        return self._issue_dir(issue_id) / "locks" / f"{role.value}.lock"

    def _history_file(self, issue_id: int) -> Path:
        return self._issue_dir(issue_id) / "history" / "events.jsonl"

    def _ensure_dirs(self, issue_id: int) -> None:
        """Create all necessary directories."""
        dirs = [
            self._issue_dir(issue_id),
            self._issue_dir(issue_id) / "proposals",
            self._issue_dir(issue_id) / "locks",
            self._issue_dir(issue_id) / "history",
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)

    def init_workflow(
        self,
        issue_id: int,
        idempotency_key: str,
        config: WorkflowConfig | None = None,
    ) -> WorkflowState:
        """Initialize a new workflow state."""
        self._ensure_dirs(issue_id)

        state = WorkflowState(
            issue_id=issue_id,
            idempotency_key=idempotency_key,
            config=config or WorkflowConfig(),
        )

        # Write state
        self._write_state(issue_id, state)

        # Initialize empty context
        self._write_context(issue_id, f"# Workflow Context for Issue #{issue_id}\n\n---\n\n")

        # Initialize empty history
        self._append_history(
            issue_id,
            HistoryEvent(
                event_type="workflow_init",
                role=None,
                message=f"Workflow initialized for issue #{issue_id}",
                metadata={"idempotency_key": idempotency_key},
            ),
        )

        return state

    def _write_state(self, issue_id: int, state: WorkflowState) -> None:
        """Write state.json atomically."""
        state_file = self._state_file(issue_id)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = state_file.with_suffix(".tmp")
        with temp_file.open("w") as f:
            json.dump(state.model_dump(mode="json"), f, indent=2, default=str)
        temp_file.replace(state_file)

    def _read_state(self, issue_id: int) -> WorkflowState | None:
        """Read state.json."""
        state_file = self._state_file(issue_id)
        if not state_file.exists():
            return None
        with state_file.open() as f:
            data = json.load(f)
        return WorkflowState.model_validate(data)

    def get_state(self, issue_id: int) -> WorkflowState | None:
        """Get current workflow state."""
        return self._read_state(issue_id)

    def update_state(self, issue_id: int, state: WorkflowState) -> None:
        """Update workflow state."""
        state.last_updated = datetime.now(UTC)
        self._write_state(issue_id, state)
        self._append_history(
            issue_id,
            HistoryEvent(
                event_type="state_update",
                role=state.current_role,
                message=f"State updated: {state.status.value}",
                metadata={"current_role": state.current_role.value if state.current_role else None},
            ),
        )

    def _write_context(self, issue_id: int, content: str) -> None:
        """Write context.md."""
        context_file = self._context_file(issue_id)
        context_file.parent.mkdir(parents=True, exist_ok=True)
        with context_file.open("w") as f:
            f.write(content)

    def read_context(self, issue_id: int) -> str:
        """Read context.md."""
        context_file = self._context_file(issue_id)
        if not context_file.exists():
            return ""
        with context_file.open() as f:
            return f.read()

    def append_context(self, issue_id: int, content: str) -> None:
        """Append to context.md."""
        current = self.read_context(issue_id)
        self._write_context(issue_id, current + "\n\n---\n\n" + content)

    def _write_proposal(self, issue_id: int, role: AgentRole, proposal: ProposalType) -> None:
        """Write proposal JSON."""
        proposal_file = self._proposal_file(issue_id, role)
        proposal_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = proposal_file.with_suffix(".tmp")
        with temp_file.open("w") as f:
            json.dump(proposal.model_dump(mode="json"), f, indent=2, default=str)
        temp_file.replace(proposal_file)

    def read_proposal(self, issue_id: int, role: AgentRole) -> ProposalType | None:
        """Read proposal JSON."""
        proposal_file = self._proposal_file(issue_id, role)
        if not proposal_file.exists():
            return None
        with proposal_file.open() as f:
            data = json.load(f)
        # Return raw dict - caller should validate with appropriate model
        return data  # type: ignore[no-any-return]

    def _append_history(self, issue_id: int, event: HistoryEvent) -> None:
        """Append to history/events.jsonl."""
        history_file = self._history_file(issue_id)
        history_file.parent.mkdir(parents=True, exist_ok=True)
        with history_file.open("a") as f:
            f.write(json.dumps(event.model_dump(mode="json"), default=str) + "\n")

    def read_history(self, issue_id: int) -> list[HistoryEvent]:
        """Read history/events.jsonl."""
        history_file = self._history_file(issue_id)
        if not history_file.exists():
            return []
        events = []
        with history_file.open() as f:
            for raw_line in f:
                line = raw_line.strip()
                if line:
                    data = json.loads(line)
                    events.append(HistoryEvent.model_validate(data))
        return events

    def acquire_lock(
        self, issue_id: int, role: AgentRole, timeout: float = 30.0
    ) -> FileLock | None:
        """Acquire role lock for issue."""
        lock_file = self._lock_file(issue_id, role)
        lock = FileLock(lock_file, timeout=timeout)
        if lock.acquire():
            return lock
        return None

    def release_lock(self, lock: FileLock) -> None:
        """Release role lock."""
        lock.release()

    def is_locked(self, issue_id: int, role: AgentRole) -> bool:
        """Check if role lock exists and is held."""
        lock_file = self._lock_file(issue_id, role)
        if not lock_file.exists():
            return False
        # Try to acquire with no wait - if fails, it's locked
        lock = FileLock(lock_file, timeout=0.1, poll_interval=0.05)
        acquired = lock.acquire()
        if acquired:
            lock.release()
            return False
        return True

    def check_idempotency(self, issue_id: int, idempotency_key: str) -> bool:
        """Check if workflow with this idempotency key already exists."""
        state = self._read_state(issue_id)
        if state is None:
            return False
        return state.idempotency_key == idempotency_key

    def cleanup_workflow(self, issue_id: int, archive: bool = True) -> None:
        """Clean up workflow files (archive or delete)."""
        issue_dir = self._issue_dir(issue_id)
        if not issue_dir.exists():
            return

        if archive:
            # Move to archive with timestamp
            archive_dir = self.base_path / "archive"
            archive_dir.mkdir(exist_ok=True)
            timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            archive_path = archive_dir / f"{issue_id}_{timestamp}"

            shutil.move(str(issue_dir), str(archive_path))
        else:
            shutil.rmtree(issue_dir)

    def list_active_workflows(self) -> list[int]:
        """List all active workflow issue IDs."""
        workflows = []
        for item in self.base_path.iterdir():
            if item.is_dir() and item.name.isdigit():
                state_file = item / "state.json"
                if state_file.exists():
                    try:
                        state = self._read_state(int(item.name))
                        if state and state.status not in (
                            WorkflowStatus.COMPLETED,
                            WorkflowStatus.FAILED,
                        ):
                            workflows.append(int(item.name))
                    except Exception:
                        pass
        return workflows
