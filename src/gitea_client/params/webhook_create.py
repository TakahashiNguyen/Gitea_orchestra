"""Gitea Create Webhook Parameters.

Data class for Gitea create webhook operation parameters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CreateWebhookParams:
    """Parameters for creating a webhook.

    Attributes:
        owner: Repository owner.
        repo: Repository name.
        url: Webhook URL.
        secret: Webhook secret.
        events: List of event names.
    """

    owner: str
    repo: str
    url: str
    secret: str
    events: list[str]
