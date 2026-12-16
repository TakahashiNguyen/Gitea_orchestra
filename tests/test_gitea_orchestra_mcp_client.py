"""Tests for Gitea Orchestra MCP Client."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.gitea_orchestra.mcp_client import (
    GiteaMCPClient,
    CreateIssueParams,
    CreatePullRequestParams,
    _get_gitea_mcp_params,
    _load_mcp_config,
)
from src.gitea_orchestra.models import (
    Issue,
    IssueState,
    MCPToolResult,
    PRState,
    PullRequest,
)


class TestMCPClientConfig:
    """Tests for MCP client configuration functions."""

    def test_load_mcp_config_file_exists(self):
        """Test loading MCP config from existing file."""
        with patch.object(Path, "exists", return_value=True):
            with patch.object(Path, "open") as mock_open:
                mock_open.return_value.__enter__.return_value.read.return_value = (
                    '{"mcpServers": {"gitea": {"type": "stdio", "command": "test-cmd", "args": ["arg1"]}}}'
                )
                config = _load_mcp_config()

                assert "mcpServers" in config
                assert config["mcpServers"]["gitea"]["command"] == "test-cmd"

    def test_load_mcp_config_file_not_exists(self):
        """Test loading MCP config when file doesn't exist."""
        with patch.object(Path, "exists", return_value=False):
            config = _load_mcp_config()
            assert config == {}

    def test_get_gitea_mcp_params_from_config(self):
        """Test getting MCP params from config."""
        with patch("src.gitea_orchestra.mcp_client._load_mcp_config") as mock_load:
            mock_load.return_value = {
                "mcpServers": {
                    "gitea": {
                        "type": "stdio",
                        "command": "custom-cmd",
                        "args": ["arg1", "arg2"],
                        "env": {"CUSTOM_ENV": "value"},
                    }
                }
            }
            with patch("src.gitea_orchestra.mcp_client.settings") as mock_settings:
                mock_settings.gitea_host = "http://gitea"
                mock_settings.gitea_token = "token"
                mock_settings.gitea_mcp_scopes = "all"

                params = _get_gitea_mcp_params()

                assert params.command == "custom-cmd"
                assert params.args == ["arg1", "arg2"]
                assert params.env["CUSTOM_ENV"] == "value"
                assert params.env["GITEA_HOST"] == "http://gitea"
                assert params.env["GITEA_ACCESS_TOKEN"] == "token"
                assert params.env["GITEA_SCOPES"] == "all"

    def test_get_gitea_mcp_params_fallback(self):
        """Test fallback to default MCP params."""
        with patch("src.gitea_orchestra.mcp_client._load_mcp_config") as mock_load:
            mock_load.return_value = {}
            with patch("src.gitea_orchestra.mcp_client.settings") as mock_settings:
                mock_settings.gitea_host = "http://gitea"
                mock_settings.gitea_token = "token"
                mock_settings.gitea_mcp_scopes = "all"

                params = _get_gitea_mcp_params()

                assert params.command == "docker"
                assert "run" in params.args
                assert "--rm" in params.args
                assert params.env["GITEA_HOST"] == "http://gitea"
                assert params.env["GITEA_ACCESS_TOKEN"] == "token"
                assert params.env["GITEA_SCOPES"] == "all"


