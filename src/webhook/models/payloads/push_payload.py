"""Push Webhook Payload."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.webhook.models.core.commit import Commit
    from src.webhook.models.core.user import User

from src.webhook.models.core.webhook_payload import WebhookPayload


class PushPayload(WebhookPayload):
    """Push webhook payload.

    Attributes:
        ref: Git ref that was pushed.
        before: Previous commit SHA.
        after: New commit SHA.
        commits: List of commits.
        compare_url: Compare URL.
        pusher: User who pushed.
    """

    ref: str
    before: str
    after: str
    commits: list[Commit]
    compare_url: str
    pusher: User
