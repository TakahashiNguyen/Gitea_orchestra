"""Webhook context data for Orchestra."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WebhookContext:
    """Context data for webhook processing."""

    delivery_id: str
    owner: str
    repo: str
    issue_number: int
    comment_id: int
    comment_author: str