class TestGiteaMCPClient:
    """Tests for GiteaMCPClient."""

    @pytest.fixture
    def mock_anthropic(self):
        """Mock AsyncAnthropic."""
        with patch("src.gitea_orchestra.mcp_client.AsyncAnthropic") as mock:
            yield mock

    @pytest.fixture
    def client(self, mock_anthropic):
        """Create a GiteaMCPClient instance."""
        return GiteaMCPClient()

    def test_client_initialization(self, client, mock_anthropic):
        """Test client initialization."""
        assert client._mcp_client is None
        assert client._stdio_context is None
        assert client._tools == []
        assert client._anthropic is not None
        mock_anthropic.assert_called_once()

    @pytest.mark.asyncio
    async def test_connect_context_manager(self, client):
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
                        mock_tool.side_effect = lambda t, c: MagicMock(name=t.name)

                        async with client.connect() as connected_client:
                            assert connected_client == client
                            assert client._mcp_client == mock_mcp_client
                            assert len(client._tools) == 2

    @pytest.mark.asyncio
    async def test_get_tools(self, client):
        """Test getting tools."""
        mock_tool1 = MagicMock()
        mock_tool2 = MagicMock()
        client._tools = [mock_tool1, mock_tool2]

        tools = client.get_tools()

        assert tools == [mock_tool1, mock_tool2]

    @pytest.mark.asyncio
    async def test_call_tool_not_connected(self, client):
        """Test calling tool when not connected."""
        result = await client._call_tool("test_tool", {})

        assert result.success is False
        assert result.error == "MCP client not connected"

    @pytest.mark.asyncio
    async def test_call_tool_not_found(self, client):
        """Test calling tool that doesn't exist."""
        client._mcp_client = MagicMock()
        client._tools = []

        result = await client._call_tool("nonexistent", {})

        assert result.success is False
        assert "not found" in result.error

    @pytest.mark.asyncio
    async def test_call_tool_success(self, client):
        """Test calling tool successfully."""
        client._mcp_client = MagicMock()
        mock_tool = MagicMock()
        mock_tool.name = "test_tool"
        mock_tool.call = AsyncMock(return_value={"result": "success"})
        client._tools = [mock_tool]

        result = await client._call_tool("test_tool", {"arg": "value"})

        assert result.success is True
        assert result.data == {"result": "success"}
        mock_tool.call.assert_called_once_with({"arg": "value"})

    @pytest.mark.asyncio
    async def test_call_tool_exception(self, client):
        """Test calling tool with exception."""
        client._mcp_client = MagicMock()
        mock_tool = MagicMock()
        mock_tool.name = "test_tool"
        mock_tool.call = AsyncMock(side_effect=Exception("Tool error"))
        client._tools = [mock_tool]

        result = await client._call_tool("test_tool", {"arg": "value"})

        assert result.success is False
        assert "Tool error" in result.error

    # Issue operations tests
    @pytest.mark.asyncio
    async def test_list_issues(self, client):
        """Test listing issues."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"issues": [{"id": 1}, {"id": 2}]})
        )

        result = await client.list_issues("owner", "repo", "open", 1, 20)

        assert result.success is True
        assert result.data is not None
        assert "issues" in result.data
        assert len(result.data["issues"]) == 2
        client._call_tool.assert_called_once_with(
            "list_issues",
            {"owner": "owner", "repo": "repo", "state": "open", "page": 1, "limit": 20},
        )

    @pytest.mark.asyncio
    async def test_get_issue(self, client):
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
    async def test_create_issue(self, client):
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
    async def test_comment_issue(self, client):
        """Test commenting on an issue."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1})
        )

        result = await client.comment_issue("owner", "repo", 1, "Test comment")

        assert result.success is True
        client._call_tool.assert_called_once_with(
            "issue_write",
            {"owner": "owner", "repo": "repo", "number": 1, "body": "Test comment"},
        )

    # Pull Request operations tests
    @pytest.mark.asyncio
    async def test_list_pull_requests(self, client):
        """Test listing pull requests."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"pull_requests": [{"id": 1}, {"id": 2}]})
        )

        result = await client.list_pull_requests("owner", "repo", "open", 1, 20)

        assert result.success is True
        assert result.data is not None
        assert "pull_requests" in result.data
        assert len(result.data["pull_requests"]) == 2
        client._call_tool.assert_called_once_with(
            "list_pull_requests",
            {"owner": "owner", "repo": "repo", "state": "open", "page": 1, "limit": 20},
        )

    @pytest.mark.asyncio
    async def test_get_pull_request(self, client):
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
    async def test_create_pull_request(self, client):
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
    async def test_create_branch(self, client):
        """Test creating a branch via draft PR."""
        client._call_tool = AsyncMock(
            return_value=MCPToolResult(success=True, data={"id": 1})
        )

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

    def test_parse_issue(self, client):
        """Test parsing issue data."""
        data = {
            "id": 1,
            "number": 42,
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
        assert issue.number == 42
        assert issue.title == "Test Issue"
        assert issue.body == "Test body"
        assert issue.state == IssueState.OPEN
        assert issue.labels == ["bug", "help-wanted"]
        assert issue.assignees == ["user1", "user2"]
        assert issue.author == "author"
        assert issue.repository == "owner/repo"
        assert issue.url == "http://gitea/owner/repo/issues/42"

    def test_parse_issue_with_none_values(self, client):
        """Test parsing issue data with None values."""
        data = {
            "id": 1,
            "number": 42,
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

    def test_parse_pull_request(self, client):
        """Test parsing pull request data."""
        data = {
            "id": 1,
            "number": 5,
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
        assert pr.number == 5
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

    def test_parse_pull_request_with_none_values(self, client):
        """Test parsing pull request data with None values."""
        data = {
            "id": 1,
            "number": 5,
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
        assert pr.number == 5