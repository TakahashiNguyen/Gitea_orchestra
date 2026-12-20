"""File-based State Manager for Orchestra.

Manages persistence of workflow state to .agent-workflow/<owner>__<repo>/<issue_id>/
using JSON files for state and proposals, Markdown for context.
State is keyed by owner/repo/issue_id so the same issue number across different
repositories does not collide.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.state.new_models.file_lock import FileLock
from src.orchestra.state.new_models.workflow_state import (
    AgentRole,
    HistoryEvent,
    ProposalType,
    WorkflowConfig,
    WorkflowState,
    WorkflowStatus,
)

logger = LoggingConfig.get_logger(__name__)


class StateManager:
    """Manages file-based workflow state persistence."""

    def __init__(self, base_path: str | None = None) -> None:
        self.base_path = Path(base_path or settings.ORCHESTRA_STATE_PATH)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _issue_dir(self, owner: str, repo: str, issue_id: int) -> Path:
        return self.base_path / f"{owner}__{repo}" / str(issue_id)

    def _state_file(self, owner: str, repo: str, issue_id: int) -> Path:
        return self._issue_dir(owner, repo, issue_id) / "state.json"

    def _context_file(self, owner: str, repo: str, issue_id: int) -> Path:
        return self._issue_dir(owner, repo, issue_id) / "context.md"

    def _proposal_file(
        self, owner: str, repo: str, issue_id: int, role: AgentRole
    ) -> Path:
        return self._issue_dir(owner, repo, issue_id) / "proposals" / f"{role.value}.json"

    def _lock_file(
        self, owner: str, repo: str, issue_id: int, role: AgentRole
    ) -> Path:
        return self._issue_dir(owner, repo, issue_id) / "locks" / f"{role.value}.lock"

    def _history_file(self, owner: str, repo: str, issue_id: int) -> Path:
        return self._issue_dir(owner, repo, issue_id) / "history" / "events.jsonl"

    def _ensure_dirs(self, owner: str, repo: str, issue_id: int) -> None:
        dirs = [
            self._issue_dir(owner, repo, issue_id),
            self._issue_dir(owner, repo, issue_id) / "proposals",
            self._issue_dir(owner, repo, issue_id) / "locks",
            self._issue_dir(owner, repo, issue_id) / "history",
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)

    def init_workflow(
        self,
        owner: str,
        repo: str,
        issue_id: int,
        idempotency_key: str,
        config: WorkflowConfig | None = None,
    ) -> WorkflowState:
        self._ensure_dirs(owner, repo, issue_id)

        state = WorkflowState(
            issue_id=issue_id,
            idempotency_key=idempotency_key,
            config=config or WorkflowConfig(),
        )

        self._write_state(owner, repo, issue_id, state)

        self._write_context(
            owner, repo, issue_id, f"# Workflow Context for Issue #{issue_id}\n\n---\n\n"
        )

        self._append_history(
            owner,
            repo,
            issue_id,
            HistoryEvent(
                event_type="workflow_init",
                role=None,
                message=f"Workflow initialized for issue #{issue_id}",
                metadata={"idempotency_key": idempotency_key},
            ),
        )

        return state

    def _write_state(self, owner: str, repo: str, issue_id: int, state: WorkflowState) -> None:
        state_file = self._state_file(owner, repo, issue_id)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = state_file.with_suffix(".tmp")
        with temp_file.open("w") as f:
            json.dump(state.model_dump(mode="json"), f, indent=2, default=str)
        temp_file.replace(state_file)

    def _read_state(self, owner: str, repo: str, issue_id: int) -> WorkflowState | None:
        state_file = self._state_file(owner, repo, issue_id)
        if not state_file.exists():
            return None
        with state_file.open() as f:
            data = json.load(f)
        return WorkflowState.model_validate(data)

    def get_state(self, owner: str, repo: str, issue_id: int) -> WorkflowState | None:
        return self._read_state(owner, repo, issue_id)

    def update_state(self, owner: str, repo: str, issue_id: int, state: WorkflowState) -> None:
        state.last_updated = datetime.now(UTC)
        self._write_state(owner, repo, issue_id, state)
        self._append_history(
            owner,
            repo,
            issue_id,
            HistoryEvent(
                event_type="state_update",
                role=state.current_role,
                message=f"State updated: {state.status.value}",
                metadata={
                    "current_role": state.current_role.value if state.current_role else None
                },
            ),
        )

    def _write_context(self, owner: str, repo: str, issue_id: int, content: str) -> None:
        context_file = self._context_file(owner, repo, issue_id)
        context_file.parent.mkdir(parents=True, exist_ok=True)
        with context_file.open("w") as f:
            f.write(content)

    def read_context(self, owner: str, repo: str, issue_id: int) -> str:
        context_file = self._context_file(owner, repo, issue_id)
        if not context_file.exists():
            return ""
        with context_file.open() as f:
            return f.read()

    def append_context(self, owner: str, repo: str, issue_id: int, content: str) -> None:
        current = self.read_context(owner, repo, issue_id)
        self._write_context(owner, repo, issue_id, current + "\n\n---\n\n" + content)

    def _write_proposal(
        self,
        owner: str,
        repo: str,
        issue_id: int,
        role: AgentRole,
        proposal: ProposalType,
    ) -> None:
        proposal_file = self._proposal_file(owner, repo, issue_id, role)
        proposal_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = proposal_file.with_suffix(".tmp")
        with temp_file.open("w") as f:
            json.dump(proposal.model_dump(mode="json"), f, indent=2, default=str)
        temp_file.replace(proposal_file)

    def read_proposal(
        self, owner: str, repo: str, issue_id: int, role: AgentRole
    ) -> ProposalType | None:
        proposal_file = self._proposal_file(owner, repo, issue_id, role)
        if not proposal_file.exists():
            return None
        with proposal_file.open() as f:
            data = json.load(f)
        return data  # type: ignore[no-any-return]

    def _append_history(
        self, owner: str, repo: str, issue_id: int, event: HistoryEvent
    ) -> None:
        history_file = self._history_file(owner, repo, issue_id)
        history_file.parent.mkdir(parents=True, exist_ok=True)
        with history_file.open("a") as f:
            f.write(json.dumps(event.model_dump(mode="json"), default=str) + "\n")

    def read_history(self, owner: str, repo: str, issue_id: int) -> list[HistoryEvent]:
        history_file = self._history_file(owner, repo, issue_id)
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
        self,
        owner: str,
        repo: str,
        issue_id: int,
        role: AgentRole,
        timeout: float = 30.0,
    ) -> FileLock | None:
        lock_file = self._lock_file(owner, repo, issue_id, role)
        lock = FileLock(lock_file, timeout=timeout)
        if lock.acquire():
            return lock
        return None

    def release_lock(self, lock: FileLock) -> None:
        lock.release()

    def is_locked(self, owner: str, repo: str, issue_id: int, role: AgentRole) -> bool:
        lock_file = self._lock_file(owner, repo, issue_id, role)
        if not lock_file.exists():
            return False
        lock = FileLock(lock_file, timeout=0.1, poll_interval=0.05)
        acquired = lock.acquire()
        if acquired:
            lock.release()
            return False
        return True

    def check_idempotency(
        self, owner: str, repo: str, issue_id: int, idempotency_key: str
    ) -> bool:
        state = self._read_state(owner, repo, issue_id)
        if state is None:
            return False
        return state.idempotency_key == idempotency_key

    def cleanup_workflow(
        self, owner: str, repo: str, issue_id: int, archive: bool = True
    ) -> None:
        issue_dir = self._issue_dir(owner, repo, issue_id)
        if not issue_dir.exists():
            return

        if archive:
            archive_dir = self.base_path / "archive"
            archive_dir.mkdir(exist_ok=True)
            timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            archive_path = archive_dir / f"{owner}__{repo}_{issue_id}_{timestamp}"

            shutil.move(str(issue_dir), str(archive_path))
        else:
            shutil.rmtree(str(issue_dir))

    def list_active_workflows(
        self, owner: str | None = None, repo: str | None = None
    ) -> list[int]:
        workflows: list[int] = []
        if not self.base_path.exists():
            return workflows
        for item in self.base_path.iterdir():
            if not item.is_dir() or "__" not in item.name:
                continue
            item_owner, _, item_repo = item.name.partition("__")
            if owner is not None and item_owner != owner:
                continue
            if repo is not None and item_repo != repo:
                continue
            for sub_item in item.iterdir():
                if sub_item.is_dir() and sub_item.name.isdigit():
                    state_file = sub_item / "state.json"
                    if state_file.exists():
                        try:
                            issue_id = int(sub_item.name)
                            state = self._read_state(item_owner, item_repo, issue_id)
                            if state and state.status not in (
                                WorkflowStatus.COMPLETED,
                                WorkflowStatus.FAILED,
                            ):
                                workflows.append(issue_id)
                        except Exception:
                            pass
        return workflows
