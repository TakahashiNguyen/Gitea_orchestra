"""Pull Request Webhook Payload."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.webhook.models.core.webhook_payload import WebhookPayload

if TYPE_CHECKING:
    from src.webhook.models.core.pull_request import PullRequest
    from src.webhook.models.enums.action_type import ActionType


class PullRequestPayload(WebhookPayload):
    """Pull request webhook payload.

    Attributes:
        action: Action performed.
        pull_request: Related pull request.
    """

    action: ActionType
    pull_request: PullRequest
