"""Gitea Hook Model.

Pydantic model for Gitea hook data (webhook listing).
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel


class GiteaHook(BaseModel):
    """Gitea hook model (for webhook listing).

    Attributes:
        id: Unique hook ID.
        type: Hook type.
        config: Hook configuration.
        events: List of subscribed events.
        active: Whether hook is active.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
    """

    id: int
    type: str
    config: dict[str, Any]
    events: list[str]
    active: bool
    created_at: datetime
    updated_at: datetime
