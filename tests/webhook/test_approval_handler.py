"""Tests for ApprovalHandler.

NOTE: ApprovalHandler is defined in src/webhook/approval_handler.py but is NOT used
in the production code. The webhook.py uses webhook_handler static methods instead.
These tests verify the ApprovalHandler logic works correctly through direct unit testing.

IMPORTANT: src/webhook/webhook.py has bugs that affect these tests:
1. Line 58: @dataclass decorator is used but 'dataclass' was not imported
2. src/webhook/approval_handler.py imports WebhookContext from webhook.py which fails
These tests define a minimal WebhookContext namedtuple-compatible object for testing.
"""

from __future__ import annotations

from collections import namedtuple
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

from src.orchestra.state.new_models.slash_command import SlashCommand
from src.orchestra.state.new_models.workflow_state import AgentRole, WorkflowState, WorkflowStatus
from src.webhook.approval_handler import ApprovalHandler

# Define a minimal WebhookContext using namedtuple for testing.
# This is needed as a workaround while src/webhook/webhook.py has bugs:
# 1. Line 58: @dataclass decorator is used but 'dataclass' was not imported
# 2. src/webhook/approval_handler.py imports WebhookContext from webhook.py which fails
# The TYPE_CHECKING block in approval_handler.py defers the import, so we use Any for type hints.
WebhookContext = namedtuple(
    "WebhookContext",
    ["delivery_id", "owner", "repo", "issue_number", "comment_id", "comment_author"],
)

# For type annotations in tests, cast to Any to avoid mypy errors from source bugs
WebhookContextAny = Any


