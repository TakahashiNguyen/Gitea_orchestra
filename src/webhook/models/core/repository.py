"""Gitea Repository Model."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from typing import Any

from pydantic import BaseModel

from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


class Repository(BaseModel):
    """Gitea repository model.

    Attributes:
        id: Unique repository ID.
        name: Repository name.
        full_name: Full name (owner/repo).
        description: Repository description (optional).
        private: Whether repository is private.
        html_url: Repository web URL (optional in webhook).
        clone_url: HTTPS clone URL (optional in webhook).
        ssh_url: SSH clone URL (optional in webhook).
        default_branch: Default branch name.
        owner: Repository owner (may be string or User in webhook).
        created_at: Creation timestamp (optional in webhook).
        updated_at: Last update timestamp (optional in webhook).
        language: Primary language (optional).
    """

    id: int | None = None
    name: str | None = None
    full_name: str | None = None
    description: str | None = None
    private: bool = False
    html_url: str | None = None
    clone_url: str | None = None
    ssh_url: str | None = None
    default_branch: str = "main"
    owner: User | str | dict[str, Any] | None = None  # Webhook may send string or dict
    created_at: datetime | None = None
    updated_at: datetime | None = None
    language: str | None = None
