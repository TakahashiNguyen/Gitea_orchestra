"""Issues Webhook Payload."""

from __future__ import annotations

from src.webhook.models.core.issue import Issue  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.enums.action_type import (  # noqa: TC001  # required at runtime by Pydantic v2
    ActionType,
)


class IssuesPayload(WebhookPayload):
    """Issues webhook payload.

    Attributes:
        action: Action performed.
        issue: Related issue.
    """

    action: ActionType
    issue: Issue
