"""Gitea Comment Model.

Pydantic model for Gitea comment data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from src.gitea_client.models.user import GiteaUser


class GiteaComment(BaseModel):
    """Gitea comment model.

    Attributes:
        id: Unique comment ID.
        body: Comment body text.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        author: Comment author.
        issue_url: Related issue URL (optional).
        html_url: Comment web URL.
    """

    id: int
    body: str
    created_at: datetime
    updated_at: datetime
    author: GiteaUser
    issue_url: str | None = None
    html_url: str
