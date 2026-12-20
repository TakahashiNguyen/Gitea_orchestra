"""Gitea Webhook Handler for Orchestra.

Handles incoming webhooks from Gitea with HMAC verification, whitelist,
anti-loop, idempotency, and file-based locking.
Only processes `issue_comment` events with `created` action.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, status

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.state.new_models.slash_command import SlashCommand, parse_slash_command
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.webhook_context import WebhookContext
from src.webhook.webhook_processor import WebhookProcessor

logger = LoggingConfig.get_logger(__name__)

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

    from src.webhook.models.core.comment import Comment

# Main webhook router
webhook_router = APIRouter()

# Service names
_SERVICE_NAME_WEBHOOK: str = "gitea-orchestra"

# Global actions that trigger approval handling
_GLOBAL_ACTIONS: frozenset[str] = frozenset({"approve", "reject", "status", "cancel"})

parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload


class WebhookHandler:
    """Webhook handler with HMAC verification and background processing."""

    @staticmethod
    async def verify_webhook_signature(
        request: Request,
        x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
    ) -> bytes:
        """Verify Gitea webhook HMAC signature.

        Gitea sends signature as `sha256=<hex_digest>` or raw hex digest.

        Args:
            request: FastAPI request object.
            x_gitea_signature: X-Gitea-Signature header value.

        Returns:
            Request body bytes if verification passes.

        Raises:
            HTTPException: If signature is missing or invalid.
        """
        body = await request.body()

        # No secret configured -> local dev, accept without verification
        if not settings.GITEA_WEBHOOK_SECRET:
            logger.debug("Webhook secret not configured, skipping verification")
            return body

        if not x_gitea_signature:
            logger.warning("Missing X-Gitea-Signature header")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing webhook signature",
            )

        # Gitea's X-Gitea-Signature is bare lowercase hex digest (no prefix)
        # X-Hub-Signature-256 uses "sha256=" prefix but we prefer X-Gitea-Signature
        signature = x_gitea_signature.strip()
        if signature.lower().startswith("sha256="):
            signature = signature.split("=", 1)[1]

        # Compute expected HMAC-SHA256
        expected_signature = hmac.new(
            settings.GITEA_WEBHOOK_SECRET.encode(),
            body,
            hashlib.sha256,
        ).hexdigest()

        # Constant-time comparison
        if not hmac.compare_digest(signature, expected_signature):
            logger.warning(
                "Invalid webhook signature - mismatch",
                received_preview=signature[:16],
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid webhook signature",
            )

        logger.debug("Webhook signature verified successfully")
        return body

    @staticmethod
    def is_bot_user(user_login: str) -> bool:
        """Check if the user is a bot account (from config).

        Args:
            user_login: GitHub/Gitea username.

        Returns:
            True if user is a bot, False otherwise.
        """
        bot_usernames = [u.lower() for u in settings.ORCHESTRA_BOT_USERNAMES]
        user_lower = user_login.lower()
        return any(bot in user_lower for bot in bot_usernames)

    @staticmethod
    def is_allowed_user(user_login: str) -> bool:
        """Check if user is in allowed users whitelist.

        Args:
            user_login: GitHub/Gitea username.

        Returns:
            True if user is allowed, False otherwise.
        """
        allowed_users = [u.lower() for u in settings.ORCHESTRA_ALLOWED_USERS]
        if not allowed_users:
            # Empty whitelist = allow all (for development)
            return True
        return user_login.lower() in allowed_users

    @staticmethod
    async def _process_webhook_background(
        event_type: str,
        _payload_dict: dict[str, Any],
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to process webhook event."""
        await WebhookProcessor.process_webhook_background(
            event_type, _payload_dict, trigger_command, context
        )

    @staticmethod
    async def _process_approval_command(
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to handle approval/rejection commands."""
        await WebhookProcessor.process_approval_command(trigger_command, context)

    @staticmethod
    def _extract_comment_author(comment: Comment) -> str:
        """Extract author login from a comment object."""
        return WebhookProcessor.extract_comment_author(comment)

    @staticmethod
    def _extract_repo_info(payload: IssueCommentPayload) -> tuple[str, str, int | None]:
        """Extract owner, repo, and issue number from payload."""
        return WebhookProcessor.extract_repo_info(payload)

    @staticmethod
    def _parse_and_validate_payload(
        event_type: str, body: bytes, _logger: BoundLogger
    ) -> tuple[dict[str, Any], IssueCommentPayload] | None:
        """Parse JSON payload and validate it is an IssueCommentPayload."""
        return WebhookProcessor.parse_and_validate_payload(event_type, body, _logger)

    @staticmethod
    async def handle_webhook(
        request: Request,
        background_tasks: BackgroundTasks,
        x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
        x_gitea_delivery: str | None = Header(None, alias="X-Gitea-Delivery"),
        x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
    ) -> dict[str, str | bool | None]:
        """Handle incoming Gitea webhook.

        Returns 200 OK immediately, processes async in background.
        Only processes `issue_comment` with `created` action.

        Args:
            request: FastAPI request.
            background_tasks: FastAPI background tasks.
            x_gitea_event: X-Gitea-Event header.
            x_gitea_delivery: X-Gitea-Delivery header.
            x_gitea_signature: X-Gitea-Signature header.

        Returns:
            Status dictionary.
        """
        event_type = x_gitea_event or "unknown"
        delivery_id = x_gitea_delivery or "unknown"

        _logger = LoggingConfig.get_logger(__name__)

        _logger.info(
            "Received webhook",
            event_type=event_type,
            delivery_id=delivery_id,
        )

        # Verify signature and extract body
        body = await WebhookHandler.verify_webhook_signature(request, x_gitea_signature)

        # Only process issue_comment events
        if event_type != "issue_comment":
            _logger.info("Ignoring non-issue_comment event", event_type=event_type)
            return {"status": "ignored", "reason": "not_issue_comment"}

        # Parse and validate payload
        parsed = WebhookHandler._parse_and_validate_payload(event_type, body, _logger)
        if parsed is None:
            return {"status": "ignored", "reason": "not_issue_comment_payload"}

        payload_dict, payload = parsed

        # Extract comment info
        comment = payload.comment
        comment_body = comment.body or ""
        comment_id = comment.id
        comment_author = WebhookHandler._extract_comment_author(comment)

        # Check whitelist and anti-loop
        is_allowed = WebhookHandler.is_allowed_user(comment_author)
        is_bot = WebhookHandler.is_bot_user(comment_author)
        if not is_allowed or is_bot:
            reason = "bot_user" if is_bot else "user_not_allowed"
            _logger.info("User not allowed or is bot, ignoring", user=comment_author, reason=reason)
            return {"status": "ignored", "reason": reason}

        # Parse slash command
        trigger_command = parse_slash_command(comment_body)
        if trigger_command is None:
            _logger.info("No valid slash command found", comment_body=comment_body[:100])
            return {"status": "ignored", "reason": "no_valid_command"}

        # Extract repo info
        owner, repo, issue_number = WebhookHandler._extract_repo_info(payload)

        if not owner or not repo or issue_number is None:
            _logger.warning("Missing repo/issue info in payload")
            return {"status": "error", "reason": "missing_repo_info"}

        # Build shared context
        context = WebhookContext(
            delivery_id=delivery_id,
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            comment_id=comment_id,
            comment_author=comment_author,
        )

        # Handle global approval/rejection commands
        if trigger_command.action in _GLOBAL_ACTIONS:
            # Queue approval handling instead of normal workflow
            background_tasks.add_task(
                WebhookHandler._process_approval_command,
                trigger_command=trigger_command,
                context=context,
            )
            _logger.info(
                "Approval command queued", delivery_id=delivery_id, action=trigger_command.action
            )
        else:
            _logger.info(
                "Valid slash command received",
                issue_id=issue_number,
                role=trigger_command.role.value,
                action=trigger_command.action,
                author=comment_author,
            )
            # Queue background processing - returns 200 immediately
            background_tasks.add_task(
                WebhookHandler._process_webhook_background,
                event_type=event_type,
                _payload_dict=payload_dict,
                trigger_command=trigger_command,
                context=context,
            )
            _logger.info("Webhook queued for background processing", delivery_id=delivery_id)

        return WebhookHandler._accepted_response(event_type, delivery_id, trigger_command)

    @staticmethod
    def _accepted_response(
        event_type: str, delivery_id: str, trigger_command: SlashCommand
    ) -> dict[str, str | bool | None]:
        """Build an accepted status response dict."""
        return {
            "status": "accepted",
            "event_type": event_type,
            "delivery_id": delivery_id,
            "trigger": trigger_command.raw_command,
        }

    @staticmethod
    async def test_webhook() -> dict[str, str]:
        """Test endpoint to verify webhook endpoint is reachable.

        Returns:
            Status dictionary.
        """
        return {
            "status": "ok",
            "message": "Webhook endpoint is reachable",
            "service": _SERVICE_NAME_WEBHOOK,
        }


# Register webhook routes
webhook_router.add_api_route(
    "",
    endpoint=WebhookHandler.handle_webhook,
    methods=["POST"],
    status_code=status.HTTP_200_OK,
)
webhook_router.add_api_route(
    "/",
    endpoint=WebhookHandler.handle_webhook,
    methods=["POST"],
    status_code=status.HTTP_200_OK,
)
webhook_router.add_api_route(
    "/test",
    endpoint=WebhookHandler.test_webhook,
    methods=["GET"],
    tags=["webhook"],
)
