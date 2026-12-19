"""Pull Request Webhook Payload."""

from __future__ import annotations

from src.webhook.models.core.pull_request import (  # noqa: TC001  # required at runtime by Pydantic v2
    PullRequest,
)
from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.enums.action_type import (  # noqa: TC001  # required at runtime by Pydantic v2
    ActionType,
)


class PullRequestPayload(WebhookPayload):
    """Pull request webhook payload.

    Attributes:
        action: Action performed.
        pull_request: Related pull request.
    """

    action: ActionType
    pull_request: PullRequest
