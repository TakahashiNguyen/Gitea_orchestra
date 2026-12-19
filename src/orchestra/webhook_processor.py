"""Webhook Processor.

Processes webhook events through the multi-agent supervisor.
This module breaks the circular import between webhook.handler and orchestra.router.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

    from src.orchestra.router.supervisor import MultiAgentSupervisor
    from src.orchestra.state.serialization import MinimalOrchestraState
    from src.webhook.models.types import AnyPayload

from src.observability.logging import get_logger
from src.orchestra.state.serializer import StateSerializer
from src.webhook.models.core.user import User

# Minimum parts for /choose command (command + index)
_MIN_CHOOSE_PARTS = 2


def _extract_owner_login(owner: User | str | dict[str, Any] | None) -> str:
    """Extract login from repository owner which can be User, string, or dict.

    Args:
        owner: Repository owner from payload (User object, login string, or dict).

    Returns:
        Owner login string, or empty string if not found.
    """
    if owner is None:
        return ""
    if isinstance(owner, str):
        return owner
    if isinstance(owner, dict):
        login = owner.get("login")
        if not login:
            # Try alternative keys that Gitea might use
            login = owner.get("username") or owner.get("name")
        return login or ""
    # Assume User object with login attribute
    return getattr(owner, "login", "") or ""


async def _find_state_from_comments(
    supervisor: MultiAgentSupervisor,
    event_type: str,
    payload: AnyPayload,
) -> MinimalOrchestraState | None:
    """Find and decode orchestra state from Gitea issue/PR comments.

    Args:
        supervisor: MultiAgentSupervisor instance.
        event_type: Type of webhook event.
        payload: Webhook payload object.

    Returns:
        MinimalOrchestraState if found and valid, None otherwise.
    """
    # Extract issue/PR info from payload
    issue_type = None
    issue_number = None
    owner = None
    repo = None

    if event_type in ["issue_comment", "issues"] and hasattr(payload, "issue") and payload.issue:
        issue_type = "issue"
        issue_number = payload.issue.number
        if hasattr(payload, "repository") and payload.repository:
            owner = _extract_owner_login(payload.repository.owner)
            repo = payload.repository.name
    elif (
        event_type in ["pull_request_comment", "pull_request"]
        and hasattr(payload, "pull_request")
        and payload.pull_request
    ):
        issue_type = "pull_request"
        issue_number = payload.pull_request.number
        if hasattr(payload, "repository") and payload.repository:
            owner = _extract_owner_login(payload.repository.owner)
            repo = payload.repository.name

    if not issue_type or not issue_number or not owner or not repo:
        return None

    try:
        # Fetch comments from Gitea
        async with supervisor.gitea_client as client:
            # Gitea uses the same endpoint for issue and PR comments
            comments = await client.list_issue_comments(owner, repo, issue_number)

        # Search for ORCHESTRA_STATE marker in comments (newest first)
        for comment in reversed(comments):
            body = comment.body if hasattr(comment, "body") else str(comment)
            encoded = StateSerializer.extract_state_marker(body)
            if encoded:
                state = StateSerializer.decode_state_from_comment(encoded)
                if state:
                    return state

    except Exception as e:
        # Log but don't fail - fall through to None
        logger = structlog.get_logger(__name__)
        logger.warning("Failed to fetch state from comments", error=str(e))

    return None


async def _handle_resume_command(
    supervisor: MultiAgentSupervisor,
    event_type: str,
    payload: AnyPayload,
    trigger_command: str,
    delivery_id: str,
) -> None:
    """Handle resume commands (/choose, /refine, /abort) from existing orchestration."""
    logger = structlog.get_logger(__name__)
    logger.info("Handling resume command", delivery_id=delivery_id, trigger=trigger_command)
    existing_state = await _find_state_from_comments(supervisor, event_type, payload)
    if not existing_state:
        logger.info(
            "No existing orchestration found in comments for resume command",
            trigger=trigger_command,
        )
        return

    logger.info(
        "Resuming existing orchestration from comment state",
        original_delivery_id=existing_state.delivery_id,
        new_delivery_id=delivery_id,
        trigger=trigger_command,
    )

    # Build initial state from saved state
    initial_state = existing_state.to_orchestra_state()
    initial_state.payload = payload
    initial_state.delivery_id = delivery_id  # Use new delivery_id for tracking
    # Update critical fields from new payload/event to handle cross-event resumes
    initial_state.event_type = event_type
    initial_state.trigger_command = trigger_command

    # Apply human selection based on command
    if trigger_command.startswith(("/choose", "/execute", "/dry-run")):
        parts = trigger_command.split()
        if len(parts) < _MIN_CHOOSE_PARTS:
            logger.warning("Invalid selection command format", command=trigger_command)
            return
        try:
            # Proposals are displayed 1-based ("Proposal 1"), but the
            # graph uses 0-based indexes (auto-select uses index 0).
            proposal_index = int(parts[1]) - 1
            if proposal_index < 0:
                logger.warning("Invalid selection index (must be >= 1)", command=trigger_command)
                return
            dry_run = (
                trigger_command.startswith("/dry-run") or "dry-run" in parts or "dryrun" in parts
            )
            # Determine action based on command prefix
            if trigger_command.startswith("/choose"):
                action = "choose"
            elif trigger_command.startswith("/execute"):
                action = "execute"
            else:  # /dry-run
                action = "dry-run"
            initial_state.human_selection = {
                "action": action,
                "index": proposal_index,
                "dry_run": dry_run,
            }
            initial_state.status = "executing"
        except ValueError:
            logger.warning("Invalid selection command format", command=trigger_command)
            return
    elif trigger_command.startswith("/refine"):
        # Extract feedback from command (everything after /refine)
        feedback = trigger_command[len("/refine") :].strip()
        initial_state.human_selection = {
            "action": "refine",
            "feedback": feedback,
        }
        initial_state.status = "refining"
    elif trigger_command.startswith("/abort"):
        initial_state.human_selection = {
            "action": "abort",
        }
        initial_state.status = "aborted"

    action = "unknown"
    if initial_state.human_selection:
        action = initial_state.human_selection.get("action", "unknown")
    logger.info(
        "Human selection applied to restored state",
        delivery_id=delivery_id,
        action=action,
    )

    # Run graph from restored state - it routes to correct node based on human_selection
    final_state = await supervisor._graph.ainvoke(initial_state)
    logger.info(
        "Graph completed from restored state",
        delivery_id=delivery_id,
        final_status=final_state.get("status")
        if isinstance(final_state, dict)
        else getattr(final_state, "status", "unknown"),
    )


async def process_webhook_event(
    event_type: str,
    payload: AnyPayload,
    trigger_command: str | None,
    delivery_id: str,
) -> None:
    """Process a webhook event through the multi-agent supervisor.

    This is the main entry point called from the webhook handler.

    Args:
        event_type: Type of webhook event (e.g., "issue_comment", "pull_request").
        payload: Webhook payload object.
        trigger_command: Trigger command extracted from comment.
        delivery_id: Unique delivery identifier for tracking.
    """
    # Import here to avoid circular import
    from src.orchestra.router.supervisor import get_supervisor  # noqa: PLC0415  # circular import avoidance
    from src.orchestra.state.orchestra_state import OrchestraState  # noqa: PLC0415  # circular import avoidance

    supervisor = get_supervisor()
    logger = get_logger(__name__)

    # Only explicit trigger commands start an orchestration. Events without a
    # trigger (e.g. the "issues" webhook fired when an issue is created) must
    # not run the graph - otherwise two orchestrations race on the same issue
    # (one from the issue-created event, one from the "/orchestra" comment).
    if not trigger_command:
        logger.info(
            "No trigger command - skipping orchestration",
            event_type=event_type,
            delivery_id=delivery_id,
        )
        return

    # Extract repository and issue/PR info from payload
    gitea_owner = ""
    gitea_repo = ""
    gitea_issue_number = 0
    gitea_pr_number = 0

    if hasattr(payload, "repository") and payload.repository:
        repo_owner = payload.repository.owner
        if isinstance(repo_owner, User):
            gitea_owner = repo_owner.login
        elif repo_owner:
            gitea_owner = str(repo_owner)
        gitea_repo = payload.repository.name or ""

    if event_type in ["issue_comment", "issues"] and hasattr(payload, "issue") and payload.issue:
        gitea_issue_number = payload.issue.number
    elif (
        event_type in ["pull_request_comment", "pull_request"]
        and hasattr(payload, "pull_request")
        and payload.pull_request
    ):
        gitea_pr_number = payload.pull_request.number

    thread_id = _get_thread_id(payload)

    # Handle resume commands (/choose, /execute, /dry-run, /refine, /abort) -
    # find existing orchestration from comments
    if trigger_command and trigger_command.startswith(
        ("/choose", "/execute", "/dry-run", "/refine", "/abort")
    ):
        await _handle_resume_command(supervisor, event_type, payload, trigger_command, delivery_id)
        return

    # Create initial state for new orchestration
    initial_state = OrchestraState(
        event_type=event_type,
        payload=payload,
        trigger_command=trigger_command,
        delivery_id=delivery_id,
        agent_roles=[],
        agent_outputs={},
        proposals=[],
        human_selection=None,
        selected_proposal=None,
        execution_result=None,
        status="started",
        error=None,
        gitea_owner=gitea_owner,
        gitea_repo=gitea_repo,
        gitea_issue_number=gitea_issue_number,
        gitea_pr_number=gitea_pr_number,
    )

    # Run the graph
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}

    try:
        await supervisor._graph.ainvoke(initial_state, config=config)
    except Exception as e:
        logger.exception("Graph execution failed", delivery_id=delivery_id, error=str(e))
        # Still try to post error message
        initial_state.status = "error"
        initial_state.error = str(e)
        with contextlib.suppress(Exception):
            await supervisor._error_handler_node(initial_state)


def _get_thread_id(payload: AnyPayload) -> str:
    """Extract a stable thread identifier from the payload.

    Uses the issue or PR number (which is stable across webhook deliveries)
    instead of the delivery_id (which changes per webhook).
    Includes repository ID to avoid cross-repo collisions.

    Args:
        payload: Webhook payload object.

    Returns:
        Stable thread identifier string.
    """
    repo_id = None
    if hasattr(payload, "repository") and payload.repository:
        repo_id = payload.repository.id

    # Check for issue payload
    if hasattr(payload, "issue") and payload.issue:
        return (
            f"repo-{repo_id}-issue-{payload.issue.number}"
            if repo_id is not None
            else f"issue-{payload.issue.number}"
        )
    # Check for pull request payload
    if hasattr(payload, "pull_request") and payload.pull_request:
        return (
            f"repo-{repo_id}-pr-{payload.pull_request.number}"
            if repo_id is not None
            else f"pr-{payload.pull_request.number}"
        )
    # Fallback to repository-level thread
    if repo_id is not None:
        return f"repo-{repo_id}"
    return "unknown"
