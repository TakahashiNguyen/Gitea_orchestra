"""Gitea Pull Request Model.

Pydantic model for Gitea pull request data.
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


class GiteaPullRequest(BaseModel):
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
        milestone: Milestone (optional).
        comments: Number of comments.
        review_comments: Number of review comments.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        closed_at: Close timestamp (optional).
        author: PR author.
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
    merged_by: GiteaUser | None = None
    labels: list[GiteaLabel] = Field(default_factory=list)
    assignee: GiteaUser | None = None
    assignees: list[GiteaUser] = Field(default_factory=list)
    milestone: GiteaMilestone | None = None
    comments: int = 0
    review_comments: int = 0
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    author: GiteaUser
    repository: GiteaRepository
    html_url: str
    diff_url: str
    patch_url: str
