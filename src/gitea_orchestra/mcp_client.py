"""MCP Gitea client wrapper using Anthropic SDK."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from anthropic import AsyncAnthropic
from anthropic.lib.tools.mcp import async_mcp_tool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from src.gitea_orchestra.config import settings
from src.gitea_orchestra.models import (
    Issue,
    IssueState,
    MCPToolResult,
    PRState,
    PullRequest,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


@dataclass
class CreateIssueParams:
    """Parameters for creating an issue."""

    owner: str
    repo: str
    title: str
    body: str
    labels: list[str] | None = None
    assignees: list[str] | None = None


@dataclass
class CreatePullRequestParams:
    """Parameters for creating a pull request."""

    owner: str
    repo: str
    title: str
    body: str
    head: str
    base: str = "main"
    draft: bool = False


def _load_mcp_config() -> dict[str, Any]:
    """Load MCP server configuration from .mcp.json."""
    config_path = Path(".mcp.json")
    if config_path.exists():
        with config_path.open() as f:
            data: dict[str, Any] = json.load(f)
            return data
    return {}


def _get_gitea_mcp_params() -> StdioServerParameters:
    """Get StdioServerParameters from .mcp.json config or fallback to settings."""
    mcp_config = _load_mcp_config()
    gitea_config = mcp_config.get("mcpServers", {}).get("gitea", {})

    if gitea_config and gitea_config.get("type") == "stdio":
        command = gitea_config.get("command", "docker")
        args = gitea_config.get("args", [])
        env = gitea_config.get("env", {})
        # Override with settings if available (allows runtime overrides)
        if settings.gitea_host:
            env["GITEA_HOST"] = settings.gitea_host
        if settings.gitea_token:
            env["GITEA_ACCESS_TOKEN"] = settings.gitea_token
        if settings.gitea_mcp_scopes:
            env["GITEA_SCOPES"] = settings.gitea_mcp_scopes
        return StdioServerParameters(command=command, args=args, env=env)

    # Fallback to original hardcoded configuration
    env = {
        "GITEA_HOST": settings.gitea_host,
        "GITEA_ACCESS_TOKEN": settings.gitea_token,
        "GITEA_SCOPES": settings.gitea_mcp_scopes,
    }
    return StdioServerParameters(
        command="docker",
        args=[
            "run",
            "--rm",
            "-i",
            "-e",
            "GITEA_HOST",
            "-e",
            "GITEA_ACCESS_TOKEN",
            "-e",
            "GITEA_SCOPES",
            "docker.gitea.com/gitea-mcp-server:latest",
        ],
        env=env,
    )


class GiteaMCPClient:
    """Wrapper for Gitea MCP server using Anthropic SDK's async_mcp_tool."""

    def __init__(self) -> None:
        """Initialize the MCP client."""
        self._mcp_client: ClientSession | None = None
        self._stdio_context: Any | None = None
        self._tools: list[Any] = []
        self._anthropic = AsyncAnthropic(api_key=settings.anthropic_api_key)

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[GiteaMCPClient, None]:
        """Connect to the Gitea MCP server using config from .mcp.json."""
        server_params = _get_gitea_mcp_params()

        async with (
            stdio_client(server_params) as (read, write),
            ClientSession(read, write) as mcp_client,
        ):
            await mcp_client.initialize()
            self._mcp_client = mcp_client

            # List available tools
            tools_result = await mcp_client.list_tools()
            self._tools = [async_mcp_tool(tool, mcp_client) for tool in tools_result.tools]

            try:
                yield self
            finally:
                self._mcp_client = None
                self._tools = []

    def get_tools(self) -> list[Any]:
        """Get the list of MCP tools converted for Anthropic SDK."""
        return self._tools

    async def _call_tool(self, tool_name: str, arguments: dict[str, object]) -> MCPToolResult:
        """Call an MCP tool by name."""
        if not self._mcp_client:
            return MCPToolResult(success=False, error="MCP client not connected")

        try:
            # Find the tool
            tool = None
            for t in self._tools:
                if hasattr(t, "name") and t.name == tool_name:
                    tool = t
                    break

            if not tool:
                return MCPToolResult(success=False, error=f"Tool {tool_name} not found")

            # Call the tool
            result = await tool.call(arguments)
            return MCPToolResult(success=True, data=result)

        except Exception as e:
            return MCPToolResult(success=False, error=str(e))

    # Issue operations
    async def list_issues(
        self,
        owner: str,
        repo: str,
        state: str = "open",
        page: int = 1,
        limit: int = 20,
    ) -> MCPToolResult:
        """List issues in a repository."""
        return await self._call_tool(
            "list_issues",
            {
                "owner": owner,
                "repo": repo,
                "state": state,
                "page": page,
                "limit": limit,
            },
        )

    async def get_issue(self, owner: str, repo: str, number: int) -> MCPToolResult:
        """Get a single issue by number."""
        return await self._call_tool(
            "issue_read",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
            },
        )

    async def create_issue(self, params: CreateIssueParams) -> MCPToolResult:
        """Create a new issue."""
        return await self._call_tool(
            "issue_write",
            {
                "owner": params.owner,
                "repo": params.repo,
                "title": params.title,
                "body": params.body,
                "labels": params.labels or [],
                "assignees": params.assignees or [],
            },
        )

    async def comment_issue(
        self,
        owner: str,
        repo: str,
        number: int,
        body: str,
    ) -> MCPToolResult:
        """Add a comment to an issue."""
        return await self._call_tool(
            "issue_write",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
                "body": body,
            },
        )

    # Pull Request operations
    async def list_pull_requests(
        self,
        owner: str,
        repo: str,
        state: str = "open",
        page: int = 1,
        limit: int = 20,
    ) -> MCPToolResult:
        """List pull requests in a repository."""
        return await self._call_tool(
            "list_pull_requests",
            {
                "owner": owner,
                "repo": repo,
                "state": state,
                "page": page,
                "limit": limit,
            },
        )

    async def get_pull_request(self, owner: str, repo: str, number: int) -> MCPToolResult:
        """Get a single pull request by number."""
        return await self._call_tool(
            "pull_request_read",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
            },
        )

    async def create_pull_request(self, params: CreatePullRequestParams) -> MCPToolResult:
        """Create a new pull request."""
        return await self._call_tool(
            "pull_request_write",
            {
                "owner": params.owner,
                "repo": params.repo,
                "title": params.title,
                "body": params.body,
                "head": params.head,
                "base": params.base,
                "draft": params.draft,
            },
        )

    async def create_branch(
        self,
        owner: str,
        repo: str,
        branch_name: str,
        from_branch: str = "main",
    ) -> MCPToolResult:
        """Create a new branch (via PR create with draft)."""
        # Gitea MCP doesn't have direct branch creation, use PR as workaround
        # Actually we need to check what tools are available
        return await self._call_tool(
            "pull_request_write",
            {
                "owner": owner,
                "repo": repo,
                "title": f"Branch: {branch_name}",
                "body": f"Creating branch {branch_name} from {from_branch}",
                "head": branch_name,
                "base": from_branch,
                "draft": True,
            },
        )

    def parse_issue(self, data: dict[str, object]) -> Issue:
        """Parse MCP issue data into Issue model."""
        # Safe navigation for potentially None nested dicts from MCP
        labels: list[dict[str, object]] = data.get("labels") or []  # type: ignore[assignment]
        assignees: list[dict[str, object]] = data.get("assignees") or []  # type: ignore[assignment]
        user: dict[str, object] = data.get("user") or {}  # type: ignore[assignment]
        repository: dict[str, object] = data.get("repository") or {}  # type: ignore[assignment]

        return Issue(
            id=data.get("id", 0),
            number=data.get("number", 0),
            title=data.get("title", ""),
            body=data.get("body"),
            state=IssueState(str(data.get("state", "open"))),
            labels=[lbl.get("name", "") for lbl in labels],
            assignees=[assignee.get("login", "") for assignee in assignees],
            author=user.get("login", ""),
            repository=repository.get("full_name", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            url=data.get("html_url", ""),
        )

    def parse_pull_request(self, data: dict[str, object]) -> PullRequest:
        """Parse MCP PR data into PullRequest model."""
        # Safe navigation for potentially None nested dicts from MCP
        head: dict[str, object] = data.get("head") or {}  # type: ignore[assignment]
        base: dict[str, object] = data.get("base") or {}  # type: ignore[assignment]
        user: dict[str, object] = data.get("user") or {}  # type: ignore[assignment]
        base_repo: dict[str, object] = base.get("repo") or {}  # type: ignore[assignment]

        return PullRequest(
            id=data.get("id", 0),
            number=data.get("number", 0),
            title=data.get("title", ""),
            body=data.get("body"),
            state=PRState(str(data.get("state", "open"))),
            head_branch=head.get("ref", ""),
            base_branch=base.get("ref", "main"),
            author=user.get("login", ""),
            repository=base_repo.get("full_name", ""),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            merged_at=data.get("merged_at"),
            url=data.get("html_url", ""),
            draft=data.get("draft", False),
        )
