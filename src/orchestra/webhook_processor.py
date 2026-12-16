"""Webhook Processor.

Processes webhook events through the multi-agent supervisor.
This module breaks the circular import between webhook.handler and orchestra.router.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

    from src.webhook.models import AnyPayload

from src.observability.logging import get_logger

logger = get_logger(__name__)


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
    from src.orchestra.router import get_supervisor  # noqa: PLC0415  # circular import avoidance
    from src.orchestra.state.orchestra_state import OrchestraState  # noqa: PLC0415  # circular import avoidance

    supervisor = get_supervisor()

    # Use a stable thread_id based on issue/PR number to allow resume across webhook deliveries
    # Gitea generates a new delivery_id for each webhook, but the issue/PR number stays the same
    thread_id = _get_thread_id(payload)

    # Create initial state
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
    )

    # Run the graph
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}

    try:
        await supervisor._graph.ainvoke(initial_state, config=config)
    except Exception as e:
        logger.exception("Orchestration failed", thread_id=thread_id, error=str(e))
        raise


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
            if repo_id
            else f"issue-{payload.issue.number}"
        )
    # Check for pull request payload
    if hasattr(payload, "pull_request") and payload.pull_request:
        return (
            f"repo-{repo_id}-pr-{payload.pull_request.number}"
            if repo_id
            else f"pr-{payload.pull_request.number}"
        )
    # Fallback to repository-level thread
    if repo_id:
        return f"repo-{repo_id}"
    return "unknown"
