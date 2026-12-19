"""MCP tool operations for Gitea Orchestra.

Provides methods for calling MCP tools for issues, PRs, and file operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.gitea_orchestra.mcp_tool_permissions import (
    ROLE_TOOLS_APPLY,
    ROLE_TOOLS_PROPOSE,
)
from src.gitea_orchestra.models import MCPToolResult

if TYPE_CHECKING:
    from mcp import ClientSession

    from src.gitea_orchestra.mcp_params import (
        CreateIssueParams,
        CreateOrUpdateFileParams,
        CreatePullRequestParams,
        CreatePullRequestReviewParams,
        DeleteFileParams,
        UpdatePullRequestParams,
    )


class GiteaMCPOperations:
    """Mixin class providing MCP tool operations for issues, PRs, and files."""

    _mcp_client: ClientSession | None = None

    def __init__(self) -> None:
        """Initialize the MCP operations."""
        self._tools: list[Any] = []
        self._all_tools: list[Any] = []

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
