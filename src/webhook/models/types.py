"""Webhook payload union type."""

from __future__ import annotations

from src.webhook.models.core.webhook_payload import WebhookPayload
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.models.payloads.issues_payload import IssuesPayload
from src.webhook.models.payloads.pull_request_comment_payload import PullRequestCommentPayload
from src.webhook.models.payloads.pull_request_payload import PullRequestPayload
from src.webhook.models.payloads.push_payload import PushPayload

AnyPayload = (
    IssueCommentPayload
    | PullRequestCommentPayload
    | IssuesPayload
    | PullRequestPayload
    | PushPayload
    | WebhookPayload
)
