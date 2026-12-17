"""Gitea Webhook Handler.

Handles incoming webhooks from Gitea with HMAC verification.
Accepts both ``X-Gitea-Signature: sha256=<hex>`` and the raw ``<hex>``
format that some Gitea versions send when the secret is set via API.
"""

import asyncio
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.locks import lock_registry
from src.orchestra.router import HumanSelectionRequest, get_supervisor, resume_human_selection
from src.orchestra.webhook_processor import process_webhook_event
from src.webhook.models import (
    AnyPayload,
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


def _parse_selection_command(command: str) -> dict[str, Any] | None:
    """Parse a human selection command.

    Supports:
    - /choose <n>           -> select proposal n (1-based, as displayed to user)
    - /choose <n> dry-run   -> select proposal n with dry-run
    - /choose <n> execute   -> select proposal n with execute
    - /choose <n> dryrun    -> select proposal n with dry-run (no hyphen alias)
    - /execute <n>          -> execute proposal n
    - /execute <n> dry-run  -> execute proposal n with dry-run
    - /execute <n> dryrun   -> execute proposal n with dry-run (no hyphen alias)
    - /dry-run <n>          -> dry-run proposal n
    - /dry-run <n> dryrun   -> dry-run proposal n (redundant but accepted)
    - /abort                -> abort orchestration
    - /refine <text>        -> refine with feedback
    """
    stripped = command.strip()
    # Use lowercase only for command matching, preserve original case for feedback
    command_lower = stripped.lower()
    result: dict[str, Any] | None = None

    # /abort - exact match only (no trailing text except whitespace)
    if re.match(r"^/abort\s*$", command_lower, re.IGNORECASE):
        result = {"action": "abort", "index": None, "dry_run": False}

    # /refine <text> - no index, has feedback (preserve original case in feedback)
    elif re.match(r"^/refine(\s+.*)?$", command_lower, re.IGNORECASE):
        parts = stripped.split(" ", 1)
        feedback = parts[1] if len(parts) > 1 else ""
        result = {"action": "refine", "index": None, "dry_run": False, "feedback": feedback}

    # /choose <n> [dry-run|execute|dryrun]
    match = re.match(r"^/choose\s+(\d+)(?:\s+(dry-run|execute|dryrun))?$", command)
    if match and result is None:
        index = int(match.group(1)) - 1  # UI is 1-based; graph is 0-based
        if index < 0:
            return None
        option = match.group(2) or "execute"
        result = {"action": "choose", "index": index, "dry_run": option in ("dry-run", "dryrun")}

    # /execute <n> [dry-run|dryrun]
    match = re.match(r"^/execute\s+(\d+)(?:\s+(dry-run|dryrun))?$", command)
    if match and result is None:
        index = int(match.group(1)) - 1  # UI is 1-based; graph is 0-based
        if index < 0:
            return None
        option = match.group(2)
        result = {"action": "execute", "index": index, "dry_run": option in ("dry-run", "dryrun")}

    # /dry-run <n> - convert 1-based user input to 0-based internal
    match = re.match(r"^/dry-run\s+(\d+)$", command, re.IGNORECASE)
    if match and result is None:
        index = int(match.group(1)) - 1  # UI is 1-based; graph is 0-based
        if index < 0:
            return None
        result = {"action": "dry-run", "index": index, "dry_run": True}

    return result


def _get_state_identifier(payload: AnyPayload) -> str | None:
    """Build the "owner/repo/type/number" identifier the resume endpoint expects.

    Returns None when the payload has no issue/PR reference.
    """
    owner, repo, number = (
        extract_repo_info(payload)
        if isinstance(payload, IssueCommentPayload | PullRequestCommentPayload)
        else (None, None, None)
    )
    if not owner or not repo or number is None:
        return None
    ref_type = "pr" if isinstance(payload, PullRequestCommentPayload) else "issue"
    return f"{owner}/{repo}/{ref_type}/{number}"


async def _resume_orchestration(
    _delivery_id: str,
    selection: dict[str, Any],
    payload: AnyPayload,
) -> dict[str, str | bool | None]:
    """Resume orchestration with human selection.

    Uses the payload to derive the state identifier the resume endpoint expects
    ("owner/repo/type/number") instead of the ephemeral webhook delivery_id.
    """
    identifier = _get_state_identifier(payload)
    if identifier is None:
        return {
            "status": "error",
            "delivery_id": None,
            "trigger": selection["action"],
            "note": "Cannot resume: payload has no issue/PR reference",
        }

    try:
        request = HumanSelectionRequest(
            delivery_id=identifier,
            action=selection["action"],
            index=selection.get("index"),
            dry_run=selection.get("dry_run", False),
        )
        if selection.get("feedback"):
            request.feedback = selection["feedback"]
        result = await resume_human_selection(request)
        return {
            "status": "accepted",
            "delivery_id": identifier,
            "trigger": selection["action"],
            "note": f"Orchestration resumed: {result}",
        }
    except HTTPException as e:
        # Log but don't re-raise - return 202 with error info to avoid Gitea retry storms
        logger.warning("HTTP error resuming orchestration", error=str(e), status_code=e.status_code)
        return {
            "status": "error",
            "delivery_id": identifier,
            "trigger": selection.get("action", "unknown"),
            "note": f"Failed to resume: {e.detail}",
        }
    except Exception as e:
        logger.exception("Failed to resume orchestration", error=str(e))
        return {
            "status": "error",
            "delivery_id": identifier,
            "trigger": selection["action"],
            "note": f"Failed to resume: {e}",
        }


async def _handle_selection_command(
    trigger_command: str,
    payload: AnyPayload,
    delivery_id: str,
    event_type: str,
) -> dict[str, str | bool | None] | None:
    """Handle human selection commands (/choose, /execute, /dry-run, /abort, /refine).

    Returns a response dict if the command was handled, None otherwise.
    """
    if trigger_command is None:
        return None
    # Check if it's a selection command
    selection_commands = ["/choose", "/execute", "/dry-run", "/abort", "/refine"]
    if not any(trigger_command.startswith(cmd) for cmd in selection_commands):
        return None

    # Parse the selection command and resume the orchestration
    selection = _parse_selection_command(trigger_command)
    if not selection:
        logger.info(
            "Human selection command received but could not parse",
            trigger=trigger_command,
            delivery_id=delivery_id,
        )
        return {
            "status": "accepted",
            "event_type": event_type,
            "delivery_id": delivery_id,
            "trigger": trigger_command,
            "note": "Selection command parsed but failed to resume",
        }

    # Call the resume endpoint to continue the LangGraph execution
    # Pass payload to derive stable thread_id from issue/PR number
    return await _resume_orchestration(delivery_id, selection, payload)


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

    # Parse payload based on event type (validate early)
    try:
        payload = parse_webhook_payload(event_type, payload_dict)
    except ValidationError as e:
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

    # Handle human selection commands FIRST - these should bypass the lock
    # because they are resuming an existing orchestration, not starting a new one.
    selection_commands = ["/choose", "/execute", "/dry-run", "/abort", "/refine"]
    is_selection_command = trigger_command is not None and any(
        trigger_command.startswith(cmd) for cmd in selection_commands
    )

    if is_selection_command:
        # Human selection commands don't need the lock - they resume existing orchestrations
        assert trigger_command is not None  # Type narrowing for mypy
        result = await _handle_selection_command(trigger_command, payload, delivery_id, event_type)
        if result is not None:
            return result
        # If selection command couldn't be handled, fall through to normal processing

    # Try to acquire deduplication lock for NEW orchestrations only
    lock = None
    if owner and repo and issue_number is not None:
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
