"""Gitea Issue Model."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from typing import Any

from pydantic import BaseModel, Field

from src.webhook.models.core.label import Label  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models.core.repository import (  # noqa: TC001  # required at runtime by Pydantic v2
    Repository,
)
from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


class Issue(BaseModel):
    """Gitea issue model.

    Attributes:
        id: Unique issue ID.
        number: Issue number in repository.
        title: Issue title.
        body: Issue body/description (optional).
        state: Issue state (open, closed).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees (may be null in webhook).
        milestone: Milestone data (optional).
        comments: Number of comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        user: Issue author (Gitea uses 'user' not 'author' in webhook).
        repository: Parent repository (may have partial fields in webhook).
        html_url: Issue web URL.
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str | None = None
    labels: list[Label] = Field(default_factory=list)
    assignee: User | None = None
    assignees: list[User] | None = None
    milestone: dict[str, Any] | None = None
    comments: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None
    closed_at: datetime | None = None
    user: User | dict[str, Any] | None = None  # Gitea uses 'user' field, may be minimal dict
    repository: Repository | dict[str, Any] | None = None  # Webhook may send partial repo
    html_url: str | None = None

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any] | None:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the issue.
        """
        return self.user
