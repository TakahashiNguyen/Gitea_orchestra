"""Claude Hook Handler for testing Gitea -> AI interaction."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import ValidationError

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.models.claude_code import ClaudeSDKError, run_claude_cli
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.verify import WebhookSignatureVerifier

if TYPE_CHECKING:
    from src.webhook.models.types import AnyPayload

# Router and service name
claude_hook_router = APIRouter()
_SERVICE_NAME_CLAUDE_HOOK: str = "ai-orchestra-runner"

_logger = LoggingConfig.get_logger(__name__)


class ClaudeHook:
    """Claude hook handler for testing Gitea -> AI interaction."""

    @staticmethod
    def build_prompt(event_type: str, payload: AnyPayload) -> str:  # noqa: ARG004
        """Build prompt for Claude CLI from webhook payload."""
        # All payload types have a model_dump method via WebhookPayload base class
        return json.dumps(payload.model_dump(mode="json"), default=str)

    @staticmethod
    async def simulate_gitea_event(
        x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
        body: bytes = Depends(WebhookSignatureVerifier.verify),
    ) -> dict[str, str]:
        """Forward a signed Gitea event to the Claude CLI and return its reply."""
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
                ClaudeHook.build_prompt(event_type, payload),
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
