"""Tests for Gitea Orchestra Agent."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.gitea_orchestra.agent import GiteaOrchestraAgent
from src.gitea_orchestra.models import (
    AgentState,
    Issue,
    IssueState,
    MCPToolResult,
)

SAMPLE_ISSUE_NUMBER = 42


class TestGiteaOrchestraAgent:
    """Tests for GiteaOrchestraAgent."""

    @pytest.fixture
    def mock_mcp_client(self) -> MagicMock:
        """Create a mock MCP client."""
        client = MagicMock()
        client.get_tools = MagicMock(return_value=[])
        client.create_pull_request = AsyncMock(
            return_value=MCPToolResult(success=True, data={"number": 1})
        )
        client.comment_issue = AsyncMock(return_value=MCPToolResult(success=True, data={"id": 1}))
        return client

    @pytest.fixture
    def sample_issue(self) -> Issue:
        """Create a sample issue."""
        return Issue(
            id=1,
            number=42,
            title="Test Issue",
            body="Fix the login bug",
            state=IssueState.OPEN,
            labels=["bug"],
            assignees=[],
            author="testuser",
            repository="owner/repo",
            created_at=datetime.now(),
            updated_at=datetime.now(),
            url="http://gitea/owner/repo/issues/42",
        )

    def test_agent_initialization(self, mock_mcp_client: MagicMock) -> None:
        """Test agent initialization."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            assert agent.mcp_client == mock_mcp_client
            assert agent.anthropic is not None
            assert isinstance(agent.state, AgentState)
            assert "ai-" in agent._system_prompt

    def test_build_system_prompt(self, mock_mcp_client: MagicMock) -> None:
        """Test system prompt building."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            assert "AI assistant" in agent._system_prompt
            assert "Gitea repository" in agent._system_prompt
            assert "ai-" in agent._system_prompt
            assert "branch" in agent._system_prompt

    @pytest.mark.asyncio
    async def test_process_issue(self, mock_mcp_client: MagicMock, sample_issue: Issue) -> None:
        """Test processing an issue."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            # Mock the tool_runner - create an async iterator
            mock_tool_call = MagicMock()
            mock_tool_call.name = "test_tool"
            mock_tool_call.arguments = {"arg": "value"}

            mock_message = MagicMock()
            mock_message.tool_calls = [mock_tool_call]

            # Create an async iterator
            class MockAsyncIterator:
                def __init__(self, items: list) -> None:
                    self.items = items
                    self.index = 0

                def __aiter__(self) -> MockAsyncIterator:
                    return self

                async def __anext__(self) -> object:
                    if self.index >= len(self.items):
                        raise StopAsyncIteration
                    item = self.items[self.index]
                    self.index += 1
                    return item

            mock_runner = MockAsyncIterator([mock_message])

            with patch.object(
                agent.anthropic.beta.messages, "tool_runner", return_value=mock_runner
            ):
                actions = await agent.process_issue(sample_issue)

            assert isinstance(actions, list)
            assert len(actions) == 1
            assert actions[0].type == "tool_call"
            assert actions[0].payload["tool"] == "test_tool"

    @pytest.mark.asyncio
    async def test_handle_tool_call(self, mock_mcp_client: MagicMock, sample_issue: Issue) -> None:
        """Test handling a tool call."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            mock_tool_call = MagicMock()
            mock_tool_call.name = "create_pr"
            mock_tool_call.arguments = {"title": "Test PR", "body": "Test body"}

            action = await agent._handle_tool_call(mock_tool_call, sample_issue)

            assert action is not None
            assert action.type == "tool_call"
            assert action.payload["tool"] == "create_pr"
            assert action.payload["arguments"]["title"] == "Test PR"

    @pytest.mark.asyncio
    async def test_handle_tool_call_unknown(
        self, mock_mcp_client: MagicMock, sample_issue: Issue
    ) -> None:
        """Test handling a tool call with unknown name."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            mock_tool_call = MagicMock()
            mock_tool_call.name = "unknown_tool"
            mock_tool_call.arguments = {}

            action = await agent._handle_tool_call(mock_tool_call, sample_issue)

            assert action is not None
            assert action.payload["tool"] == "unknown_tool"

    @pytest.mark.asyncio
    async def test_create_proposal_pr(
        self, mock_mcp_client: MagicMock, sample_issue: Issue
    ) -> None:
        """Test creating a proposal PR."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            result = await agent.create_proposal_pr(
                issue=sample_issue,
                branch_name="ai-42-fix-login",
                pr_title="Fix login bug",
                pr_body="Fixes the login issue",
                base_branch="main",
            )

            assert result.success is True
            assert result.data["number"] == 1
            mock_mcp_client.create_pull_request.assert_called_once()

    @pytest.mark.asyncio
    async def test_comment_on_issue(self, mock_mcp_client: MagicMock, sample_issue: Issue) -> None:
        """Test commenting on an issue."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            result = await agent.comment_on_issue(sample_issue, "Test comment")

            assert result.success is True
            assert result.data["id"] == 1
            mock_mcp_client.comment_issue.assert_called_once_with(
                owner="owner",
                repo="repo",
                number=42,
                body="Test comment",
            )

    def test_parse_repository_valid(self, mock_mcp_client: MagicMock) -> None:
        """Test parsing valid repository format."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            owner, repo = agent._parse_repository("owner/repo")

            assert owner == "owner"
            assert repo == "repo"

    def test_parse_repository_invalid_no_slash(self, mock_mcp_client: MagicMock) -> None:
        """Test parsing invalid repository format (no slash)."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            with pytest.raises(ValueError, match="Invalid repository format"):
                agent._parse_repository("invalid")

    def test_parse_repository_invalid_empty_parts(self, mock_mcp_client: MagicMock) -> None:
        """Test parsing invalid repository format (empty parts)."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            with pytest.raises(ValueError, match="Invalid repository format"):
                agent._parse_repository("/repo")

            with pytest.raises(ValueError, match="Invalid repository format"):
                agent._parse_repository("owner/")

    def test_mark_processed(self, mock_mcp_client: MagicMock) -> None:
        """Test marking issue as processed."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            agent.mark_processed(SAMPLE_ISSUE_NUMBER)

            assert SAMPLE_ISSUE_NUMBER in agent.state.processed_issues
            assert agent.state.last_poll is not None

    def test_is_processed(self, mock_mcp_client: MagicMock) -> None:
        """Test checking if issue is processed."""
        with patch("src.gitea_orchestra.agent.settings") as mock_settings:
            mock_settings.anthropic_api_key = "test-key"
            mock_settings.claude_model = "claude-sonnet-5-5"
            mock_settings.claude_max_tokens = 4096
            mock_settings.agent_branch_prefix = "ai-"

            agent = GiteaOrchestraAgent(mcp_client=mock_mcp_client)

            assert agent.is_processed(42) is False

            agent.mark_processed(42)

            assert agent.is_processed(42) is True
            assert agent.is_processed(43) is False
