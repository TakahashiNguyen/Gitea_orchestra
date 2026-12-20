"""Webhook context TypedDict for type-safe context passing."""

from typing import TypedDict


class WebhookContext(TypedDict):
    """Context data for webhook processing."""

    delivery_id: str
    owner: str
    repo: str
    issue_number: int
    comment_id: int
    comment_author: str
