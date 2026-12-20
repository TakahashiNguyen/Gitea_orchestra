"""Tests for Gitea Orchestra Orchestrator."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime
from typing import Never
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.gitea_orchestra.models import AgentAction, AgentState, Issue, IssueState, MCPToolResult
from src.gitea_orchestra.orchestrator import GiteaOrchestrator

SECOND_CALL = 2


class TestError(Exception):
    """Test-specific exception for error handling tests."""

    def __init__(self, message: str = "Test error") -> None:
        """Initialize the test exception with a message."""
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        """Return the error message."""
        return self.message


class TestGiteaOrchestrator:
    """Tests for GiteaOrchestrator."""

    @pytest.fixture
    def mock_mcp_client(self) -> MagicMock:
        """Create a mock MCP client."""
        client = MagicMock()
        client.list_issues = AsyncMock(
            return_value=MCPToolResult(
                success=True,
                data={
                    "issues": [
                        {
                            "id": 1,
                            "number": 1,
                            "title": "Issue 1",
                            "body": "Body 1",
                            "state": "open",
                            "labels": [],
                            "assignees": [],
                            "user": {"login": "author1"},
                            "repository": {"full_name": "owner/repo"},
                            "created_at": "2024-01-01T00:00:00Z",
                            "updated_at": "2024-01-01T00:00:00Z",
                            "html_url": "http://gitea/owner/repo/issues/1",
                        },
                        {
                            "id": 2,
                            "number": 2,
                            "title": "Issue 2",
                            "body": "Body 2",
                            "state": "open",
                            "labels": ["pr"],
                            "assignees": [],
                            "user": {"login": "author2"},
                            "repository": {"full_name": "owner/repo"},
                            "created_at": "2024-01-01T00:00:00Z",
                            "updated_at": "2024-01-01T00:00:00Z",
                            "html_url": "http://gitea/owner/repo/issues/2",
                        },
                    ]
                },
            )
        )
        client.parse_issue = MagicMock(
            side_effect=lambda data: Issue(
                id=data["id"],
                number=data["number"],
                title=data["title"],
                body=data["body"],
                state=IssueState(data["state"]),
                labels=data["labels"],
                assignees=[a["login"] for a in data["assignees"]],
                author=data["user"]["login"],
                repository=data["repository"]["full_name"],
                created_at=data["created_at"],
                updated_at=data["updated_at"],
                url=data["html_url"],
            )
        )
        return client

    @pytest.fixture
    def mock_agent(self) -> MagicMock:
        """Create a mock agent."""
        agent = MagicMock()
        agent.is_processed = MagicMock(return_value=False)
        agent.process_issue = AsyncMock(return_value=[])
        agent.state = AgentState()
        return agent

    def test_orchestrator_initialization(self, mock_mcp_client: MagicMock) -> None:
        """Test orchestrator initialization."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)

        assert orchestrator.owner == "owner"
        assert orchestrator.repo == "repo"
        assert orchestrator.mcp_client == mock_mcp_client
        assert orchestrator.agent is None
        assert orchestrator._running is False
        assert orchestrator._task is None

    def test_orchestrator_initialization_default_mcp(self) -> None:
        """Test orchestrator initialization with default MCP client."""
        with patch("src.gitea_orchestra.orchestrator.GiteaMCPClient") as mock_mcp_class:
            mock_mcp_class.return_value = MagicMock()
            orchestrator = GiteaOrchestrator("owner", "repo")

            assert orchestrator.owner == "owner"
            assert orchestrator.repo == "repo"
            assert orchestrator.mcp_client is not None
            mock_mcp_class.assert_called_once()

    @pytest.mark.asyncio
    async def test_start_and_run_loop(self, mock_mcp_client: MagicMock) -> None:
        """Test starting the orchestrator and running loop."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)

        # Mock the context manager
        mock_mcp_client.connect = MagicMock()
        mock_context = AsyncMock()
        mock_context.__aenter__ = AsyncMock(return_value=mock_mcp_client)
        mock_context.__aexit__ = AsyncMock(return_value=None)
        mock_mcp_client.connect.return_value = mock_context

        with patch.object(orchestrator, "_run_loop", new_callable=AsyncMock) as mock_run_loop:
            await orchestrator.start()

            assert orchestrator._running is True
            mock_run_loop.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop(self, mock_mcp_client: MagicMock) -> None:
        """Test stopping the orchestrator."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator._running = True

        # Create a real task that will be cancelled
        async def dummy_task() -> None:
            await asyncio.sleep(10)

        task = asyncio.create_task(dummy_task())
        orchestrator._task = task

        await orchestrator.stop()

        assert orchestrator._running is False

    @pytest.mark.asyncio
    async def test_stop_no_task(self, mock_mcp_client: MagicMock) -> None:
        """Test stopping the orchestrator with no task."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator._running = True
        orchestrator._task = None

        await orchestrator.stop()

        assert orchestrator._running is False

    @pytest.mark.asyncio
    async def test_run_loop_single_iteration(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test running the loop for one iteration."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator._running = True
        orchestrator.agent = mock_agent

        with patch("src.gitea_orchestra.orchestrator.settings") as mock_settings:
            mock_settings.agent_poll_interval = 0  # No sleep for test

            with patch.object(
                orchestrator, "_poll_and_process", new_callable=AsyncMock
            ) as mock_poll:
                # Run for one iteration then stop
                async def stop_after_one() -> None:
                    await mock_poll()
                    orchestrator._running = False

                with patch.object(orchestrator, "_run_loop", side_effect=stop_after_one):
                    await orchestrator._run_loop()

                mock_poll.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_loop_exception_handling(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test run loop handles exceptions."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator._running = True
        orchestrator.agent = mock_agent

        with patch("src.gitea_orchestra.orchestrator.settings") as mock_settings:
            mock_settings.agent_poll_interval = 0

            with patch.object(
                orchestrator, "_poll_and_process", new_callable=AsyncMock
            ) as mock_poll:
                # First call raises, second call sets _running False
                call_count = [0]

                async def poll_and_stop() -> Never:
                    call_count[0] += 1
                    if call_count[0] == SECOND_CALL:
                        orchestrator._running = False
                    raise TestError

                mock_poll.side_effect = poll_and_stop

                await orchestrator._run_loop()

                # Error should be caught and added to agent state (twice, once per iteration)
                assert len(mock_agent.state.errors) >= 1
                assert "Test error" in mock_agent.state.errors[0]

    @pytest.mark.asyncio
    async def test_poll_and_process(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test polling and processing issues."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        # Setup mock issues - one without pr label, one with
        issue1 = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )
        issue2 = Issue(
            id=2,
            number=2,
            title="Issue 2",
            body="Body 2",
            state=IssueState.OPEN,
            labels=["pr"],
            assignees=[],
            author="author2",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/2",
        )

        # Create a mock result with list data (bypassing Pydantic validation)
        # The orchestrator expects data to be a list, even though MCPToolResult types it as dict
        mock_result = MagicMock()
        mock_result.success = True
        mock_result.data = [{"id": 1}, {"id": 2}]
        mock_result.error = None

        mock_mcp_client.list_issues = AsyncMock(return_value=mock_result)
        mock_mcp_client.parse_issue = MagicMock(side_effect=[issue1, issue2])
        mock_agent.is_processed = MagicMock(side_effect=[False, False])
        mock_agent.process_issue = AsyncMock(return_value=[])

        await orchestrator._poll_and_process()

        # Should only process issue1 (issue2 has "pr" label)
        mock_agent.process_issue.assert_called_once_with(issue1)
        mock_agent.mark_processed.assert_called_once_with(1)

    @pytest.mark.asyncio
    async def test_poll_and_process_skip_processed(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test polling skips already processed issues."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue1 = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        mock_result = MagicMock()
        mock_result.success = True
        mock_result.data = [{"id": 1}]

        mock_mcp_client.list_issues = AsyncMock(return_value=mock_result)
        mock_mcp_client.parse_issue = MagicMock(return_value=issue1)
        mock_agent.is_processed = MagicMock(return_value=True)  # Already processed

        await orchestrator._poll_and_process()

        # Should not process if already processed
        mock_agent.process_issue.assert_not_called()
        mock_agent.mark_processed.assert_not_called()

    @pytest.mark.asyncio
    async def test_poll_and_process_list_issues_failure(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test polling handles list_issues failure."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        mock_mcp_client.list_issues = AsyncMock(
            return_value=MCPToolResult(success=False, error="API error")
        )

        await orchestrator._poll_and_process()

        mock_agent.process_issue.assert_not_called()

    @pytest.mark.asyncio
    async def test_poll_and_process_exception_during_process(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test polling handles exception during issue processing."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue1 = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        # Create a mock result with list data (bypassing Pydantic validation)
        mock_result = MagicMock()
        mock_result.success = True
        mock_result.data = [{"id": 1}]
        mock_result.error = None

        mock_mcp_client.list_issues = AsyncMock(return_value=mock_result)
        mock_mcp_client.parse_issue = MagicMock(return_value=issue1)
        mock_agent.is_processed = MagicMock(return_value=False)
        mock_agent.process_issue = AsyncMock(side_effect=Exception("Processing error"))

        await orchestrator._poll_and_process()

        assert len(mock_agent.state.errors) == 1
        assert "Processing error" in mock_agent.state.errors[0]

    @pytest.mark.asyncio
    async def test_execute_action_comment(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test executing a comment action."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        action = AgentAction(
            type="comment",
            payload={"comment": "Test comment"},
            reasoning="Adding comment",
        )

        mock_agent.comment_on_issue = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1})
        )

        await orchestrator._execute_action(action, issue)

        mock_agent.comment_on_issue.assert_called_once_with(issue, "Test comment")

    @pytest.mark.asyncio
    async def test_execute_action_create_pr(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test executing a create PR action."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        action = AgentAction(
            type="create_pr",
            payload={"branch": "fix-bug", "title": "Fix Bug", "body": "Fixes the bug"},
            reasoning="Creating PR to fix issue",
        )

        mock_agent.create_proposal_pr = AsyncMock(
            return_value=MCPToolResult(success=True, data={"number": 5})
        )

        with patch("src.gitea_orchestra.orchestrator.settings") as mock_settings:
            mock_settings.agent_branch_prefix = "ai-"

            await orchestrator._execute_action(action, issue)

            mock_agent.create_proposal_pr.assert_called_once_with(
                issue=issue,
                branch_name="ai-1-fix-bug",
                pr_title="Fix Bug",
                pr_body="Fixes the bug",
            )
            assert mock_agent.state.created_prs == [5]

    @pytest.mark.asyncio
    async def test_execute_action_create_pr_failure(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test executing a create PR action that fails."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        action = AgentAction(
            type="create_pr",
            payload={"branch": "fix-bug", "title": "Fix Bug", "body": "Fixes the bug"},
            reasoning="Creating PR to fix issue",
        )

        mock_agent.create_proposal_pr = AsyncMock(
            return_value=MCPToolResult(success=False, error="Failed to create PR")
        )

        with patch("src.gitea_orchestra.orchestrator.settings") as mock_settings:
            mock_settings.agent_branch_prefix = "ai-"

            await orchestrator._execute_action(action, issue)

            # Should not add to created_prs on failure
            assert mock_agent.state.created_prs == []

    @pytest.mark.asyncio
    async def test_execute_action_close_issue(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test executing a close issue action (currently a no-op)."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        action = AgentAction(
            type="close_issue",
            payload={},
            reasoning="Closing issue",
        )

        # Should not raise, just pass
        await orchestrator._execute_action(action, issue)

    @pytest.mark.asyncio
    async def test_execute_action_unknown_type(
        self, mock_mcp_client: MagicMock, mock_agent: MagicMock
    ) -> None:
        """Test executing an unknown action type."""
        orchestrator = GiteaOrchestrator("owner", "repo", mcp_client=mock_mcp_client)
        orchestrator.agent = mock_agent

        issue = Issue(
            id=1,
            number=1,
            title="Issue 1",
            body="Body 1",
            state=IssueState.OPEN,
            labels=[],
            assignees=[],
            author="author1",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/1",
        )

        action = AgentAction(
            type="unknown_action",
            payload={},
            reasoning="Unknown action",
        )

        # Should not raise, just ignore unknown types
        await orchestrator._execute_action(action, issue)


class TestRunOrchestrator:
    """Tests for run_orchestrator function."""

    @pytest.mark.asyncio
    async def test_run_orchestrator_success(self) -> None:
        """Test running orchestrator successfully."""
        with patch("src.gitea_orchestra.orchestrator.GiteaOrchestrator") as mock_orch_class:
            mock_orch = AsyncMock()
            mock_orch.start = AsyncMock()
            mock_orch.stop = AsyncMock()
            mock_orch_class.return_value = mock_orch

            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.add_signal_handler = MagicMock()

                await GiteaOrchestrator.run_orchestrator("owner", "repo")

                mock_orch.start.assert_called_once()
                mock_orch.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_orchestrator_cancelled(self) -> None:
        """Test running orchestrator with cancellation."""
        with patch("src.gitea_orchestra.orchestrator.GiteaOrchestrator") as mock_orch_class:
            mock_orch = AsyncMock()
            mock_orch.start = AsyncMock(side_effect=asyncio.CancelledError())
            mock_orch.stop = AsyncMock()
            mock_orch_class.return_value = mock_orch

            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.add_signal_handler = MagicMock()

                await GiteaOrchestrator.run_orchestrator("owner", "repo")

                mock_orch.stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_orchestrator_exception(self) -> None:
        """Test running orchestrator with exception."""
        with patch("src.gitea_orchestra.orchestrator.GiteaOrchestrator") as mock_orch_class:
            mock_orch = AsyncMock()
            mock_orch.start = AsyncMock(side_effect=Exception("Test error"))
            mock_orch.stop = AsyncMock()
            mock_orch_class.return_value = mock_orch

            with patch("asyncio.get_event_loop") as mock_loop:
                mock_loop.return_value.add_signal_handler = MagicMock()

                with contextlib.suppress(Exception):
                    await GiteaOrchestrator.run_orchestrator("owner", "repo")

                mock_orch.stop.assert_called_once()
