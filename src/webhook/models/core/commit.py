"""Gitea Commit Model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

if TYPE_CHECKING:
    from datetime import datetime

    from src.webhook.models.core.user import User


class Commit(BaseModel):
    """Gitea commit model.

    Attributes:
        id: Commit SHA.
        message: Commit message.
        timestamp: Commit timestamp.
        author: Commit author (may be minimal dict from Gitea).
        committer: Commit committer (may be minimal dict from Gitea).
        url: Commit web URL.
    """

    id: str
    message: str
    timestamp: datetime
    author: User | dict[str, Any]
    committer: User | dict[str, Any]
    url: str
