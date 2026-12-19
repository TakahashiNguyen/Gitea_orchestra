"""Gitea Webhook Handler for Orchestra.

Handles incoming webhooks from Gitea with HMAC verification, whitelist,
anti-loop, idempotency, and file-based locking.
Only processes `issue_comment` events with `created` action.
Also exposes a Claude hook endpoint for testing Gitea -> AI interaction.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import shutil
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import LoggingConfig
from src.orchestra.models.claude_code import ClaudeSDKError, run_claude_cli
from src.orchestra.state.new_models.slash_command import SlashCommand, parse_slash_command
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import WorkflowConfig, WorkflowStatus
from src.orchestra.workflow_executor import WorkflowExecutor
from src.webhook.models.parser import WebhookPayloadParser
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload
from src.webhook.models.payloads.issues_payload import IssuesPayload
from src.webhook.models.payloads.pull_request_comment_payload import PullRequestCommentPayload
from src.webhook.models.payloads.pull_request_payload import PullRequestPayload

logger = LoggingConfig.get_logger(__name__)

if TYPE_CHECKING:
    from structlog.stdlib import BoundLogger

    from src.webhook.models.core.comment import Comment
    from src.webhook.models.types import AnyPayload

# Main webhook router
webhook_router = APIRouter()

# Claude hook router (separate for /claude-webhook prefix)
claude_hook_router = APIRouter()

# Service names
_SERVICE_NAME_WEBHOOK: str = "gitea-orchestra"
_SERVICE_NAME_CLAUDE_HOOK: str = "ai-orchestra-runner"


@dataclass
class WebhookContext:
    """Context data for webhook processing."""

    delivery_id: str
    owner: str
    repo: str
    issue_number: int
    comment_id: int
    comment_author: str


# Replace parse_webhook_payload calls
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
        _payload_dict: dict[str, Any],
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to process webhook event.

        Runs the sequential role workflow.

        Args:
            event_type: Gitea event type.
            payload_dict: Raw webhook payload.
            trigger_command: Parsed slash command.
            context: Webhook processing context.
        """
        logger = LoggingConfig.get_logger(__name__)

        logger.info(
            "Starting background webhook processing",
            delivery_id=context.delivery_id,
            event_type=event_type,
            issue_id=context.issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
        )

        # Initialize state manager
        state_manager = StateManager()

        # Check idempotency
        idempotency_key = WebhookHandler.generate_idempotency_key(
            context.issue_number, context.comment_id, trigger_command.raw_command
        )
        if state_manager.check_idempotency(context.issue_number, idempotency_key):
            logger.info(
                "Duplicate request detected (idempotency), skipping",
                issue_id=context.issue_number,
            )
            return

        # Acquire file lock
        lock = state_manager.acquire_lock(context.issue_number, trigger_command.role)
        if lock is None:
            logger.warning(
                "Could not acquire lock, another workflow running", issue_id=context.issue_number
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
                issue_id=context.issue_number,
                idempotency_key=idempotency_key,
                config=config,
            )

            # Update state with repo info
            state.metadata.update(
                {
                    "owner": context.owner,
                    "repo": context.repo,
                    "delivery_id": context.delivery_id,
                    "comment_id": context.comment_id,
                    "comment_author": context.comment_author,
                    "trigger_command": trigger_command.raw_command,
                }
            )

            # Start the first phase based on trigger command
            state_manager.update_state(context.issue_number, state)

            # Execute the role workflow
            async def run_workflow() -> None:
                await WorkflowExecutor.run_workflow(
                    context.issue_number,
                    context.owner,
                    context.repo,
                    trigger_command.role,
                    trigger_command.action,
                )

            task = asyncio.create_task(run_workflow())
            _ = task  # Store reference to prevent task being garbage collected

            logger.info(
                "Workflow execution started",
                issue_id=context.issue_number,
            )

        except Exception as e:
            logger.exception(
                "Background: Failed to process webhook event",
                error=str(e),
                delivery_id=context.delivery_id,
                issue_id=context.issue_number,
            )
        finally:
            # Release lock
            state_manager.release_lock(lock)
            logger.info(
                "Lock released",
                delivery_id=context.delivery_id,
                issue_id=context.issue_number,
            )

    @staticmethod
    async def _process_approval_command(
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Background task to handle approval/rejection commands.

        Args:
            trigger_command: Parsed slash command (approve/reject).
            context: Webhook processing context.
        """
        logger = LoggingConfig.get_logger(__name__)

        logger.info(
            "Processing approval command",
            delivery_id=context.delivery_id,
            issue_id=context.issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
            author=context.comment_author,
        )

        state_manager = StateManager()

        # Get current state
        state = state_manager.get_state(context.issue_number)
        if not state:
            logger.error("No workflow state found for approval", issue_id=context.issue_number)
            return

        # Check if workflow is awaiting approval for this role
        if state.status != WorkflowStatus.AWAITING_APPROVAL:
            logger.warning(
                "Workflow not awaiting approval",
                issue_id=context.issue_number,
                status=state.status.value,
            )
            # Post comment via MCP
            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"⚠️ Cannot {trigger_command.action}: workflow is not awaiting "
                        f"approval (status: {state.status.value})"
                    ),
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
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"⚠️ Cannot {trigger_command.action}: workflow is awaiting "
                        f"approval for {current_role_str}, not {trigger_command.role.value}"
                    ),
                )
            return

        if trigger_command.action == "approve":
            # Grant approval and continue workflow
            state.complete_phase(trigger_command.role)
            state_manager.update_state(context.issue_number, state)

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"✅ **{trigger_command.role.value.capitalize()} phase approved**\n\n"
                        f"Continuing workflow..."
                    ),
                )

            # Resume workflow execution
            async def resume() -> None:
                await WorkflowExecutor.run_workflow(
                    context.issue_number,
                    context.owner,
                    context.repo,
                    trigger_command.role,
                    "continue",
                )

            task = asyncio.create_task(resume())
            _ = task  # Store reference to prevent task being garbage collected

        elif trigger_command.action == "reject":
            # Reject and fail workflow
            state.status = WorkflowStatus.FAILED
            state.error = f"Phase {trigger_command.role.value} rejected by {context.comment_author}"
            state_manager.update_state(context.issue_number, state)

            async with GiteaMCPClient().connect() as mcp_client:
                await mcp_client.comment_issue(
                    owner=context.owner,
                    repo=context.repo,
                    number=context.issue_number,
                    body=(
                        f"❌ **{trigger_command.role.value.capitalize()} phase rejected**\n\n"
                        f"Workflow stopped. Reason: {trigger_command.args or 'No reason provided'}"
                    ),
                )


# ---- Webhook endpoints (prefix /webhook) ----


def _extract_comment_author(comment: Comment) -> str:
    """Extract author login from a comment object."""
    comment_user = comment.user
    if comment_user:
        if isinstance(comment_user, dict):
            return str(comment_user.get("login", "unknown"))
        return str(comment_user.login)
    return "unknown"


def _extract_repo_info(payload: IssueCommentPayload) -> tuple[str, str, int | None]:
    """Extract owner, repo, and issue number from payload."""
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
    return owner, repo, issue_number


# Global actions that trigger approval handling
_GLOBAL_ACTIONS: frozenset[str] = frozenset({"approve", "reject", "status", "cancel"})


def _parse_and_validate_payload(
    event_type: str, body: bytes, logger: BoundLogger
) -> tuple[dict[str, Any], IssueCommentPayload] | None:
    """Parse JSON payload and validate it is an IssueCommentPayload.

    Returns (payload_dict, payload) on success, or None if parsing/validation failed
    (an HTTPException is raised) or the payload type/action is wrong.
    """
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
        return None

    if payload.action != "created":
        logger.info("Ignoring non-created action", action=payload.action)
        return None

    return payload_dict, payload


@webhook_router.post("", status_code=status.HTTP_200_OK)
@webhook_router.post("/", status_code=status.HTTP_200_OK)
async def handle_webhook(
    _request: Request,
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

    logger = LoggingConfig.get_logger(__name__)

    logger.info(
        "Received webhook",
        event_type=event_type,
        delivery_id=delivery_id,
        body_length=len(body),
    )

    # Only process issue_comment events
    if event_type != "issue_comment":
        logger.info("Ignoring non-issue_comment event", event_type=event_type)
        return {"status": "ignored", "reason": "not_issue_comment"}

    # Parse and validate payload
    parsed = _parse_and_validate_payload(event_type, body, logger)
    if parsed is None:
        # Log already done inside _parse_and_validate_payload for non-created / wrong type
        return {"status": "ignored", "reason": "not_issue_comment_payload"}

    payload_dict, payload = parsed

    # Extract comment info
    comment = payload.comment
    comment_body = comment.body or ""
    comment_id = comment.id
    comment_author = _extract_comment_author(comment)

    # Check whitelist and anti-loop
    is_allowed = WebhookHandler.is_allowed_user(comment_author)
    is_bot = WebhookHandler.is_bot_user(comment_author)
    if not is_allowed or is_bot:
        reason = "bot_user" if is_bot else "user_not_allowed"
        logger.info("User not allowed or is bot, ignoring", user=comment_author, reason=reason)
        return {"status": "ignored", "reason": reason}

    # Parse slash command
    trigger_command = parse_slash_command(comment_body)
    if trigger_command is None:
        logger.info("No valid slash command found", comment_body=comment_body[:100])
        return {"status": "ignored", "reason": "no_valid_command"}

    # Extract repo info
    owner, repo, issue_number = _extract_repo_info(payload)

    if not owner or not repo or issue_number is None:
        logger.warning("Missing repo/issue info in payload")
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
        logger.info(
            "Approval command queued", delivery_id=delivery_id, action=trigger_command.action
        )
    else:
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
            _payload_dict=payload_dict,
            trigger_command=trigger_command,
            context=context,
        )
        logger.info("Webhook queued for background processing", delivery_id=delivery_id)

    return _accepted_response(event_type, delivery_id, trigger_command)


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


@webhook_router.get("/test", tags=["webhook"])
@webhook_router.get("/test/", tags=["webhook"])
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


# ---- Claude Hook endpoints (prefix /claude-webhook) ----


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


@claude_hook_router.post("/simulate", status_code=status.HTTP_200_OK, tags=["claude-webhook"])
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
        payload = parse_webhook_payload(event_type, payload_dict)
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


@claude_hook_router.get("/test", tags=["claude-webhook"])
async def test_claude_hook() -> dict[str, str | bool]:
    """Test endpoint to verify the hook is reachable and the CLI is installed."""
    return {
        "status": "ok",
        "message": "Claude hook endpoint is reachable",
        "service": _SERVICE_NAME_CLAUDE_HOOK,
        "claude_cli_available": shutil.which("claude") is not None,
    }
