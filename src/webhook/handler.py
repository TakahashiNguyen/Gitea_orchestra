"""Gitea Webhook Handler.

Handles incoming webhooks from Gitea with HMAC verification.
Accepts both ``X-Gitea-Signature: sha256=<hex>`` and the raw ``<hex>``
format that some Gitea versions send when the secret is set via API.
"""

import asyncio
import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.locks import lock_registry
from src.orchestra.router import get_supervisor
from src.orchestra.webhook_processor import process_webhook_event
from src.webhook.models import (
    IssueCommentPayload,
    PullRequestCommentPayload,
    User,
    parse_webhook_payload,
)

logger = get_logger(__name__)

# Signature preview length for warning logs on mismatch
SIGNATURE_PREVIEW_SHORT = 16

router = APIRouter()


async def verify_webhook_signature(
    request: Request,
    x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
) -> bytes:
    """Verify Gitea webhook HMAC signature.

    Gitea normally sends the signature as ``sha256=<hex_digest>``.
    Some versions send just the raw hex digest without the ``sha256=``
    prefix when the secret is set via API.

    Args:
        request: Incoming request (for the raw body).
        x_gitea_signature: Value of the ``X-Gitea-Signature`` header.

    Returns:
        The raw request body once the signature is verified.

    Raises:
        HTTPException: 401 when the secret is configured but the
            signature header is missing or invalid.
    """
    body = await request.body()

    # No secret configured -> local dev, accept without verification.
    if not settings.GITEA_WEBHOOK_SECRET:
        logger.debug("Webhook secret not configured, skipping verification")
        return body

    if not x_gitea_signature:
        logger.warning("Missing X-Gitea-Signature header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing webhook signature",
        )

    # Gitea's X-Gitea-Signature is a bare lowercase hex digest (no prefix).
    # X-Hub-Signature-256 uses "sha256=" prefix but we prefer X-Gitea-Signature.
    signature = x_gitea_signature.strip()
    if signature.lower().startswith("sha256="):
        signature = signature.split("=", 1)[1]

    # Compute expected HMAC-SHA256
    expected_signature = hmac.new(
        settings.GITEA_WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    # Log only non-sensitive metadata. Never log the expected HMAC or the
    # request body: either would let an attacker derive a valid signature.
    logger.debug(
        "Webhook signature verification",
        body_length=len(body),
        secret_configured=bool(settings.GITEA_WEBHOOK_SECRET),
    )

    # Constant-time comparison
    if not hmac.compare_digest(signature, expected_signature):
        logger.warning(
            "Invalid webhook signature - mismatch",
            received=signature[:SIGNATURE_PREVIEW_SHORT],
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )

    logger.debug("Webhook signature verified successfully")
    return body


def is_bot_user(user_login: str) -> bool:
    """Check if the user is a bot account."""
    bot_indicators = [
        "bot",
        "github-actions",
        "gitlab-bot",
        "dependabot",
        "renovate",
        "ai-orchestra",
        "orchestra-bot",
    ]
    user_lower = user_login.lower()
    return any(indicator in user_lower for indicator in bot_indicators)


def extract_trigger_command(body: str) -> str | None:
    """Extract trigger command from comment body.

    Supports: @mention, /slash commands, and label triggers.
    """
    body = body.strip()

    # Check for @mention triggers
    mention_triggers = [
        "@ai-orchestra",
        "@orchestra",
        "@architect",
        "@coder",
        "@reviewer",
        "@security",
        "@devops",
    ]
    for trigger in mention_triggers:
        if trigger in body:
            return trigger

    # Check for slash commands
    slash_commands = [
        "/orchestra",
        "/propose",
        "/ai propose",
        "/review",
        "/security-scan",
        "/choose",
        "/ask",
        "/refine",
        "/dry-run",
        "/execute",
        "/test",
        "/rollback",
        "/abort",
        "/help",
        "/skill",
        "/architect",
        "/coder",
        "/reviewer",
        "/security",
        "/devops",
        "/hello_world",
        "/hello",
    ]
    for cmd in slash_commands:
        if body.startswith(cmd):
            # Return the full command line (up to newline or end of string)
            end_idx = body.find("\n", len(cmd))
            if end_idx == -1:
                return body.strip()
            return body[:end_idx].strip()

    return None


@dataclass
class _WebhookTaskParams:
    """Parameters for background webhook processing."""

    event_type: str
    payload_dict: dict[str, Any]
    trigger_command: str | None
    delivery_id: str
    lock: asyncio.Lock | None = None
    lock_owner: str | None = None
    lock_repo: str | None = None
    lock_issue: int | None = None


async def _process_webhook_background(params: _WebhookTaskParams) -> None:
    """Background task to process webhook event.

    This runs independently after returning 202 to the client.
    Uses MCP Gitea for repo interactions instead of waiting.
    """
    logger = structlog.get_logger(__name__)

    logger.info(
        "Starting background webhook processing",
        delivery_id=params.delivery_id,
        event_type=params.event_type,
    )

    try:
        payload = parse_webhook_payload(params.event_type, params.payload_dict)
    except ValidationError as e:
        logger.exception(
            "Background: Payload validation failed",
            error=str(e),
            event_type=params.event_type,
            delivery_id=params.delivery_id,
        )
        return

    logger.info(
        "Payload parsed successfully, calling process_webhook_event", delivery_id=params.delivery_id
    )
    try:
        await process_webhook_event(
            event_type=params.event_type,
            payload=payload,
            trigger_command=params.trigger_command,
            delivery_id=params.delivery_id,
        )
        logger.info("Background webhook processing completed", delivery_id=params.delivery_id)
    except Exception as e:
        logger.exception(
            "Background: Failed to process webhook event",
            error=str(e),
            delivery_id=params.delivery_id,
        )
    finally:
        # Release deduplication lock
        if (
            params.lock is not None
            and params.lock_owner
            and params.lock_repo
            and params.lock_issue is not None
        ):
            lock_registry.release(params.lock_owner, params.lock_repo, params.lock_issue)
            logger.info("Lock released", delivery_id=params.delivery_id)


def extract_repo_info(
    payload: IssueCommentPayload | PullRequestCommentPayload,
) -> tuple[str | None, str | None, int | None]:
    """Extract owner, repo, and issue/PR number from a comment payload.

    Returns (owner, repo, issue_number) where missing fields are None.
    """
    owner: str | None = None
    repo: str | None = None
    issue_number: int | None = None

    if not payload.repository:
        return None, None, None
    repo_owner = payload.repository.owner
    owner_val = repo_owner.login if isinstance(repo_owner, User) else str(repo_owner)
    repo_name = payload.repository.name

    if isinstance(payload, IssueCommentPayload):
        owner, repo = owner_val, repo_name
        if payload.issue:
            issue_number = payload.issue.number
    elif isinstance(payload, PullRequestCommentPayload):
        owner, repo = owner_val, repo_name
        if payload.pull_request:
            issue_number = payload.pull_request.number

    return owner, repo, issue_number


# Handle both /webhook and /webhook/ to avoid 307 redirect losing request body
@router.post("", status_code=status.HTTP_202_ACCEPTED)
@router.post("/", status_code=status.HTTP_202_ACCEPTED)
async def handle_webhook(
    _request: Request,
    background_tasks: BackgroundTasks,
    x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
    x_gitea_delivery: str | None = Header(None, alias="X-Gitea-Delivery"),
    x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
    body: bytes = Depends(verify_webhook_signature),
) -> dict[str, str | bool | None]:
    """Handle incoming Gitea webhook.

    Returns 202 Accepted immediately to acknowledge receipt,
    then processes the event asynchronously in background.
    """
    event_type = x_gitea_event or "unknown"
    delivery_id = x_gitea_delivery or "unknown"

    logger.info(
        "Received webhook",
        event_type=event_type,
        delivery_id=delivery_id,
        has_signature=bool(x_gitea_signature),
        body_length=len(body),
        webhook_secret_configured=bool(settings.GITEA_WEBHOOK_SECRET),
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
        # Pydantic's model() accepts a dict; a list or other type will raise TypeError
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Payload must be an object, got {type(payload_dict).__name__}",
        )

    # Parse payload based on event type (validate early)
    try:
        payload = parse_webhook_payload(event_type, payload_dict)
    except (ValidationError, TypeError) as e:
        logger.exception("Payload validation failed", error=str(e), event_type=event_type)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid payload for event {event_type}",
        ) from e

    # Filter out push events - they should not trigger new orchestrations
    # (they are side effects of our own commits)
    if event_type == "push":
        logger.info("Ignoring push event", delivery_id=delivery_id)
        return {"status": "ignored", "reason": "push_event"}

    # Filter out bot events to prevent infinite loops
    sender = payload.sender
    if sender and sender.login and is_bot_user(sender.login):
        logger.info("Ignoring event from bot user", user=sender.login)
        return {"status": "ignored", "reason": "bot_user"}

    # Check for trigger commands in comments
    trigger_command: str | None = None
    owner: str | None = None
    repo: str | None = None
    issue_number: int | None = None
    if isinstance(payload, IssueCommentPayload | PullRequestCommentPayload):
        trigger_command = extract_trigger_command(payload.comment.body)
        if not trigger_command:
            logger.info("No trigger command found in comment", comment_id=payload.comment.id)
            return {"status": "ignored", "reason": "no_trigger"}

        # Extract lock key (owner, repo, issue_number) from payload
        owner, repo, issue_number = extract_repo_info(payload)

    # Human selection commands (/choose, /execute, /dry-run, /abort, /refine) resume an
    # existing orchestration, so they bypass the lock but still go through the background
    # task: process_webhook_event -> _handle_resume_command -> graph.ainvoke.
    selection_commands = ["/choose", "/execute", "/dry-run", "/abort", "/refine"]
    is_selection_command = trigger_command is not None and any(
        trigger_command.startswith(cmd) for cmd in selection_commands
    )

    # Try to acquire deduplication lock for NEW orchestrations only
    lock = None
    if not is_selection_command and owner and repo and issue_number is not None:
        lock = await lock_registry.acquire(owner, repo, issue_number)
        if lock is None:
            logger.warning(
                "Orchestra lock held, rejecting duplicate",
                owner=owner,
                repo=repo,
                issue=issue_number,
            )
            # Post friendly comment (fire-and-forget)
            asyncio.create_task(_safe_post_locked_comment(owner, repo, issue_number))  # noqa: RUF006
            return {"status": "rejected", "reason": "orchestra_running"}

    # Queue background processing - returns 202 immediately
    task_params = _WebhookTaskParams(
        event_type=event_type,
        payload_dict=payload_dict,
        trigger_command=trigger_command,
        delivery_id=delivery_id,
        lock=lock,
        lock_owner=owner,
        lock_repo=repo,
        lock_issue=issue_number,
    )
    background_tasks.add_task(_process_webhook_background, task_params)
    logger.info("Webhook queued for background processing", delivery_id=delivery_id)

    # New orchestrations are processed by the background task queued above;
    # do not also run process_webhook_event inline or the graph runs twice.
    return {
        "status": "accepted",
        "event_type": event_type,
        "delivery_id": delivery_id,
        "trigger": trigger_command,
    }