class TestApprovalHandler:
    """Tests for ApprovalHandler."""

    @pytest_asyncio.fixture
    async def mock_state_manager(self) -> AsyncGenerator[MagicMock, None]:
        """Mock StateManager."""
        with patch("src.webhook.approval_handler.StateManager") as mock:
            state_manager = MagicMock()
            mock.return_value = state_manager
            yield state_manager

    @pytest_asyncio.fixture
    async def mock_mcp_client(self) -> AsyncGenerator[MagicMock, None]:
        """Mock GiteaMCPClient."""
        with patch("src.webhook.approval_handler.GiteaMCPClient") as mock:
            mcp_client = MagicMock()
            mock.return_value = mcp_client

            # Setup async context manager properly
            @asynccontextmanager
            async def mock_connect() -> AsyncGenerator[MagicMock]:
                yield mcp_client

            mcp_client.connect = mock_connect
            mcp_client.comment_issue = AsyncMock(return_value=MagicMock(success=True))
            yield mcp_client

    @pytest_asyncio.fixture
    async def mock_workflow_executor(self) -> AsyncGenerator[MagicMock, None]:
        """Mock WorkflowExecutor."""
        with patch("src.webhook.approval_handler.WorkflowExecutor") as mock:
            mock.run_workflow = AsyncMock(return_value=True)
            yield mock

    @pytest.fixture
    def context(self) -> WebhookContext:
        """Create a test WebhookContext."""
        return WebhookContext(
            delivery_id="test-delivery-123",
            owner="testowner",
            repo="testrepo",
            issue_number=42,
            comment_id=1,
            comment_author="testuser",
        )

    @pytest.fixture
    def approve_command(self) -> SlashCommand:
        """Create an approve slash command."""
        return SlashCommand(
            role=AgentRole.ARCHITECT,
            action="approve",
            args="",
            raw_command="/orchestra architect approve",
        )

    @pytest.fixture
    def reject_command(self) -> SlashCommand:
        """Create a reject slash command."""
        return SlashCommand(
            role=AgentRole.ARCHITECT,
            action="reject",
            args="Not ready for review",
            raw_command="/orchestra architect reject Not ready for review",
        )

    @pytest.fixture
    def wrong_role_command(self) -> SlashCommand:
        """Create an approve command for wrong role."""
        return SlashCommand(
            role=AgentRole.CODER,
            action="approve",
            args="",
            raw_command="/orchestra coder approve",
        )

    @pytest.mark.asyncio
    async def test_approve_correct_role_resumes_workflow(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        mock_workflow_executor: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
        approve_command: SlashCommand,
    ) -> None:
        """Test approve with correct role resumes workflow."""
        # Setup state awaiting approval for architect
        state = WorkflowState(
            issue_id=context.issue_number,
            idempotency_key="test-key",
            status=WorkflowStatus.AWAITING_APPROVAL,
            current_role=AgentRole.ARCHITECT,
        )
        mock_state_manager.get_state.return_value = state

        handler = ApprovalHandler()
        await handler.process(approve_command, context)  # type: ignore[arg-type]

        # Verify state was updated
        mock_state_manager.update_state.assert_called_once()
        called_state: WorkflowState = mock_state_manager.update_state.call_args[0][1]
        assert called_state.status == WorkflowStatus.IN_PROGRESS
        # Verify phase was completed
        assert len(called_state.phase_history) > 0

        # Verify comment was posted
        mock_mcp_client.comment_issue.assert_called_once()
        call_args: dict[str, Any] = mock_mcp_client.comment_issue.call_args[1]
        assert call_args["owner"] == context.owner
        assert call_args["repo"] == context.repo
        assert call_args["number"] == context.issue_number
        assert "✅ **Architect phase approved**" in call_args["body"]

        # Verify workflow executor was called
        mock_workflow_executor.run_workflow.assert_called_once_with(
            context.issue_number,
            context.owner,
            context.repo,
            AgentRole.ARCHITECT,
            "continue",
        )

    @pytest.mark.asyncio
    async def test_approve_wrong_role_posts_warning(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        mock_workflow_executor: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
        wrong_role_command: SlashCommand,
    ) -> None:
        """Test approve with wrong role posts warning comment."""
        # Setup state awaiting approval for architect
        state = WorkflowState(
            issue_id=context.issue_number,
            idempotency_key="test-key",
            status=WorkflowStatus.AWAITING_APPROVAL,
            current_role=AgentRole.ARCHITECT,
        )
        mock_state_manager.get_state.return_value = state

        handler = ApprovalHandler()
        await handler.process(wrong_role_command, context)  # type: ignore[arg-type]

        # Verify state was NOT updated
        mock_state_manager.update_state.assert_not_called()

        # Verify warning comment was posted
        mock_mcp_client.comment_issue.assert_called_once()
        call_args: dict[str, Any] = mock_mcp_client.comment_issue.call_args[1]
        assert (
            "⚠️ Cannot approve: workflow is awaiting approval for architect, not coder"
            in call_args["body"]
        )

        # Verify workflow executor was NOT called
        mock_workflow_executor.run_workflow.assert_not_called()

    @pytest.mark.asyncio
    async def test_reject_sets_failed_with_reason(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        mock_workflow_executor: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
        reject_command: SlashCommand,
    ) -> None:
        """Test reject sets workflow to FAILED with reason from args."""
        # Setup state awaiting approval for architect
        state = WorkflowState(
            issue_id=context.issue_number,
            idempotency_key="test-key",
            status=WorkflowStatus.AWAITING_APPROVAL,
            current_role=AgentRole.ARCHITECT,
        )
        mock_state_manager.get_state.return_value = state

        handler = ApprovalHandler()
        await handler.process(reject_command, context)  # type: ignore[arg-type]

        # Verify state was updated to FAILED
        mock_state_manager.update_state.assert_called_once()
        called_state: WorkflowState = mock_state_manager.update_state.call_args[0][1]
        assert called_state.status == WorkflowStatus.FAILED
        assert called_state.error is not None  # For type checking
        assert "rejected by testuser" in called_state.error  # type: ignore[operator]

        # Verify rejection comment was posted with reason
        mock_mcp_client.comment_issue.assert_called_once()
        call_args: dict[str, Any] = mock_mcp_client.comment_issue.call_args[1]
        assert "❌ **Architect phase rejected**" in call_args["body"]
        assert "Reason: Not ready for review" in call_args["body"]

        # Verify workflow executor was NOT called
        mock_workflow_executor.run_workflow.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_state_returns_error(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
        approve_command: SlashCommand,
    ) -> None:
        """Test no state returns error and does nothing."""
        mock_state_manager.get_state.return_value = None

        handler = ApprovalHandler()
        await handler.process(approve_command, context)  # type: ignore[arg-type]

        # Verify no state update
        mock_state_manager.update_state.assert_not_called()

        # Verify no comment
        mock_mcp_client.comment_issue.assert_not_called()

    @pytest.mark.asyncio
    async def test_not_awaiting_approval_posts_warning(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
        approve_command: SlashCommand,
    ) -> None:
        """Test workflow not awaiting approval posts warning."""
        # Setup state IN_PROGRESS (not awaiting approval)
        state = WorkflowState(
            issue_id=context.issue_number,
            idempotency_key="test-key",
            status=WorkflowStatus.IN_PROGRESS,
            current_role=AgentRole.ARCHITECT,
        )
        mock_state_manager.get_state.return_value = state

        handler = ApprovalHandler()
        await handler.process(approve_command, context)  # type: ignore[arg-type]

        # Verify no state update
        mock_state_manager.update_state.assert_not_called()

        # Verify warning comment was posted
        mock_mcp_client.comment_issue.assert_called_once()
        call_args: dict[str, Any] = mock_mcp_client.comment_issue.call_args[1]
        assert (
            "⚠️ Cannot approve: workflow is not awaiting approval (status: in_progress)"
            in call_args["body"]
        )

    @pytest.mark.asyncio
    async def test_reject_without_args_uses_default_reason(
        self,
        mock_state_manager: MagicMock,
        mock_mcp_client: MagicMock,
        context: WebhookContext,  # type: ignore[arg-type]
    ) -> None:
        """Test reject without args uses default reason."""
        reject_no_args = SlashCommand(
            role=AgentRole.ARCHITECT,
            action="reject",
            args="",
            raw_command="/orchestra architect reject",
        )

        state = WorkflowState(
            issue_id=context.issue_number,
            idempotency_key="test-key",
            status=WorkflowStatus.AWAITING_APPROVAL,
            current_role=AgentRole.ARCHITECT,
        )
        mock_state_manager.get_state.return_value = state

        handler = ApprovalHandler()
        await handler.process(reject_no_args, context)  # type: ignore[arg-type]

        # Verify comment with default reason
        mock_mcp_client.comment_issue.assert_called_once()
        call_args: dict[str, Any] = mock_mcp_client.comment_issue.call_args[1]
        assert "Reason: No reason provided" in call_args["body"]
