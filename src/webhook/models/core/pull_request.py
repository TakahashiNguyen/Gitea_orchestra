"""Gitea Pull Request Model."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from typing import Any

from pydantic import BaseModel, Field

from src.webhook.models.core.label import Label  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models.core.repository import (  # noqa: TC001  # required at runtime by Pydantic v2
    Repository,
)
from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


class PullRequest(BaseModel):
    """Gitea pull request model.

    Attributes:
        id: Unique PR ID.
        number: PR number in repository.
        title: PR title.
        body: PR body/description (optional).
        state: PR state (open, closed, merged).
        head: Head branch info.
        base: Base branch info.
        mergeable: Whether PR can be merged (optional).
        merged: Whether PR has been merged.
        merged_at: Merge timestamp (optional).
        merged_by: User who merged (optional).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees.
        milestone: Milestone data (optional).
        comments: Number of comments.
        review_comments: Number of review comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        user: PR author (Gitea uses 'user' not 'author' in webhook).
        repository: Parent repository.
        html_url: PR web URL.
        diff_url: Diff URL.
        patch_url: Patch URL.
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    head: dict[str, Any]
    base: dict[str, Any]
    mergeable: bool | None = None
    merged: bool = False
    merged_at: datetime | None = None
    merged_by: User | None = None
    labels: list[Label] = Field(default_factory=list)
    assignee: User | None = None
    assignees: list[User] | None = None
    milestone: dict[str, Any] | None = None
    comments: int = 0
    review_comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    user: User | dict[str, Any]  # Gitea uses 'user' field, may be minimal dict
    repository: Repository | dict[str, Any]  # Webhook may send partial repo
    html_url: str
    diff_url: str
    patch_url: str

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any]:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the PR.
        """
        return self.user
