"""Gitea User Model.

Pydantic model for Gitea user data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003

from pydantic import BaseModel


class GiteaUser(BaseModel):
    """Gitea user model.

    Attributes:
        id: Unique user ID.
        login: Username/login.
        full_name: Full name (optional).
        email: Email address (optional).
        avatar_url: Avatar image URL (optional).
        html_url: Profile page URL.
        type: User type (typically "User").
        site_admin: Whether user is a site administrator.
        created_at: Account creation timestamp (optional).
    """

    id: int
    login: str
    full_name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    html_url: str
    type: str = "User"
    site_admin: bool = False
    created_at: datetime | None = None
