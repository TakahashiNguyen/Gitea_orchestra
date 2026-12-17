"""Gitea Webhook Handler.

Handles incoming webhooks from Gitea with HMAC verification.
"""

import hashlib
import hmac
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.router import HumanSelectionRequest, resume_human_selection
from src.orchestra.webhook_processor import process_webhook_event
from src.webhook.models import (
    AnyPayload,
    IssueCommentPayload,
    PullRequestCommentPayload,
    parse_webhook_payload,
)

logger = get_logger(__name__)

router = APIRouter()

# The only signature algorithm Gitea supports.
_SIGNATURE_ALGORITHM: str = "sha256"


async def verify_webhook_signature(
    request: Request,
    x_gitea_signature: str | None = Header(None, alias="X-Gitea-Signature"),
) -> bytes:
    """Verify Gitea webhook HMAC signature.

    Gitea sends the signature in the X-Gitea-Signature header as:
    sha256=<hex_digest>
    """
    body = await request.body()

    if not settings.GITEA_WEBHOOK_SECRET:
        logger.warning("Webhook secret not configured, skipping verification")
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

    # Compute expected signature
    expected_signature = hmac.new(
        settings.GITEA_WEBHOOK_SECRET.encode(),
        body,
        hashlib.sha256,
    ).hexdigest()

    # Compare signatures (constant time comparison)
    if not hmac.compare_digest(signature, expected_signature):
        logger.warning("Invalid webhook signature")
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
    ]
    for cmd in slash_commands:
        if body.startswith(cmd):
            # Return the full command line (up to newline or end of string)
            end_idx = body.find("\n", len(cmd))
            if end_idx == -1:
                return body.strip()
            return body[:end_idx].strip()

    return None


def _parse_selection_command(command: str) -> dict[str, Any] | None:
    """Parse a human selection command.

    Supports:
    - /choose <n>           -> select proposal n (1-based, as displayed to user)
    - /choose <n> dry-run   -> select proposal n with dry-run
    - /choose <n> execute   -> select proposal n with execute
    - /execute <n>          -> execute proposal n
    - /dry-run <n>          -> dry-run proposal n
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

    # /choose <n> [dry-run|execute] - convert 1-based user input to 0-based internal
    match = re.match(r"^/choose\s+(\d+)(?:\s+(dry-run|execute))?$", command, re.IGNORECASE)
    if match and result is None:
        index = int(match.group(1)) - 1  # Convert 1-based to 0-based
        if index < 0:
            return None  # Invalid: /choose 0 would select last proposal
        option = match.group(2) or "execute"
        result = {"action": "choose", "index": index, "dry_run": option == "dry-run"}

    # /execute <n> - convert 1-based user input to 0-based internal
    match = re.match(r"^/execute\s+(\d+)$", command, re.IGNORECASE)
    if match and result is None:
        index = int(match.group(1)) - 1  # Convert 1-based to 0-based
        if index < 0:
            return None
        result = {"action": "execute", "index": index, "dry_run": False}

    # /dry-run <n> - convert 1-based user input to 0-based internal
    match = re.match(r"^/dry-run\s+(\d+)$", command, re.IGNORECASE)
    if match and result is None:
        index = int(match.group(1)) - 1  # Convert 1-based to 0-based
        if index < 0:
            return None
        result = {"action": "dry-run", "index": index, "dry_run": True}

    return result


async def _resume_orchestration(
    _delivery_id: str,
    selection: dict[str, Any],
    payload: AnyPayload,
) -> dict[str, str | None]:
    """Resume orchestration with human selection.

    Uses the payload to derive a stable thread_id (issue/PR number)
    instead of the delivery_id which changes per webhook.

    Always returns 202 Accepted to avoid Gitea retry storms.
    Errors are logged and included in the response body.
    """
    from src.orchestra.webhook_processor import _get_thread_id  # noqa: PLC0415

    thread_id = _get_thread_id(payload)

    try:
        request = HumanSelectionRequest(
            delivery_id=thread_id,  # Use thread_id as delivery_id for the endpoint
            action=selection["action"],
            index=selection.get("index"),
            dry_run=selection.get("dry_run", False),
        )
        if selection.get("feedback"):
            request.feedback = selection["feedback"]
        result = await resume_human_selection(request)
        return {
            "status": "accepted",
            "delivery_id": thread_id,
            "trigger": selection["action"],
            "note": f"Orchestration resumed: {result}",
        }
    except HTTPException as e:
        # Log but don't re-raise - return 202 with error info to avoid Gitea retry storms
        logger.warning("HTTP error resuming orchestration", error=str(e), status_code=e.status_code)
        return {
            "status": "error",
            "delivery_id": thread_id,
            "trigger": selection.get("action", "unknown"),
            "note": f"Failed to resume: {e.detail}",
        }
    except Exception as e:
        logger.exception("Failed to resume orchestration", error=str(e))
        return {
            "status": "error",
            "delivery_id": thread_id,
            "trigger": selection.get("action", "unknown"),
            "note": f"Failed to resume: {e}",
        }


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def handle_webhook(
    _request: Request,
    x_gitea_event: str | None = Header(None, alias="X-Gitea-Event"),
    x_gitea_delivery: str | None = Header(None, alias="X-Gitea-Delivery"),
    body: bytes = Depends(verify_webhook_signature),
) -> dict[str, str | None]:
    """Handle incoming Gitea webhook.

    Returns 202 Accepted immediately to acknowledge receipt,
    then processes the event asynchronously.
    """
    event_type = x_gitea_event or "unknown"
    delivery_id = x_gitea_delivery or "unknown"

    logger.info(
        "Received webhook",
        event_type=event_type,
        delivery_id=delivery_id,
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

    # Parse payload based on event type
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
    if isinstance(payload, IssueCommentPayload | PullRequestCommentPayload):
        trigger_command = extract_trigger_command(payload.comment.body)
        if not trigger_command:
            logger.info("No trigger command found in comment", comment_id=payload.comment.id)
            return {"status": "ignored", "reason": "no_trigger"}

    # Check for human selection commands (/choose, /execute, /dry-run, /abort, /refine)
    # These should resume an existing orchestration, not start a new one
    selection_commands = ["/choose", "/execute", "/dry-run", "/abort", "/refine"]
    if trigger_command is not None and any(
        trigger_command.startswith(cmd) for cmd in selection_commands
    ):
        # Parse the selection command and resume the orchestration
        selection = _parse_selection_command(trigger_command)
        if selection:
            # Call the resume endpoint to continue the LangGraph execution
            # Resume the graph execution with the human selection
            # Pass payload to derive stable thread_id from issue/PR number
            result = await _resume_orchestration(delivery_id, selection, payload)
            return result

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

    # Process the webhook event asynchronously
    # In production, this would be queued to a background worker
    try:
        await process_webhook_event(
            event_type=event_type,
            payload=payload,
            trigger_command=trigger_command,
            delivery_id=delivery_id,
        )
    except Exception as e:
        logger.exception("Failed to process webhook event", error=str(e))
        # Don't raise - we already returned 202
        # In production, this would go to a dead letter queue

    return {
        "status": "accepted",
        "event_type": event_type,
        "delivery_id": delivery_id,
        "trigger": trigger_command,
    }


@router.get("/test", tags=["webhook"])
async def test_webhook() -> dict[str, str]:
    """Test endpoint to verify webhook endpoint is reachable."""
    return {
        "status": "ok",
        "message": "Webhook endpoint is reachable",
        "service": "ai-orchestra-runner",
    }
