"""MCP Gitea client wrapper using Anthropic SDK.

Provides role-based tool filtering for Orchestra agents.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from anthropic import AsyncAnthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

from src.config import settings
from src.gitea_orchestra.mcp_operations import GiteaMCPOperations
from src.gitea_orchestra.models import Issue, IssueState, PRState, PullRequest

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


class GiteaMCPClient(GiteaMCPOperations):
    """Wrapper for Gitea MCP server using Anthropic SDK's async_mcp_tool.

    Attributes:
        _mcp_client: The MCP client session.
        _stdio_context: The stdio transport context.
        _tools: Filtered list of available tools.
        _all_tools: All available tools (unfiltered).
        _anthropic: Async Anthropic client.
    """

    def __init__(self) -> None:
        """Initialize the MCP client."""
        super().__init__()
        self._mcp_client: ClientSession | None = None
        self._stdio_context: Any | None = None
        self._anthropic = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    @staticmethod
    def _load_mcp_config() -> dict[str, Any]:
        """Load MCP server configuration from .mcp.json.

        Returns:
            Configuration dictionary, empty if file doesn't exist.
        """
        config_path = Path(".mcp.json")
        if config_path.exists():
            with config_path.open() as f:
                data: dict[str, Any] = json.load(f)
                return data
        return {}

    @staticmethod
    def _get_gitea_mcp_params() -> StdioServerParameters | str:
        """Get StdioServerParameters from .mcp.json config or fallback to settings.

        Returns:
            Configured StdioServerParameters for the Gitea MCP server or SSE URL.
        """
        mcp_config = GiteaMCPClient._load_mcp_config()
        gitea_config = mcp_config.get("mcpServers", {}).get("gitea", {})

        if gitea_config and gitea_config.get("type") == "stdio":
            command = gitea_config.get("command", "docker")
            args = gitea_config.get("args", [])
            env = gitea_config.get("env", {})
            # Override with settings if available (allows runtime overrides)
            if settings.GITEA_URL:
                env["GITEA_HOST"] = settings.GITEA_URL
            if settings.MCP_GITEA_TOKEN:
                env["GITEA_ACCESS_TOKEN"] = settings.MCP_GITEA_TOKEN
            if settings.MCP_GITEA_SCOPES:
                env["GITEA_SCOPES"] = settings.MCP_GITEA_SCOPES
            return StdioServerParameters(command=command, args=args, env=env)

        # Fallback to network MCP server (gitea-mcp service) using Streamable HTTP
        return "http://gitea-mcp:8080/mcp"

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[GiteaMCPClient, None]:
        """Connect to the Gitea MCP server using config from .mcp.json.

        Yields:
            Connected GiteaMCPClient instance.
        """
        server_params = self._get_gitea_mcp_params()

        if isinstance(server_params, str):
            # Use Streamable HTTP client for HTTP-based MCP server
            async with (
                streamable_http_client(server_params) as (read, write),
                ClientSession(read, write) as mcp_client,
            ):
                await mcp_client.initialize()
                self._mcp_client = mcp_client

                # List available tools
                tools_result = await mcp_client.list_tools()
                self._all_tools = [async_mcp_tool(tool, mcp_client) for tool in tools_result.tools]
                self._tools = self._all_tools  # Default to all tools

                try:
                    yield self
                finally:
                    self._mcp_client = None
                    self._tools = []
                    self._all_tools = []
        else:
            # Use stdio client for local MCP server
            async with (
                stdio_client(server_params) as (read, write),
                ClientSession(read, write) as mcp_client,
            ):
                await mcp_client.initialize()
                self._mcp_client = mcp_client

                # List available tools
                tools_result = await mcp_client.list_tools()
                self._all_tools = [async_mcp_tool(tool, mcp_client) for tool in tools_result.tools]
                self._tools = self._all_tools  # Default to all tools

                try:
                    yield self
                finally:
                    self._mcp_client = None
                    self._tools = []
                    self._all_tools = []

    def parse_issue(self, data: dict[str, Any]) -> Issue:
        """Parse issue data from Gitea API response into Issue model.

        Args:
            data: Raw issue data from API.

        Returns:
            Parsed Issue model.
        """
        labels: list[str] = []
        if data.get("labels"):
            labels = [label["name"] for label in data["labels"] if label.get("name") is not None]

        assignees: list[str] = []
        if data.get("assignees"):
            assignees = [
                assignee["login"]
                for assignee in data["assignees"]
                if assignee.get("login") is not None
            ]

        author = ""
        if data.get("user") and data["user"].get("login"):
            author = str(data["user"]["login"])

        repository = ""
        if data.get("repository") and data["repository"].get("full_name"):
            repository = str(data["repository"]["full_name"])

        return Issue(
            id=data.get("id", 0),
            number=data.get("number", 0),
            title=data.get("title", ""),
            body=data.get("body"),
            state=IssueState(str(data.get("state", "open"))),
            labels=labels,
            assignees=assignees,
            author=author,
            repository=repository,
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            url=data.get("html_url", ""),
        )

    def parse_pull_request(self, data: dict[str, Any]) -> PullRequest:
        """Parse pull request data from Gitea API response into PullRequest model.

        Args:
            data: Raw pull request data from API.

        Returns:
            Parsed PullRequest model.
        """
        head_branch = ""
        if data.get("head") and data["head"].get("ref"):
            head_branch = data["head"]["ref"]

        base_branch = "main"
        repository = ""
        if data.get("base") and data["base"].get("ref"):
            base_branch = data["base"]["ref"]
        if data.get("base") and data["base"].get("repo") and data["base"]["repo"].get("full_name"):
            repository = data["base"]["repo"]["full_name"]

        author = ""
        if data.get("user") and data["user"].get("login"):
            author = data["user"]["login"]

        merged_at = None
        if data.get("merged_at"):
            try:
                merged_at = datetime.fromisoformat(data["merged_at"].replace("Z", "+00:00"))
            except Exception:
                merged_at = None

        created_at = datetime.now()
        if data.get("created_at"):
            try:
                created_at = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
            except Exception:
                created_at = datetime.now()

        updated_at = datetime.now()
        if data.get("updated_at"):
            try:
                updated_at = datetime.fromisoformat(data["updated_at"].replace("Z", "+00:00"))
            except Exception:
                updated_at = datetime.now()

        return PullRequest(
            id=data.get("id", 0),
            number=data.get("number", 0),
            title=data.get("title", ""),
            body=data.get("body"),
            state=PRState(data.get("state", "open")),
            head_branch=head_branch,
            base_branch=base_branch,
            author=author,
            repository=repository,
            created_at=created_at,
            updated_at=updated_at,
            merged_at=merged_at,
            url=data.get("html_url", ""),
            draft=data.get("draft", False),
        )
