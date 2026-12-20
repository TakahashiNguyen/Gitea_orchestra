"""MCP Gitea client wrapper using Anthropic SDK.

Provides role-based tool filtering for Orchestra agents.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator

from anthropic import AsyncAnthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp.client.streamable_http import streamable_http_client

from mcp import ClientSession

from src.config import settings
from src.gitea_orchestra.mcp_operations import GiteaMCPOperations
from src.gitea_orchestra.models import Issue, IssueState, PRState, PullRequest


class GiteaMCPClient(GiteaMCPOperations):
    """Wrapper for Gitea MCP server using Anthropic SDK's async_mcp_tool.

    Connects to a streamable-HTTP MCP endpoint configured via
    ``settings.MCP_GITEA_URL`` (default ``http://localhost:8080/mcp``).
    ``connect()`` is re-entrant: calling it while already connected yields the
    existing client instead of opening a duplicate transport.
    """

    def __init__(self) -> None:
        """Initialize the MCP client."""
        super().__init__()
        self._mcp_client: ClientSession | None = None
        self._stdio_context: Any | None = None
        self._anthropic = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    @staticmethod
    def _get_gitea_mcp_params() -> str:
        """Get the Gitea MCP streamable-HTTP endpoint URL.

        Returns:
            MCP server URL string (from ``settings.MCP_GITEA_URL``).
        """
        return settings.MCP_GITEA_URL or "http://localhost:8080/mcp"

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[GiteaMCPClient, None]:
        """Connect to the Gitea MCP server (streamable HTTP).

        Re-entrant: if already connected, yields self without opening a new
        transport.

        Yields:
            Connected GiteaMCPClient instance.
        """
        if self._mcp_client is not None:
            yield self
            return

        server_url = self._get_gitea_mcp_params()
        async with streamable_http_client(server_url) as (read, write):
            async with ClientSession(read, write) as mcp_client:
                await mcp_client.initialize()
                self._mcp_client = mcp_client

                try:
                    tools_result = await mcp_client.list_tools()
                    self._all_tools = [
                        async_mcp_tool(tool, mcp_client) for tool in tools_result.tools
                    ]
                    self._tools = self._all_tools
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
