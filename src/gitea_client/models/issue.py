"""Gitea Issue Model.

Pydantic model for Gitea issue data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from src.gitea_client.models.label import GiteaLabel
    from src.gitea_client.models.milestone import GiteaMilestone
    from src.gitea_client.models.repository import GiteaRepository
    from src.gitea_client.models.user import GiteaUser


class GiteaIssue(BaseModel):
    """Gitea issue model.

    Attributes:
        id: Unique issue ID.
        number: Issue number in repository.
        title: Issue title.
        body: Issue body/description (optional).
        state: Issue state (open, closed).
        labels: List of labels.
        assignee: Primary assignee (optional).
        assignees: List of assignees.
        milestone: Milestone (optional).
        comments: Number of comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        author: Issue author.
        repository: Parent repository.
        html_url: Issue web URL.
        pull_request: PR info if issue is a PR (optional).
    """

    id: int
    number: int
    title: str
    body: str | None = None
    state: str
    labels: list[GiteaLabel] = Field(default_factory=list)
    assignee: GiteaUser | None = None
    assignees: list[GiteaUser] = Field(default_factory=list)
    milestone: GiteaMilestone | None = None
    comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    author: GiteaUser
    repository: GiteaRepository
    html_url: str
    pull_request: dict[str, Any] | None = None
