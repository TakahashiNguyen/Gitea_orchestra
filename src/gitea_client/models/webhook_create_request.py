"""Gitea Create Webhook Request Model.

Pydantic model for creating a webhook request.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class CreateWebhookRequest(BaseModel):
    """Request to create a webhook.

    Attributes:
        type: Webhook type (default: gitea).
        config: Webhook configuration.
        events: List of events to subscribe to.
        active: Whether webhook is active.
    """

    type: str = "gitea"
    config: dict[str, Any]
    events: list[str]
    active: bool = True
