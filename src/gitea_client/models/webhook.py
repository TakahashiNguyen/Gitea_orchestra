"""Gitea Webhook Model.

Pydantic model for Gitea webhook data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003
from typing import Any

from pydantic import BaseModel


class GiteaWebhook(BaseModel):
    """Gitea webhook model.

    Attributes:
        id: Unique webhook ID.
        type: Webhook type.
        config: Webhook configuration.
        events: List of subscribed events.
        active: Whether webhook is active.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        url: Webhook URL.
    """

    id: int
    type: str
    config: dict[str, Any]
    events: list[str]
    active: bool
    created_at: datetime
    updated_at: datetime
    url: str
