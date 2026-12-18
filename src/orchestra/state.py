"""File-based State Manager for Orchestra.

Manages persistence of workflow state to .agent-workflow/<issue_id>/
using JSON files for state and proposals, Markdown for context.
Includes atomic writes, idempotency store, and file-based locking with TTL.
"""

from __future__ import annotations

import fcntl
import json
import shutil
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.models import (
    AgentRole,
    HistoryEvent,
    LockInfo,
    ProposalType,
    WorkflowConfig,
    WorkflowState,
    WorkflowStatus,
    redact_secrets,
    validate_proposal_schema,
)

if TYPE_CHECKING:
    from collections.abc import Generator

logger = LoggingConfig.get_logger(__name__)


# =============================================================================
# FILE LOCK
# =============================================================================


class FileLock:
    """File-based lock for inter-process synchronization with TTL support."""

    def __init__(self, lock_path: Path, timeout: float = 30.0, poll_interval: float = 0.1) -> None:
        self.lock_path = lock_path
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._lock_file: Any = None
        self._lock_info: LockInfo | None = None

    def acquire(self) -> bool:
        """Acquire the lock. Returns True if successful."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        start_time = time.time()
        while time.time() - start_time < self.timeout:
            try:
                self._lock_file = open(self.lock_path, "w")
                fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                # Write lock info with PID and expiry
                self._lock_info = LockInfo.create(
                    issue_id=int(self.lock_path.parent.parent.name),
                    role=AgentRole(self.lock_path.stem.replace(".lock", "")),
                )
                self._lock_file.write(self._lock_info.to_file_content())
                self._lock_file.flush()
                return True
            except OSError:
                if self._lock_file:
                    self._lock_file.close()
                    self._lock_file = None
                time.sleep(self.poll_interval)
        return False

    def acquire_or_reclaim(self, role: AgentRole, issue_id: int, ttl_seconds: int = 1800) -> bool:
        """Acquire lock, reclaiming if expired."""
        # Check if lock exists and is expired
        if self.lock_path.exists():
            try:
                with open(self.lock_path) as f:
                    content = f.read().strip()
                if content:
                    existing = LockInfo.from_file_content(content)
                    if existing.is_expired():
                        logger.info(
                            "Reclaiming expired lock",
                            issue_id=issue_id,
                            role=role.value,
                            old_holder=existing.holder_role.value,
                        )
                        # Force remove expired lock
                        with suppress(OSError):
                            self.lock_path.unlink()
                    elif existing.holder_role == role:
                        # Same role already holds lock (reentrant)
                        return True
            except Exception:
                # Corrupted lock file, remove it
                with suppress(OSError):
                    self.lock_path.unlink()

        return self.acquire()

    def release(self) -> None:
        """Release the lock."""
        if self._lock_file:
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
            self._lock_file.close()
            self._lock_file = None
        with suppress(OSError):
            self.lock_path.unlink(missing_ok=True)

    def __enter__(self) -> FileLock:
        if not self.acquire():
            raise TimeoutError(f"Could not acquire lock {self.lock_path} within {self.timeout}s")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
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


# =============================================================================
# STATE MANAGER
# =============================================================================


class StateManager:
    """Manages file-based workflow state persistence."""

    def __init__(self, base_path: str | None = None) -> None:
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

    # -------------------------------------------------------------------------
    # STATE OPERATIONS (Atomic writes via temp file + replace)
    # -------------------------------------------------------------------------

    def _write_state_atomic(self, issue_id: int, state: WorkflowState) -> None:
        """Write state.json atomically using temp file + replace."""
        state_file = self._state_file(issue_id)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = state_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w") as f:
                # Redact secrets before writing
                state_dict = state.model_dump(mode="json")
                # Redact secrets in metadata
                if "metadata" in state_dict:
                    for key, value in state_dict["metadata"].items():
                        if isinstance(value, str):
                            state_dict["metadata"][key] = redact_secrets(value)
                json.dump(state_dict, f, indent=2, default=str)
            temp_file.replace(state_file)
        except Exception:
            with suppress(OSError):
                temp_file.unlink()
            raise

    def _read_state(self, issue_id: int) -> WorkflowState | None:
        """Read state.json."""
        state_file = self._state_file(issue_id)
        if not state_file.exists():
            return None
        try:
            with open(state_file) as f:
                data = json.load(f)
            return WorkflowState.model_validate(data)
        except Exception as e:
            logger.error("Failed to read state", issue_id=issue_id, error=str(e))
            return None

    def get_state(self, issue_id: int) -> WorkflowState | None:
        """Get current workflow state."""
        return self._read_state(issue_id)

    def update_state(self, issue_id: int, state: WorkflowState) -> None:
        """Update workflow state atomically and append history."""
        state.last_updated = datetime.now(UTC)
        self._write_state_atomic(issue_id, state)
        self._append_history(
            issue_id,
            HistoryEvent(
                event_type="state_update",
                role=state.current_role,
                message=f"State updated: {state.status.value}",
                metadata={"current_role": state.current_role.value if state.current_role else None},
            ),
        )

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
        self._write_state_atomic(issue_id, state)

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

    # -------------------------------------------------------------------------
    # CONTEXT OPERATIONS
    # -------------------------------------------------------------------------

    def _write_context(self, issue_id: int, content: str) -> None:
        """Write context.md (redacted)."""
        context_file = self._context_file(issue_id)
        context_file.parent.mkdir(parents=True, exist_ok=True)
        with open(context_file, "w") as f:
            f.write(redact_secrets(content))

    def read_context(self, issue_id: int) -> str:
        """Read context.md."""
        context_file = self._context_file(issue_id)
        if not context_file.exists():
            return ""
        with open(context_file) as f:
            return f.read()

    def append_context(self, issue_id: int, content: str) -> None:
        """Append to context.md (redacted)."""
        current = self.read_context(issue_id)
        self._write_context(issue_id, current + "\n\n---\n\n" + redact_secrets(content))

    # -------------------------------------------------------------------------
    # PROPOSAL OPERATIONS
    # -------------------------------------------------------------------------

    def write_proposal(self, issue_id: int, role: AgentRole, proposal: ProposalType) -> None:
        """Write proposal JSON atomically (redacted)."""
        proposal_file = self._proposal_file(issue_id, role)
        proposal_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = proposal_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w") as f:
                proposal_dict = proposal.model_dump(mode="json")
                # Redact secrets in proposal
                json_str = json.dumps(proposal_dict, default=str)
                json_str = redact_secrets(json_str)
                f.write(json_str)
            temp_file.replace(proposal_file)
        except Exception:
            with suppress(OSError):
                temp_file.unlink()
            raise

    def read_proposal(self, issue_id: int, role: AgentRole) -> ProposalType | None:
        """Read and validate proposal JSON."""
        proposal_file = self._proposal_file(issue_id, role)
        if not proposal_file.exists():
            return None
        try:
            with open(proposal_file) as f:
                data = json.load(f)
            return validate_proposal_schema(role, data)
        except Exception as e:
            logger.error(
                "Failed to read proposal", issue_id=issue_id, role=role.value, error=str(e)
            )
            return None

    # -------------------------------------------------------------------------
    # HISTORY OPERATIONS
    # -------------------------------------------------------------------------

    def _append_history(self, issue_id: int, event: HistoryEvent) -> None:
        """Append to history/events.jsonl."""
        history_file = self._history_file(issue_id)
        history_file.parent.mkdir(parents=True, exist_ok=True)
        with open(history_file, "a") as f:
            f.write(json.dumps(event.model_dump(mode="json"), default=str) + "\n")

    def read_history(self, issue_id: int) -> list[HistoryEvent]:
        """Read history/events.jsonl."""
        history_file = self._history_file(issue_id)
        if not history_file.exists():
            return []
        events = []
        with open(history_file) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        data = json.loads(line)
                        events.append(HistoryEvent.model_validate(data))
                    except Exception:
                        pass
        return events

    # -------------------------------------------------------------------------
    # LOCK OPERATIONS
    # -------------------------------------------------------------------------

    def acquire_lock(
        self,
        issue_id: int,
        role: AgentRole,
        timeout: float = 30.0,
        ttl_seconds: int = 1800,
    ) -> FileLock | None:
        """Acquire role lock for issue with TTL and reclaim support."""
        lock_file = self._lock_file(issue_id, role)
        lock = FileLock(lock_file, timeout=timeout)
        if lock.acquire_or_reclaim(role, issue_id, ttl_seconds):
            return lock
        return None

    def release_lock(self, lock: FileLock) -> None:
        """Release role lock."""
        lock.release()

    def is_locked(self, issue_id: int, role: AgentRole) -> bool:
        """Check if role lock exists and is held (not expired)."""
        lock_file = self._lock_file(issue_id, role)
        if not lock_file.exists():
            return False
        try:
            with open(lock_file) as f:
                content = f.read().strip()
            if content:
                existing = LockInfo.from_file_content(content)
                return not existing.is_expired()
        except Exception:
            pass
        return False

    def get_lock_info(self, issue_id: int, role: AgentRole) -> LockInfo | None:
        """Get lock info if lock exists."""
        lock_file = self._lock_file(issue_id, role)
        if not lock_file.exists():
            return None
        try:
            with open(lock_file) as f:
                content = f.read().strip()
            if content:
                return LockInfo.from_file_content(content)
        except Exception:
            pass
        return None

    # -------------------------------------------------------------------------
    # IDEMPOTENCY OPERATIONS
    # -------------------------------------------------------------------------

    def check_idempotency(self, issue_id: int, idempotency_key: str) -> bool:
        """Check if workflow with this idempotency key already exists."""
        state = self._read_state(issue_id)
        if state is None:
            return False
        return state.is_key_processed(idempotency_key)

    def mark_idempotency_processed(self, issue_id: int, idempotency_key: str) -> bool:
        """Mark idempotency key as processed. Returns True if newly added."""
        state = self._read_state(issue_id)
        if state is None:
            return False
        if state.is_key_processed(idempotency_key):
            return False
        state.record_processed_key(idempotency_key)
        self._write_state_atomic(issue_id, state)
        return True

    # -------------------------------------------------------------------------
    # CLEANUP & MAINTENANCE
    # -------------------------------------------------------------------------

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
            logger.info("Archived workflow", issue_id=issue_id, archive_path=str(archive_path))
        else:
            shutil.rmtree(issue_dir)
            logger.info("Deleted workflow", issue_id=issue_id)

    def cleanup_expired_sandboxes(self, max_age_days: int = 7) -> int:
        """Clean up sandbox directories older than max_age_days.
        Returns number of cleaned directories.
        """
        sandbox_base = Path(settings.ORCHESTRA_SANDBOX_BASE_PATH)
        if not sandbox_base.exists():
            return 0

        cleaned = 0
        cutoff_time = time.time() - (max_age_days * 86400)
        for repo_dir in sandbox_base.iterdir():
            if not repo_dir.is_dir():
                continue
            for issue_dir in repo_dir.iterdir():
                if not issue_dir.is_dir():
                    continue
                try:
                    mtime = issue_dir.stat().st_mtime
                    if mtime < cutoff_time:
                        shutil.rmtree(issue_dir)
                        cleaned += 1
                        logger.info("Cleaned expired sandbox", path=str(issue_dir))
                except Exception as e:
                    logger.warning("Failed to clean sandbox", path=str(issue_dir), error=str(e))
        return cleaned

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

    def get_workflow_summary(self, issue_id: int) -> dict[str, Any] | None:
        """Get a summary of workflow state for display."""
        state = self._read_state(issue_id)
        if not state:
            return None
        return {
            "issue_id": state.issue_id,
            "status": state.status.value,
            "current_role": state.current_role.value if state.current_role else None,
            "participants": [r.value for r in state.participants],
            "phase_history": [
                {
                    "role": p.role.value,
                    "status": p.status.value,
                    "started_at": p.started_at.isoformat(),
                    "completed_at": p.completed_at.isoformat() if p.completed_at else None,
                    "pr_number": p.pr_number,
                    "error": p.error,
                }
                for p in state.phase_history
            ],
            "last_updated": state.last_updated.isoformat(),
            "feedback_loops": dict(state.feedback_loop_count),
        }
