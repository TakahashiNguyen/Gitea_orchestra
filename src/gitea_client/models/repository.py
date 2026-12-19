"""Gitea Repository Model.

Pydantic model for Gitea repository data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from src.gitea_client.models.user import GiteaUser


class GiteaRepository(BaseModel):
    """Gitea repository model.

    Attributes:
        id: Unique repository ID.
        name: Repository name.
        full_name: Full name (owner/repo).
        description: Repository description (optional).
        private: Whether repository is private.
        html_url: Repository web URL.
        clone_url: HTTPS clone URL.
        ssh_url: SSH clone URL.
        default_branch: Default branch name.
        owner: Repository owner.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        size: Repository size in KB.
        language: Primary language (optional).
        forks_count: Number of forks.
        open_issues_count: Number of open issues.
        watchers_count: Number of watchers.
    """

    id: int
    name: str
    full_name: str
    description: str | None = None
    private: bool = False
    html_url: str
    clone_url: str
    ssh_url: str
    default_branch: str = "main"
    owner: GiteaUser
    created_at: datetime
    updated_at: datetime
    size: int = 0
    language: str | None = None
    forks_count: int = 0
    open_issues_count: int = 0
    watchers_count: int = 0
