"""Issue Comment Webhook Payload."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.webhook.models.core.comment import Comment
    from src.webhook.models.core.issue import Issue
    from src.webhook.models.enums.action_type import ActionType

from src.webhook.models.core.webhook_payload import WebhookPayload


class IssueCommentPayload(WebhookPayload):
    """Issue comment webhook payload.

    Attributes:
        action: Action performed.
        issue: Related issue.
        comment: The comment.
    """

    action: ActionType
    issue: Issue
    comment: Comment
