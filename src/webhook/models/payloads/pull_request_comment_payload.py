"""Pull Request Comment Webhook Payload."""

from __future__ import annotations

from src.webhook.models.core.comment import (  # noqa: TC001  # required at runtime by Pydantic v2
    Comment,
)
from src.webhook.models.core.pull_request import (  # noqa: TC001  # required at runtime by Pydantic v2
    PullRequest,
)
from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.enums.action_type import (  # noqa: TC001  # required at runtime by Pydantic v2
    ActionType,
)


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
