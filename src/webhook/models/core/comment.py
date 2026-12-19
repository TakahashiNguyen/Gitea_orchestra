"""Gitea Comment Model."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from typing import Any

from pydantic import BaseModel

from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


class Comment(BaseModel):
    """Gitea comment model.

    Attributes:
        id: Unique comment ID.
        body: Comment body text.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        user: Comment author (Gitea uses 'user' not 'author').
        issue_url: Related issue URL (optional).
        html_url: Comment web URL.
    """

    id: int
    body: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    user: User | dict[str, Any] | None = None
    issue_url: str | None = None
    html_url: str | None = None

    # Alias for compatibility
    @property
    def author(self) -> User | dict[str, Any] | None:
        """Alias for 'user' field for backward compatibility.

        Returns:
            The user who created the comment.
        """
        return self.user
