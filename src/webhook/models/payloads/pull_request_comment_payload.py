"""Pull Request Comment Webhook Payload."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.webhook.models.core.webhook_payload import WebhookPayload

if TYPE_CHECKING:
    from src.webhook.models.core.comment import Comment
    from src.webhook.models.core.pull_request import PullRequest
    from src.webhook.models.enums.action_type import ActionType


class PullRequestCommentPayload(WebhookPayload):
    """Pull request comment webhook payload.

    Attributes:
        action: Action performed.
        pull_request: Related pull request.
        comment: The comment.
    """

    action: ActionType
    pull_request: PullRequest
    comment: Comment
