"""Webhook Payload Parser."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.models.payloads.issues_payload import IssuesPayload
from src.webhook.models.payloads.pull_request_comment_payload import PullRequestCommentPayload
from src.webhook.models.payloads.pull_request_payload import PullRequestPayload
from src.webhook.models.payloads.push_payload import PushPayload

if TYPE_CHECKING:
    from src.webhook.models.types import AnyPayload


class WebhookPayloadParser:
    """Parser for Gitea webhook payloads."""

    @staticmethod
    def parse_webhook_payload(event_type: str, payload: dict[str, Any]) -> AnyPayload:
        """Parse webhook payload based on event type.

        Args:
            event_type: Gitea event type string.
            payload: Raw webhook payload dictionary.

        Returns:
            Parsed payload as appropriate model type.

        Raises:
            ValidationError: If payload doesn't match expected schema.
        """
        if event_type == "issue_comment":
            return IssueCommentPayload(**payload)
        elif event_type == "pull_request_comment":
            return PullRequestCommentPayload(**payload)
        elif event_type == "issues":
            return IssuesPayload(**payload)
        elif event_type == "pull_request":
            return PullRequestPayload(**payload)
        elif event_type == "push":
            return PushPayload(**payload)
        else:
            return WebhookPayload(**payload)
