"""Gitea Commit Model."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003  # required at runtime by Pydantic v2
from typing import Any

from pydantic import BaseModel

from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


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
