"""Issue Comment Webhook Payload."""

from __future__ import annotations

from src.webhook.models.core.comment import (  # noqa: TC001  # required at runtime by Pydantic v2
    Comment,
)
from src.webhook.models.core.issue import Issue  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.enums.action_type import (  # noqa: TC001  # required at runtime by Pydantic v2
    ActionType,
)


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
