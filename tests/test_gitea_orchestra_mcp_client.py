"""Tests for Gitea Orchestra MCP Client."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.gitea_orchestra.mcp_params import CreateIssueParams, CreatePullRequestParams
from src.gitea_orchestra.models import (
    Issue,
    IssueState,
    MCPToolResult,
    PRState,
    PullRequest,
)

if TYPE_CHECKING:
    from collections.abc import Generator

EXPECTED_TOOL_COUNT = 2
TEST_ISSUE_NUMBER = 42
TEST_PR_NUMBER = 5


class TestGiteaMCPClient:
    """Tests for GiteaMCPClient."""

    @pytest.fixture
    def mock_anthropic(self) -> Generator[MagicMock, None, None]:
        """Mock AsyncAnthropic."""
        with patch("src.gitea_orchestra.mcp_client.AsyncAnthropic") as mock:
            yield mock

    @pytest.fixture
    def client(self) -> GiteaMCPClient:
        """Create a GiteaMCPClient instance."""
        return GiteaMCPClient()

    def test_client_initialization(self, client: GiteaMCPClient) -> None:
        """Test client initialization."""
        assert client._mcp_client is None
        assert client._stdio_context is None
        assert client._tools == []
        assert client._anthropic is not None

    @pytest.mark.asyncio
    async def test_connect_context_manager(self, client: GiteaMCPClient) -> None:
        """Test connect context manager."""
        mock_read = AsyncMock()
        mock_write = AsyncMock()
        mock_mcp_client = AsyncMock()
        mock_mcp_client.initialize = AsyncMock()
        mock_mcp_client.list_tools = AsyncMock(
            return_value=MagicMock(tools=[MagicMock(name="tool1"), MagicMock(name="tool2")])
        )

        with patch("src.gitea_orchestra.mcp_client._get_gitea_mcp_params") as mock_params:
            mock_params.return_value = MagicMock()

            with patch("src.gitea_orchestra.mcp_client.stdio_client") as mock_stdio:
                mock_stdio.return_value.__aenter__ = AsyncMock(return_value=(mock_read, mock_write))
                mock_stdio.return_value.__aexit__ = AsyncMock(return_value=None)

                with patch("src.gitea_orchestra.mcp_client.ClientSession") as mock_session:
                    mock_session.return_value.__aenter__ = AsyncMock(return_value=mock_mcp_client)
                    mock_session.return_value.__aexit__ = AsyncMock(return_value=None)

                    with patch("src.gitea_orchestra.mcp_client.async_mcp_tool") as mock_tool:
                        mock_tool.side_effect = lambda t, _c: MagicMock(name=t.name)

                        async with client.connect() as connected_client:
                            assert connected_client == client
                            assert client._mcp_client == mock_mcp_client
                            assert len(client._tools) == EXPECTED_TOOL_COUNT

    @pytest.mark.asyncio
    async def test_get_tools(self, client: GiteaMCPClient) -> None:
        """Test getting tools."""
        mock_tool1 = MagicMock()
        mock_tool2 = MagicMock()
        client._tools = [mock_tool1, mock_tool2]

        tools = client.get_tools()

        assert tools == [mock_tool1, mock_tool2]

    @pytest.mark.asyncio
    async def test_call_tool_not_connected(self, client: GiteaMCPClient) -> None:
        """Test calling tool when not connected."""
        result = await client._call_tool("test_tool", {})

        assert result.success is False
        assert result.error == "MCP client not connected"

    @pytest.mark.asyncio
    async def test_call_tool_not_found(self, client: GiteaMCPClient) -> None:
        """Test calling tool that doesn't exist."""
        client._mcp_client = MagicMock()
        client._tools = []

        result = await client._call_tool("nonexistent", {})

        assert result.success is False
        assert "not found" in result.error

    @pytest.mark.asyncio
    async def test_call_tool_success(self, client: GiteaMCPClient) -> None:
        """Test calling tool successfully."""
        client._mcp_client = MagicMock()
        mock_tool = MagicMock()
        mock_tool.name = "test_tool"
        mock_tool.call = AsyncMock(return_value={"result": "success"})
        client._tools = [mock_tool]
        client._all_tools = [mock_tool]

        result = await client._call_tool("test_tool", {"arg": "value"})

        assert result.success is True
        assert result.data == {"result": "success"}
        mock_tool.call.assert_called_once_with({"arg": "value"})

    @pytest.mark.asyncio
    async def test_call_tool_exception(self, client: GiteaMCPClient) -> None:
        """Test calling tool with exception."""
        client._mcp_client = MagicMock()
        mock_tool = MagicMock()
        mock_tool.name = "test_tool"
        mock_tool.call = AsyncMock(side_effect=Exception("Tool error"))
        client._tools = [mock_tool]
        client._all_tools = [mock_tool]

        result = await client._call_tool("test_tool", {"arg": "value"})

        assert result.success is False
        assert "Tool error" in result.error

    # Issue operations tests
    @pytest.mark.asyncio
    async def test_list_issues(self, client: GiteaMCPClient) -> None:
        """Test listing issues."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"issues": [{"id": 1}, {"id": 2}]})
        )

        result = await client.list_issues("owner", "repo", "open", 1, 20)

        assert result.success is True
        assert result.data is not None
        assert "issues" in result.data
        assert len(result.data["issues"]) == EXPECTED_TOOL_COUNT
        client._call_tool.assert_called_once_with(
            "list_issues",
            {"owner": "owner", "repo": "repo", "state": "open", "page": 1, "limit": 20},
        )

    @pytest.mark.asyncio
    async def test_get_issue(self, client: GiteaMCPClient) -> None:
        """Test getting an issue."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1, "number": 1})
        )

        result = await client.get_issue("owner", "repo", 1)

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "issue_read",
            {"owner": "owner", "repo": "repo", "number": 1},
        )

    @pytest.mark.asyncio
    async def test_create_issue(self, client: GiteaMCPClient) -> None:
        """Test creating an issue."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1, "number": 1})
        )

        params = CreateIssueParams(
            owner="owner",
            repo="repo",
            title="Test Issue",
            body="Test body",
            labels=["bug"],
            assignees=["user1"],
        )
        result = await client.create_issue(params)

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "issue_write",
            {
                "owner": "owner",
                "repo": "repo",
                "title": "Test Issue",
                "body": "Test body",
                "labels": ["bug"],
                "assignees": ["user1"],
            },
        )

    @pytest.mark.asyncio
    async def test_comment_issue(self, client: GiteaMCPClient) -> None:
        """Test commenting on an issue."""
        client._call_tool = AsyncMock(return_value=MCPToolResult(success=True, data={"id": 1}))

        result = await client.comment_issue("owner", "repo", 1, "Test comment")

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "issue_write",
            {"owner": "owner", "repo": "repo", "number": 1, "body": "Test comment"},
        )

    # Pull Request operations tests
    @pytest.mark.asyncio
    async def test_list_pull_requests(self, client: GiteaMCPClient) -> None:
        """Test listing pull requests."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"pull_requests": [{"id": 1}, {"id": 2}]})
        )

        result = await client.list_pull_requests("owner", "repo", "open", 1, 20)

        assert result.success is True
        assert result.data is not None
        assert "pull_requests" in result.data
        assert len(result.data["pull_requests"]) == EXPECTED_TOOL_COUNT
        client._call_tool.assert_called_once_with(
            "list_pull_requests",
            {"owner": "owner", "repo": "repo", "state": "open", "page": 1, "limit": 20},
        )

    @pytest.mark.asyncio
    async def test_get_pull_request(self, client: GiteaMCPClient) -> None:
        """Test getting a pull request."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1, "number": 1})
        )

        result = await client.get_pull_request("owner", "repo", 1)

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "pull_request_read",
            {"owner": "owner", "repo": "repo", "number": 1},
        )

    @pytest.mark.asyncio
    async def test_create_pull_request(self, client: GiteaMCPClient) -> None:
        """Test creating a pull request."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1, "number": 1})
        )

        params = CreatePullRequestParams(
            owner="owner",
            repo="repo",
            title="Test PR",
            body="Test body",
            head="feature-branch",
            base="main",
            draft=False,
        )
        result = await client.create_pull_request(params)

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "pull_request_write",
            {
                "owner": "owner",
                "repo": "repo",
                "title": "Test PR",
                "body": "Test body",
                "head": "feature-branch",
                "base": "main",
                "draft": False,
            },
        )

    @pytest.mark.asyncio
    async def test_create_branch(self, client: GiteaMCPClient) -> None:
        """Test creating a branch via draft PR."""
        client._call_tool = AsyncMock(return_value=MCPToolResult(success=True, data={"id": 1}))

        result = await client.create_branch("owner", "repo", "new-branch", "main")

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "pull_request_write",
            {
                "owner": "owner",
                "repo": "repo",
                "title": "Branch: new-branch",
                "body": "Creating branch new-branch from main",
                "head": "new-branch",
                "base": "main",
                "draft": True,
            },
        )

    def test_parse_issue(self, client: GiteaMCPClient) -> None:
        """Test parsing issue data."""
        data: dict[str, Any] = {
            "id": 1,
            "number": TEST_ISSUE_NUMBER,
            "title": "Test Issue",
            "body": "Test body",
            "state": "open",
            "labels": [{"name": "bug"}, {"name": "help-wanted"}],
            "assignees": [{"login": "user1"}, {"login": "user2"}],
            "user": {"login": "author"},
            "repository": {"full_name": "owner/repo"},
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-02T00:00:00Z",
            "html_url": "http://gitea/owner/repo/issues/42",
        }

        issue = client.parse_issue(data)

        assert isinstance(issue, Issue)
        assert issue.id == 1
        assert issue.number == TEST_ISSUE_NUMBER
        assert issue.title == "Test Issue"
        assert issue.body == "Test body"
        assert issue.state == IssueState.OPEN
        assert issue.labels == ["bug", "help-wanted"]
        assert issue.assignees == ["user1", "user2"]
        assert issue.author == "author"
        assert issue.repository == "owner/repo"
        assert issue.url == "http://gitea/owner/repo/issues/42"

    def test_parse_issue_with_none_values(self, client: GiteaMCPClient) -> None:
        """Test parsing issue data with None values."""
        data: dict[str, Any] = {
            "id": 1,
            "number": TEST_ISSUE_NUMBER,
            "title": "Test Issue",
            "body": None,
            "state": "closed",
            "labels": None,
            "assignees": None,
            "user": None,
            "repository": None,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-02T00:00:00Z",
            "html_url": "http://gitea/owner/repo/issues/42",
        }

        issue = client.parse_issue(data)

        assert issue.body is None
        assert issue.labels == []
        assert issue.assignees == []
        assert issue.author == ""
        assert issue.repository == ""

    def test_parse_pull_request(self, client: GiteaMCPClient) -> None:
        """Test parsing pull request data."""
        data: dict[str, Any] = {
            "id": 1,
            "number": TEST_PR_NUMBER,
            "title": "Test PR",
            "body": "Test body",
            "state": "open",
            "head": {"ref": "feature-branch"},
            "base": {"ref": "main", "repo": {"full_name": "owner/repo"}},
            "user": {"login": "author"},
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-02T00:00:00Z",
            "merged_at": "2024-01-03T00:00:00Z",
            "html_url": "http://gitea/owner/repo/pulls/5",
            "draft": False,
        }

        pr = client.parse_pull_request(data)

        assert isinstance(pr, PullRequest)
        assert pr.id == 1
        assert pr.number == TEST_PR_NUMBER
        assert pr.title == "Test PR"
        assert pr.body == "Test body"
        assert pr.state == PRState.OPEN
        assert pr.head_branch == "feature-branch"
        assert pr.base_branch == "main"
        assert pr.author == "author"
        assert pr.repository == "owner/repo"
        # merged_at should be parsed to datetime
        assert pr.merged_at is not None
        assert pr.url == "http://gitea/owner/repo/pulls/5"
        assert pr.draft is False

    def test_parse_pull_request_with_none_values(self, client: GiteaMCPClient) -> None:
        """Test parsing pull request data with None values."""
        data: dict[str, Any] = {
            "id": 1,
            "number": TEST_PR_NUMBER,
            "title": "Test PR",
            "body": None,
            "state": "merged",
            "head": None,
            "base": None,
            "user": None,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-02T00:00:00Z",
            "merged_at": None,
            "html_url": "http://gitea/owner/repo/pulls/5",
            "draft": False,
        }

        pr = client.parse_pull_request(data)

        assert pr.body is None
        assert pr.head_branch == ""
        assert pr.base_branch == "main"
        assert pr.author == ""
        assert pr.repository == ""
        assert pr.merged_at is None
        assert pr.draft is False
        assert pr.number == TEST_PR_NUMBER
