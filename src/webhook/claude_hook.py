"""Claude hook server: forward signed Gitea events to the Claude CLI.

Mounted at /claude-webhook. The /simulate endpoint is a Gitea -> AI round-trip
for testing; /test reports reachability and CLI presence.
"""

from __future__ import annotations

import json
import shutil

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import ValidationError

from src.config import settings
from src.orchestra.models.claude_code import ClaudeSDKError, run_claude_cli
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.models.payloads.issues_payload import IssuesPayload
from src.webhook.models.payloads.pull_request_comment_payload import (
    PullRequestCommentPayload,
)
from src.webhook.models.payloads.pull_request_payload import PullRequestPayload
from src.webhook.models.types import AnyPayload
from src.webhook.webhook import WebhookHandler

# Claude hook router (separate for /claude-webhook prefix)
claude_hook_router = APIRouter()

# Service name
_SERVICE_NAME_CLAUDE_HOOK: str = "ai-orchestra-runner"


class ClaudeHook:
    """Claude hook handler for testing Gitea -> AI interaction."""

    @staticmethod
    def _build_prompt(event_type: str, payload: AnyPayload) -> str:
        """Describe the Gitea event as a headless prompt for the Claude CLI.

        Args:
            event_type: Gitea event type string.
            payload: Parsed webhook payload.

        Returns:
            Prompt string for Claude CLI.
        """
        if isinstance(payload, IssueCommentPayload | PullRequestCommentPayload):
            return f"Gitea {event_type} comment:\n{payload.comment.body}"
        if isinstance(payload, IssuesPayload):
            issue = payload.issue
            return f"Gitea issue #{issue.number} ({issue.title}):\n{issue.body or ''}"
        if isinstance(payload, PullRequestPayload):
            pull = payload.pull_request
            return f"Gitea PR #{pull.number} ({pull.title}):\n{pull.body or ''}"
        return json.dumps(payload.model_dump(mode="json"), default=str)

    @staticmethod
    async def simulate_gitea_event(
        x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
        body: bytes = Depends(WebhookHandler.verify_webhook_signature),
    ) -> dict[str, str]:
        """Forward a signed Gitea event to the Claude CLI and return its reply.

        Args:
            x_gitea_event: Gitea event type (issues, issue_comment, pull_request, ...).
            body: Raw signed webhook body.

        Returns:
            The event metadata plus the Claude CLI response text.

        Raises:
            HTTPException: 400 for malformed payloads, 502 when the CLI fails.
        """
        event_type = x_gitea_event or "unknown"
        try:
            payload_dict = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload"
            ) from exc

        try:
            payload = WebhookPayloadParser.parse_webhook_payload(event_type, payload_dict)
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid payload for event {event_type}",
            ) from exc

        try:
            ai_response = await run_claude_cli(
                ClaudeHook._build_prompt(event_type, payload),
                anthropic_base_url=settings.ANTHROPIC_BASE_URL,
                api_key_helper=settings.ANTHROPIC_API_KEY_HELPER,
            )
        except ClaudeSDKError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Claude CLI failed: {exc}",
            ) from exc

        return {
            "status": "ok",
            "service": _SERVICE_NAME_CLAUDE_HOOK,
            "event_type": event_type,
            "ai_response": ai_response,
        }

    @staticmethod
    async def test_claude_hook() -> dict[str, str | bool]:
        """Test endpoint to verify the hook is reachable and the CLI is installed."""
        return {
            "status": "ok",
            "message": "Claude hook endpoint is reachable",
            "service": _SERVICE_NAME_CLAUDE_HOOK,
            "claude_cli_available": shutil.which("claude") is not None,
        }


# Register Claude hook routes
claude_hook_router.add_api_route(
    "/simulate",
    endpoint=ClaudeHook.simulate_gitea_event,
    methods=["POST"],
    status_code=status.HTTP_200_OK,
    tags=["claude-webhook"],
)
claude_hook_router.add_api_route(
    "/test",
    endpoint=ClaudeHook.test_claude_hook,
    methods=["GET"],
    tags=["claude-webhook"],
)
