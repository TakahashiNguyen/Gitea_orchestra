"""Webhook Processor.

Processes webhook events through the multi-agent supervisor.
This module breaks the circular import between webhook.handler and orchestra.router.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

    from src.webhook.models import AnyPayload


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
    config: RunnableConfig = {"configurable": {"thread_id": delivery_id}}

    with contextlib.suppress(Exception):
        await supervisor._graph.ainvoke(initial_state, config=config)
