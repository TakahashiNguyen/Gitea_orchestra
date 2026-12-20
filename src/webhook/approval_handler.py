"""Approval Handler for processing approve/reject commands.

Handles human approval and rejection of workflow phases.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.observability.logging import get_logger
from src.orchestra.state.new_models.state_manager import StateManager
from src.orchestra.state.new_models.workflow_state import WorkflowStatus
from src.orchestra.workflow_executor import WorkflowExecutor

if TYPE_CHECKING:
    from src.orchestra.state.new_models.slash_command import SlashCommand
    from src.orchestra.state.new_models.workflow_state import WorkflowState
    from src.webhook.webhook_context import WebhookContext

logger = get_logger(__name__)


class ApprovalHandler:
    """Handles approval and rejection commands for workflow phases."""

    def __init__(
        self,
        state_manager: StateManager | None = None,
        mcp_client: GiteaMCPClient | None = None,
    ) -> None:
        """Initialize the approval handler.

        Args:
            state_manager: State manager instance (lazy-loaded if not provided).
            mcp_client: MCP client instance (lazy-loaded if not provided).
        """
        self._state_manager = state_manager or StateManager()
        self._mcp_client = mcp_client or GiteaMCPClient()

    async def process(
        self,
        trigger_command: SlashCommand,
        context: WebhookContext,
    ) -> None:
        """Process an approval or rejection command.

        Args:
            trigger_command: The parsed slash command (approve/reject).
            context: Webhook context containing owner, repo, issue info.
        """
        logger.info(
            "Processing approval command",
            delivery_id=context.delivery_id,
            issue_id=context.issue_number,
            role=trigger_command.role.value,
            action=trigger_command.action,
            author=context.comment_author,
        )

        # Get current state
        state = self._state_manager.get_state(
            context.owner, context.repo, context.issue_number
        )
        if not state:
            # no workflow state
            logger.error(
                "No workflow state found for approval",
                issue_id=context.issue_number,
            )
            return

        # Check if workflow is awaiting approval for this role
        if state.status != WorkflowStatus.AWAITING_APPROVAL:
            # workflow not awaiting approval
            logger.warning(
                "Workflow not awaiting approval",
                issue_id=context.issue_number,
                status=state.status.value,
            )
            await self._comment_on_issue(
                context.owner,
                context.repo,
                context.issue_number,
                (
                    f"⚠️ Cannot {trigger_command.action}: workflow is not awaiting "
                    f"approval (status: {state.status.value})"
                ),
            )
            return

        if state.current_role is None or state.current_role != trigger_command.role:
            current_role_str = state.current_role.value if state.current_role else "none"
            # approval for wrong role
            logger.warning(
                "Approval for wrong role",
                current=current_role_str,
                requested=trigger_command.role.value,
            )
            await self._comment_on_issue(
                context.owner,
                context.repo,
                context.issue_number,
                (
                    f"⚠️ Cannot {trigger_command.action}: workflow is awaiting "
                    f"approval for {current_role_str}, not {trigger_command.role.value}"
                ),
            )
            return

        if trigger_command.action == "approve":
            await self._handle_approve(trigger_command, context, state)
        elif trigger_command.action == "reject":
            await self._handle_reject(trigger_command, context, state)

    async def _handle_approve(
        self,
        trigger_command: SlashCommand,
        context: WebhookContext,
        state: WorkflowState,
    ) -> None:
        """Handle approval command.

        Args:
            trigger_command: The approve command with role info.
            context: Webhook context.
            state: Current workflow state.
        """
        state.complete_phase(trigger_command.role)
        # Set status to IN_PROGRESS so workflow executor can continue
        state.status = WorkflowStatus.IN_PROGRESS
        self._state_manager.update_state(
            context.owner, context.repo, context.issue_number, state
        )

        await self._comment_on_issue(
            context.owner,
            context.repo,
            context.issue_number,
            (
                f"✅ **{trigger_command.role.value.capitalize()} "
                f"phase approved**\n\nContinuing workflow..."
            ),
        )

        # Resume workflow execution
        task = asyncio.create_task(
            WorkflowExecutor.run_workflow(
                context.issue_number,
                context.owner,
                context.repo,
                trigger_command.role,
                "continue",
            )
        )
        _ = task  # Store reference to prevent garbage collection

    async def _handle_reject(
        self,
        trigger_command: SlashCommand,
        context: WebhookContext,
        state: WorkflowState,
    ) -> None:
        """Handle rejection command.

        Args:
            trigger_command: The reject command with role info.
            context: Webhook context.
            state: Current workflow state.
        """
        state.status = WorkflowStatus.FAILED
        state.error = f"Phase {trigger_command.role.value} rejected by {context.comment_author}"
        self._state_manager.update_state(
            context.owner, context.repo, context.issue_number, state
        )

        await self._comment_on_issue(
            context.owner,
            context.repo,
            context.issue_number,
            (
                f"❌ **{trigger_command.role.value.capitalize()} phase rejected**\n\n"
                f"Workflow stopped. Reason: {trigger_command.args or 'No reason provided'}"
            ),
        )

    async def _comment_on_issue(
        self,
        owner: str,
        repo: str,
        number: int,
        body: str,
    ) -> None:
        """Post a comment on an issue via MCP.

        Args:
            owner: Repository owner.
            repo: Repository name.
            number: Issue number.
            body: Comment body.
        """
        async with self._mcp_client.connect() as mcp_client:
            await mcp_client.comment_issue(
                owner=owner,
                repo=repo,
                number=number,
                body=body,
            )
