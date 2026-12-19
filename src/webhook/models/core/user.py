"""Gitea User Model."""

from __future__ import annotations

from pydantic import BaseModel, Field


class User(BaseModel):
    """Gitea user model.

    Attributes:
        id: Unique user ID.
        login: Username/login (required).
        full_name: Full name (optional).
        email: Email address (optional).
        avatar_url: Avatar image URL (optional).
        html_url: Profile page URL (optional in webhook payloads).
        type: User type (typically "User").
        site_admin: Whether user is a site administrator.
    """

    id: int | None = None
    login: str = Field(..., description="Username/login")
    full_name: str | None = None
    email: str | None = None
    avatar_url: str | None = None
    html_url: str | None = None
    type: str = "User"
    site_admin: bool = False
