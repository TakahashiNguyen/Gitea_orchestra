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

from src.config import settings
from src.gitea_orchestra.mcp_tool_permissions import (
    ROLE_TOOLS_APPLY,
    ROLE_TOOLS_PROPOSE,
)
from src.gitea_orchestra.models import Issue, IssueState, MCPToolResult, PRState, PullRequest

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from src.gitea_orchestra.mcp_params import (
        CreateIssueParams,
        CreateOrUpdateFileParams,
        CreatePullRequestParams,
        CreatePullRequestReviewParams,
        DeleteFileParams,
        UpdatePullRequestParams,
    )


def _get_gitea_mcp_params() -> StdioServerParameters:
    """Get StdioServerParameters from .mcp.json config or fallback to settings.

    Returns:
        Configured StdioServerParameters for the Gitea MCP server.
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

    # Fallback to original hardcoded configuration
    env = {
        "GITEA_HOST": settings.GITEA_URL,
        "GITEA_ACCESS_TOKEN": settings.MCP_GITEA_TOKEN or "",
        "GITEA_SCOPES": settings.MCP_GITEA_SCOPES,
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


if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


class GiteaMCPClient:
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
        self._mcp_client: ClientSession | None = None
        self._stdio_context: Any | None = None
        self._tools: list[Any] = []
        self._all_tools: list[Any] = []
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
    def _get_gitea_mcp_params() -> StdioServerParameters:
        """Get StdioServerParameters from .mcp.json config or fallback to settings.

        Returns:
            Configured StdioServerParameters for the Gitea MCP server.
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

        # Fallback to original hardcoded configuration
        env = {
            "GITEA_HOST": settings.GITEA_URL,
            "GITEA_ACCESS_TOKEN": settings.MCP_GITEA_TOKEN or "",
            "GITEA_SCOPES": settings.MCP_GITEA_SCOPES,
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

    @asynccontextmanager
    async def connect(self) -> AsyncGenerator[GiteaMCPClient, None]:
        """Connect to the Gitea MCP server using config from .mcp.json.

        Yields:
            Connected GiteaMCPClient instance.
        """
        server_params = self._get_gitea_mcp_params()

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

    def filter_tools_for_role(self, role: str, mode: str = "propose") -> None:
        """Filter available tools based on role and mode (propose/apply).

        Args:
            role: Agent role (architect, coder, reviewer, devops, security).
            mode: Operation mode ("propose", "apply", or "all").
        """
        if mode == "propose":
            allowed_tool_names = ROLE_TOOLS_PROPOSE.get(role, [])
        elif mode == "apply":
            allowed_tool_names = ROLE_TOOLS_APPLY.get(role, [])
        else:  # "all" mode
            propose_tools = ROLE_TOOLS_PROPOSE.get(role, [])
            apply_tools = ROLE_TOOLS_APPLY.get(role, [])
            allowed_tool_names = list(set(propose_tools + apply_tools))

        self._tools = [
            tool
            for tool in self._all_tools
            if hasattr(tool, "name") and tool.name in allowed_tool_names
        ]

    def get_tools(self) -> list[Any]:
        """Get the list of MCP tools converted for Anthropic SDK (filtered).

        Returns:
            List of filtered tools.
        """
        return self._tools

    def get_all_tools(self) -> list[Any]:
        """Get all available tools (unfiltered).

        Returns:
            List of all tools.
        """
        return self._all_tools

    async def _call_tool(self, tool_name: str, arguments: dict[str, object]) -> MCPToolResult:
        """Call an MCP tool by name. Returns MCPToolResult with success/data/error.

        Args:
            tool_name: Name of the tool to call.
            arguments: Tool arguments.

        Returns:
            MCPToolResult with success status, data, or error.
        """
        if not self._mcp_client:
            return MCPToolResult(success=False, error="MCP client not connected")

        try:
            # Find the tool in filtered tools (not all tools)
            tool = None
            for t in self._tools:
                if hasattr(t, "name") and t.name == tool_name:
                    tool = t
                    break

            if not tool:
                return MCPToolResult(success=False, error=f"Tool {tool_name} not found")

        except Exception as e:
            return MCPToolResult(success=False, error=str(e))

        try:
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
        """List issues in a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            state: Issue state filter.
            page: Page number.
            limit: Items per page.

        Returns:
            Tool call result.
        """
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
        """Get a single issue by number.

        Args:
            owner: Repository owner.
            repo: Repository name.
            number: Issue number.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "issue_read",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
            },
        )

    async def create_issue(self, params: CreateIssueParams) -> MCPToolResult:
        """Create a new issue.

        Args:
            params: Issue creation parameters.

        Returns:
            Tool call result.
        """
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
        """Add a comment to an issue.

        Args:
            owner: Repository owner.
            repo: Repository name.
            number: Issue number.
            body: Comment body.

        Returns:
            Tool call result.
        """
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
        """List pull requests in a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            state: PR state filter.
            page: Page number.
            limit: Items per page.

        Returns:
            Tool call result.
        """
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
        """Get a single pull request by number.

        Args:
            owner: Repository owner.
            repo: Repository name.
            number: PR number.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "pull_request_read",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
            },
        )

    async def create_pull_request(self, params: CreatePullRequestParams) -> MCPToolResult:
        """Create a new pull request.

        Args:
            params: PR creation parameters.

        Returns:
            Tool call result.
        """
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

    async def update_pull_request(self, params: UpdatePullRequestParams) -> MCPToolResult:
        """Update a pull request (merge, close, reopen).

        Args:
            params: PR update parameters.

        Returns:
            Tool call result.
        """
        args: dict[str, Any] = {
            "owner": params.owner,
            "repo": params.repo,
            "number": params.number,
        }
        if params.title is not None:
            args["title"] = params.title
        if params.body is not None:
            args["body"] = params.body
        if params.state is not None:
            args["state"] = params.state
        return await self._call_tool("pull_request_write", args)

    async def create_pull_request_review(
        self, params: CreatePullRequestReviewParams
    ) -> MCPToolResult:
        """Create a pull request review.

        Args:
            params: Review creation parameters.

        Returns:
            Tool call result.
        """
        args: dict[str, Any] = {
            "owner": params.owner,
            "repo": params.repo,
            "number": params.number,
            "event": params.event,  # APPROVE, REQUEST_CHANGES, COMMENT
            "body": params.body,
        }
        if params.comments:
            args["comments"] = params.comments
        return await self._call_tool("pull_request_review_write", args)

    async def get_files(
        self,
        owner: str,
        repo: str,
        number: int,
    ) -> MCPToolResult:
        """Get files changed in a pull request.

        Args:
            owner: Repository owner.
            repo: Repository name.
            number: PR number.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "pull_request_read",
            {
                "owner": owner,
                "repo": repo,
                "number": number,
            },
        )

    async def create_branch(
        self,
        owner: str,
        repo: str,
        name: str,
        base: str = "main",
    ) -> MCPToolResult:
        """Create a new branch (via draft pull request).

        Args:
            owner: Repository owner.
            repo: Repository name.
            name: New branch name.
            base: Base branch name.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "pull_request_write",
            {
                "owner": owner,
                "repo": repo,
                "title": f"Branch: {name}",
                "body": f"Creating branch {name} from {base}",
                "head": name,
                "base": base,
                "draft": True,
            },
        )

    # File operations
    async def get_file_contents(
        self,
        owner: str,
        repo: str,
        path: str,
        ref: str | None = None,
    ) -> MCPToolResult:
        """Get file contents from repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            path: File path.
            ref: Optional git ref.

        Returns:
            Tool call result.
        """
        args: dict[str, Any] = {
            "owner": owner,
            "repo": repo,
            "path": path,
        }
        if ref:
            args["ref"] = ref
        return await self._call_tool("get_file_contents", args)

    async def get_repository_tree(
        self,
        owner: str,
        repo: str,
        tree_sha: str,
        recursive: bool = True,
    ) -> MCPToolResult:
        """Get repository file tree.

        Args:
            owner: Repository owner.
            repo: Repository name.
            tree_sha: Tree SHA.
            recursive: Whether to recurse.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "get_repository_tree",
            {
                "owner": owner,
                "repo": repo,
                "tree_sha": tree_sha,
                "recursive": recursive,
            },
        )

    async def create_or_update_file(self, params: CreateOrUpdateFileParams) -> MCPToolResult:
        """Create or update a file in a repository.

        Args:
            params: File creation/update parameters.

        Returns:
            Tool call result.
        """
        files = [
            {
                "path": params.path,
                "content": params.content,
            }
        ]
        if params.sha:
            files[0]["sha"] = params.sha

        return await self._call_tool(
            "create_or_update_file",
            {
                "owner": params.owner,
                "repo": params.repo,
                "message": params.message,
                "branch_name": params.branch_name,
                "files": files,
            },
        )

    async def delete_file(self, params: DeleteFileParams) -> MCPToolResult:
        """Delete a file from a repository.

        Args:
            params: File deletion parameters.

        Returns:
            Tool call result.
        """
        return await self._call_tool(
            "delete_file",
            {
                "owner": params.owner,
                "repo": params.repo,
                "path": params.path,
                "message": params.message,
                "branch_name": params.branch_name,
                "sha": params.sha,
            },
        )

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
