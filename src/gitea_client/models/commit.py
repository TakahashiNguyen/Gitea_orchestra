"""Gitea Commit Model.

Pydantic model for Gitea commit data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from src.gitea_client.models.user import GiteaUser


class GiteaCommit(BaseModel):
    """Gitea commit model.

    Attributes:
        id: Commit SHA.
        message: Commit message.
        timestamp: Commit timestamp.
        author: Commit author.
        committer: Commit committer.
        url: Commit web URL.
        parents: List of parent commits.
    """

    id: str
    message: str
    timestamp: datetime
    author: GiteaUser
    committer: GiteaUser
    url: str
    parents: list[dict[str, str]] = Field(default_factory=list)
