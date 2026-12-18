"""Gitea Webhook Handler for Orchestra.

Handles incoming webhooks from Gitea with HMAC verification, whitelist,
anti-loop, idempotency, and file-based locking.
Only processes `issue_comment` events with `created` action.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.state.new_models.slash_command import SlashCommand, parse_slash_command
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import WorkflowConfig, WorkflowStatus
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload

# Replace parse_webhook_payload calls
parse_webhook_payload = WebhookPayloadParser.parse_webhook_payload

router = APIRouter()

logger = LoggingConfig.get_logger(__name__)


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
    def generate_idempotency_key(issue_id: int, comment_id: int, command: str) -> str:
        """Generate idempotency key from issue, comment, and command.

        Args:
            issue_id: Issue number.
            comment_id: Comment ID.
            command: Slash command string.

        Returns:
            SHA256 hash truncated to 32 characters.
        """
        content = f"{issue_id}:{comment_id}:{command}"
        return hashlib.sha256(content.encode()).hexdigest()[:32]

    @staticmethod
    async def _process_webhook_background(
        event_type: str,
        payload_dict: dict[str, Any],
        trigger_command: SlashCommand,
        delivery_id: str,
        owner: str,
        repo: str,
        issue_number: int,
        comment_id: int,
        comment_author: str,
    ) -> None:
        """Background task to process webhook event.

        Runs the sequential role workflow.

        Args:
            event_type: Gitea event type.
            payload_dict: Raw webhook payload.
            trigger_command: Parsed slash command.
            delivery_id: Gitea delivery ID.
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.
            comment_id: Comment ID.
            comment_author: Comment author username.
        """
        logger = LoggingConfig.get_logger(__name__)

        logger.info(
            "Starting background webhook processing",
            delivery_id=delivery_id,
            event_type=event_type,
            issue_id=issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
        )

        # Initialize state manager
        state_manager = StateManager()

        # Check idempotency
        idempotency_key = WebhookHandler.generate_idempotency_key(
            issue_number, comment_id, trigger_command.raw_command
        )
        if state_manager.check_idempotency(issue_number, idempotency_key):
            logger.info("Duplicate request detected (idempotency), skipping", issue_id=issue_number)
            return

        # Acquire file lock
        lock = state_manager.acquire_lock(issue_number, trigger_command.role)
        if lock is None:
            logger.warning(
                "Could not acquire lock, another workflow running", issue_id=issue_number
            )
            # Could post comment here via MCP
            return

        try:
            # Initialize workflow state
            config = WorkflowConfig(
                require_approval=settings.ORCHESTRA_REQUIRE_APPROVAL,
                sandbox_ttl_days=settings.ORCHESTRA_SANDBOX_TTL_DAYS,
                max_concurrent_jobs=settings.ORCHESTRA_MAX_CONCURRENT_JOBS,
                job_timeout_seconds=settings.ORCHESTRA_JOB_TIMEOUT_SECONDS,
            )

            state = state_manager.init_workflow(
                issue_id=issue_number,
                idempotency_key=idempotency_key,
                config=config,
            )

            # Update state with repo info
            state.metadata.update(
                {
                    "owner": owner,
                    "repo": repo,
                    "delivery_id": delivery_id,
                    "comment_id": comment_id,
                    "comment_author": comment_author,
                    "trigger_command": trigger_command.raw_command,
                }
            )

            # Start the first phase based on trigger command
            state_manager.update_state(issue_number, state)

            # TODO: Execute the role workflow
            # This will be implemented in the workflow executor
            logger.info("Workflow initialized, ready for role execution", issue_id=issue_number)

        except Exception as e:
            logger.exception(
                "Background: Failed to process webhook event",
                error=str(e),
                delivery_id=delivery_id,
                issue_id=issue_number,
            )
        finally:
            # Release lock
            state_manager.release_lock(lock)
            logger.info("Lock released", delivery_id=delivery_id, issue_id=issue_number)

    @staticmethod
    async def _process_approval_command(
        trigger_command: SlashCommand,
        delivery_id: str,
        owner: str,
        repo: str,
        issue_number: int,
        comment_id: int,
        comment_author: str,
    ) -> None:
        """Background task to handle approval/rejection commands.

        Args:
            trigger_command: Parsed slash command (approve/reject).
            delivery_id: Gitea delivery ID.
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.
            comment_id: Comment ID.
            comment_author: Comment author username.
        """
        logger = LoggingConfig.get_logger(__name__)

        logger.info(
            "Processing approval command",
            delivery_id=delivery_id,
            issue_id=issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
            author=comment_author,
        )

        state_manager = StateManager()

        # Get current state
        state = state_manager.get_state(issue_number)
        if not state:
            logger.error("No workflow state found for approval", issue_id=issue_number)
            return

        # Check if workflow is awaiting approval for this role
        if state.status != WorkflowStatus.AWAITING_APPROVAL:
            logger.warning(
                "Workflow not awaiting approval", issue_id=issue_number, status=state.status.value
            )
            # Post comment via MCP
            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=owner,
                    repo=repo,
                    number=issue_number,
                    body=f"⚠️ Cannot {trigger_command.action}: workflow is not awaiting approval (status: {state.status.value})",
                )
            return

        if state.current_role is None or state.current_role != trigger_command.role:
            current_role_str = state.current_role.value if state.current_role else "none"
            logger.warning(
                "Approval for wrong role",
                current=current_role_str,
                requested=trigger_command.role.value,
            )
            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=owner,
                    repo=repo,
                    number=issue_number,
                    body=f"⚠️ Cannot {trigger_command.action}: workflow is awaiting approval for {current_role_str}, not {trigger_command.role.value}",
                )
            return

        if trigger_command.action == "approve":
            # Grant approval and continue workflow
            state.complete_phase(trigger_command.role)
            state_manager.update_state(issue_number, state)

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=owner,
                    repo=repo,
                    number=issue_number,
                    body=f"✅ **{trigger_command.role.value.capitalize()} phase approved**\n\nContinuing workflow...",
                )

            # Resume workflow execution
            from src.orchestra.workflow_executor import WorkflowExecutor

            async def resume() -> None:
                await WorkflowExecutor.run_workflow(
                    issue_number, owner, repo, trigger_command.role, "continue"
                )

            asyncio.create_task(resume())

        elif trigger_command.action == "reject":
            # Reject and fail workflow
            state.status = WorkflowStatus.FAILED
            state.error = f"Phase {trigger_command.role.value} rejected by {comment_author}"
            state_manager.update_state(issue_number, state)

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=owner,
                    repo=repo,
                    number=issue_number,
                    body=f"❌ **{trigger_command.role.value.capitalize()} phase rejected**\n\nWorkflow stopped. Reason: {trigger_command.args or 'No reason provided'}",
                )


@router.post("", status_code=status.HTTP_200_OK)
@router.post("/", status_code=status.HTTP_200_OK)
async def handle_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
    x_gitea_delivery: str | None = Header(None, alias="X-Gitea-Delivery"),
    body: bytes = Depends(WebhookHandler.verify_webhook_signature),
) -> dict[str, str | bool | None]:
    """Handle incoming Gitea webhook.

    Returns 200 OK immediately, processes async in background.
    Only processes `issue_comment` with `created` action.

    Args:
        request: FastAPI request.
        background_tasks: FastAPI background tasks.
        x_gitea_event: X-Gitea-Event header.
        x_gitea_delivery: X-Gitea-Delivery header.
        body: Request body (verified by dependency).

    Returns:
        Status dictionary.
    """
    event_type = x_gitea_event or "unknown"
    delivery_id = x_gitea_delivery or "unknown"

    logger.info(
        "Received webhook",
        event_type=event_type,
        delivery_id=delivery_id,
        body_length=len(body),
    )

    # Parse JSON payload
    try:
        payload_dict = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as e:
        logger.exception("Invalid JSON payload", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from e

    if not isinstance(payload_dict, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Payload must be an object, got {type(payload_dict).__name__}",
        )

    # Only process issue_comment events
    if event_type != "issue_comment":
        logger.info("Ignoring non-issue_comment event", event_type=event_type)
        return {"status": "ignored", "reason": "not_issue_comment"}

    # Validate payload
    try:
        payload = parse_webhook_payload(event_type, payload_dict)
    except (ValidationError, TypeError) as e:
        logger.exception("Payload validation failed", error=str(e), event_type=event_type)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid payload for event {event_type}",
        ) from e

    if not isinstance(payload, IssueCommentPayload):
        logger.info("Payload is not IssueCommentPayload", payload_type=type(payload).__name__)
        return {"status": "ignored", "reason": "not_issue_comment_payload"}

    # Only process 'created' action
    if payload.action != "created":
        logger.info("Ignoring non-created action", action=payload.action)
        return {"status": "ignored", "reason": "not_created_action"}

    # Extract comment info
    comment = payload.comment
    comment_body = comment.body or ""
    comment_id = comment.id
    comment_user = comment.user
    if comment_user:
        if isinstance(comment_user, dict):
            comment_author = comment_user.get("login", "unknown")
        else:
            comment_author = comment_user.login
    else:
        comment_author = "unknown"

    # Check whitelist
    if not WebhookHandler.is_allowed_user(comment_author):
        logger.info("User not in whitelist, ignoring", user=comment_author)
        return {"status": "ignored", "reason": "user_not_allowed"}

    # Anti-loop: skip bot users
    if WebhookHandler.is_bot_user(comment_author):
        logger.info("Ignoring event from bot user", user=comment_author)
        return {"status": "ignored", "reason": "bot_user"}

    # Parse slash command
    trigger_command = parse_slash_command(comment_body)
    if trigger_command is None:
        logger.info("No valid slash command found", comment_body=comment_body[:100])
        return {"status": "ignored", "reason": "no_valid_command"}

    # Extract repo info
    owner: str = ""
    repo: str = ""
    issue_number: int | None = None

    if payload.repository:
        repo_owner = payload.repository.owner
        if repo_owner:
            if isinstance(repo_owner, dict):
                owner = repo_owner.get("login", "")
            elif hasattr(repo_owner, "login"):
                owner = repo_owner.login
            else:
                owner = str(repo_owner)
        repo = payload.repository.name or ""

    if payload.issue:
        issue_number = payload.issue.number

    if not owner or not repo or issue_number is None:
        logger.warning("Missing repo/issue info in payload")
        return {"status": "error", "reason": "missing_repo_info"}

    # Handle global approval/rejection commands
    global_actions = {"approve", "reject", "status", "cancel"}
    if trigger_command.action in global_actions:
        # Queue approval handling instead of normal workflow
        background_tasks.add_task(
            WebhookHandler._process_approval_command,
            trigger_command=trigger_command,
            delivery_id=delivery_id,
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            comment_id=comment_id,
            comment_author=comment_author,
        )
        logger.info(
            "Approval command queued", delivery_id=delivery_id, action=trigger_command.action
        )
        return {
            "status": "accepted",
            "event_type": event_type,
            "delivery_id": delivery_id,
            "trigger": trigger_command.raw_command,
        }

    logger.info(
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
        payload_dict=payload_dict,
        trigger_command=trigger_command,
        delivery_id=delivery_id,
        owner=owner,
        repo=repo,
        issue_number=issue_number,
        comment_id=comment_id,
        comment_author=comment_author,
    )
    logger.info("Webhook queued for background processing", delivery_id=delivery_id)

    return {
        "status": "accepted",
        "event_type": event_type,
        "delivery_id": delivery_id,
        "trigger": trigger_command.raw_command,
    }


@router.get("/test", tags=["webhook"])
@router.get("/test/", tags=["webhook"])
async def test_webhook() -> dict[str, str]:
    """Test endpoint to verify webhook endpoint is reachable.

    Returns:
        Status dictionary.
    """
    return {
        "status": "ok",
        "message": "Webhook endpoint is reachable",
        "service": "gitea-orchestra",
    }