async def _safe_post_locked_comment(owner: str, repo: str, issue_number: int) -> None:
    """Post a lock-held comment, logging and swallowing any failure.

    Used as a fire-and-forget background task, so exceptions are logged
    instead of silently vanishing or crashing the event loop.
    """
    try:
        await _post_locked_comment(owner, repo, issue_number)
    except Exception as e:
        logger.warning("Failed to post lock comment (background)", error=str(e))


async def _post_locked_comment(owner: str, repo: str, issue_number: int) -> None:
    """Post a comment indicating orchestra is already running.

    Best-effort: logs error but doesn't raise.
    """
    try:
        supervisor = get_supervisor()
        async with supervisor.gitea_client as client:
            await client.create_issue_comment(
                owner=owner,
                repo=repo,
                issue_number=issue_number,
                body=(
                    "⏳ Orchestra đang chạy trên issue/PR này. "
                    "Vui lòng đợi hoàn tất hoặc thử lại sau."
                ),
            )
    except Exception as e:
        logger.warning("Failed to post lock comment", error=str(e))


# Handle both /webhook/test and /webhook/test/ to avoid 307 redirect
@router.get("/test", tags=["webhook"])
@router.get("/test/", tags=["webhook"])
async def test_webhook() -> dict[str, str]:
    """Test endpoint to verify webhook endpoint is reachable."""
    return {
        "status": "ok",
        "message": "Webhook endpoint is reachable",
        "service": "ai-orchestra-runner",
    }
