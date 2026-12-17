"""Request/Response models for orchestra endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class HumanSelectionRequest(BaseModel):
    """Request for human selection.

    Attributes:
        delivery_id: Unique delivery identifier.
        action: Action to take (execute, refine, abort).
        index: Index of selected proposal.
        dry_run: Whether to run in dry-run mode.
        feedback: Feedback text for refine action.
    """

    delivery_id: str
    action: str  # "execute", "refine", "abort"
    index: int | None = None  # Index of selected proposal
    dry_run: bool = False
    feedback: str | None = None


class StatusResponse(BaseModel):
    """Status response.

    Attributes:
        delivery_id: Unique delivery identifier.
        status: Current status string.
        current_step: Current step in orchestration.
        proposals_count: Number of proposals generated.
        error: Error message if any.
        current_agent: Currently active agent.
        repo_info: Repository information.
        issue_or_pr_info: Issue/PR information.
        thinking_logs: Recent thinking log entries.
    """

    delivery_id: str
    status: str
    current_step: str | None = None
    proposals_count: int | None = None
    error: str | None = None
    current_agent: str | None = None
    repo_info: dict[str, Any] | None = None
    issue_or_pr_info: dict[str, Any] | None = None
    thinking_logs: list[dict[str, Any]] = []


class LogsResponse(BaseModel):
    """Streaming logs response.

    Attributes:
        delivery_id: Unique delivery identifier.
        logs: List of log entries.
        cursor: Cursor for pagination.
    """

    delivery_id: str
    logs: list[dict[str, Any]]
    cursor: int | None = None
