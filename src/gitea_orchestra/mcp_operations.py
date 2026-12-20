"""MCP tool operations for Gitea Orchestra.

Provides methods for calling MCP tools for issues, PRs, and file operations.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from src.gitea_orchestra.mcp_tool_permissions import (
    ROLE_TOOLS_APPLY,
    ROLE_TOOLS_PROPOSE,
)
from src.gitea_orchestra.models import MCPToolResult

if TYPE_CHECKING:
    from src.gitea_orchestra.mcp_params import MCPParams


class GiteaMCPOperations:
    """Mixin class providing MCP tool operations for issues, PRs, and files."""

    _mcp_client: Any = None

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
        """Get the list of MCP tools converted for Anthropic SDK (filtered)."""
        return self._tools

    def get_all_tools(self) -> list[Any]:
        """Get all available tools (unfiltered)."""
        return self._all_tools

    @staticmethod
    def tool_call_result(result: Any) -> str:
        """Extract a JSON string from an MCP tool call result.

        The MCP ``CallToolResult.content`` is a list of ``TextContent`` blocks
        whose ``text`` is a JSON string. Returns the first content block's text
        or ``"ok"`` when there is no content.
        """
        content = getattr(result, "content", None)
        if content:
            for block in content:
                text = getattr(block, "text", None)
                if text:
                    return str(text)
        return "ok"

    async def _call_tool(self, tool_name: str, arguments: dict[str, object]) -> MCPToolResult:
        """Call an MCP tool by name. Returns MCPToolResult with success/data/error.

        Searches both filtered and all tools so that apply-mode tools are
        reachable even when not in the filtered set.
        """
        if not self._mcp_client:
            return MCPToolResult(success=False, error="MCP client not connected")

        try:
            tool = None
            for t in list(self._all_tools) + list(self._tools):
                if hasattr(t, "name") and t.name == tool_name:
                    tool = t
                    break

            if not tool:
                return MCPToolResult(success=False, error=f"Tool {tool_name} not found")
        except Exception as e:
            return MCPToolResult(success=False, error=str(e))

        try:
            result = await tool.call(arguments)
            # Parse JSON response properly
            if hasattr(result, "content") and result.content:
                # Handle list of TextContent blocks
                text_blocks = [block for block in result.content if hasattr(block, "text")]
                if text_blocks:
                    first_text = text_blocks[0].text
                    try:
                        parsed_data = json.loads(first_text)
                        if isinstance(parsed_data, dict):
                            return MCPToolResult(success=True, data=parsed_data)
                        elif isinstance(parsed_data, list) and parsed_data:
                            # For list responses, take first item
                            first_item = parsed_data[0]
                            if isinstance(first_item, dict):
                                return MCPToolResult(success=True, data=first_item)
                    except Exception:
                        pass
                    # Non-JSON text content
                    return MCPToolResult(success=True, data=result)
            elif isinstance(result, dict):
                return MCPToolResult(success=True, data=result)
            else:
                return MCPToolResult(success=True, data=result)
        except Exception as e:
            return MCPToolResult(success=False, error=str(e))
        return MCPToolResult(success=False, error="Unexpected tool call result")

    # Issue operations
    async def list_issues(
        self,
        owner: str,
        repo: str,
        state: str = "open",
        page: int = 1,
        per_page: int = 20,
    ) -> MCPToolResult:
        """List issues in a repository."""
        return await self._call_tool(
            "list_issues",
            {
                "owner": owner,
                "repo": repo,
                "state": state,
                "page": page,
                "per_page": per_page,
            },
        )

    async def get_issue(self, owner: str, repo: str, number: int) -> MCPToolResult:
        """Get a single issue by number."""
        return await self._call_tool(
            "issue_read",
            {
                "method": "get",
                "owner": owner,
                "repo": repo,
                "issue_number": number,
            },
        )

    async def create_issue(self, params: MCPParams.CreateIssueParams) -> MCPToolResult:
        """Create a new issue."""
        args: dict[str, Any] = {
            "method": "create",
            "owner": params.owner,
            "repo": params.repo,
            "title": params.title,
            "body": params.body,
        }
        if params.labels:
            args["labels"] = params.labels
        if params.assignees:
            args["assignees"] = params.assignees
        return await self._call_tool("issue_write", args)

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
                "method": "add_comment",
                "owner": owner,
                "repo": repo,
                "issue_number": number,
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
        per_page: int = 20,
    ) -> MCPToolResult:
        """List pull requests in a repository."""
        return await self._call_tool(
            "list_pull_requests",
            {
                "owner": owner,
                "repo": repo,
                "state": state,
                "page": page,
                "per_page": per_page,
            },
        )

    async def get_pull_request(self, owner: str, repo: str, number: int) -> MCPToolResult:
        """Get a single pull request by number."""
        return await self._call_tool(
            "pull_request_read",
            {
                "method": "get",
                "owner": owner,
                "repo": repo,
                "pull_number": number,
            },
        )

    async def create_pull_request(
        self, params: MCPParams.CreatePullRequestParams
    ) -> MCPToolResult:
        """Create a new pull request."""
        return await self._call_tool(
            "pull_request_write",
            {
                "method": "create",
                "owner": params.owner,
                "repo": params.repo,
                "title": params.title,
                "body": params.body,
                "head": params.head,
                "base": params.base,
                "draft": params.draft,
            },
        )

    async def update_pull_request(
        self, params: MCPParams.UpdatePullRequestParams
    ) -> MCPToolResult:
        """Update a pull request (merge, close, reopen)."""
        pr_number = params.pr_number
        args: dict[str, Any] = {
            "method": "update",
            "owner": params.owner,
            "repo": params.repo,
            "pull_number": pr_number,
        }
        if params.title is not None:
            args["title"] = params.title
        if params.body is not None:
            args["body"] = params.body
        if params.state is not None:
            args["state"] = params.state
        return await self._call_tool("pull_request_write", args)

    async def create_pull_request_review(
        self, params: MCPParams.CreatePullRequestReviewParams
    ) -> MCPToolResult:
        """Create a pull request review."""
        pr_number = params.pr_number
        args: dict[str, Any] = {
            "method": "create",
            "owner": params.owner,
            "repo": params.repo,
            "pull_number": pr_number,
            "state": params.state,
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
        """Get files changed in a pull request."""
        return await self._call_tool(
            "pull_request_read",
            {
                "method": "get_files",
                "owner": owner,
                "repo": repo,
                "pull_number": number,
            },
        )

    async def create_branch(
        self,
        owner: str,
        repo: str,
        name: str,
        base: str = "main",
    ) -> MCPToolResult:
        """Create a new branch using the dedicated branch_write tool."""
        return await self._call_tool(
            "branch_write",
            {
                "method": "create",
                "owner": owner,
                "repo": repo,
                "branch": name,
                "old_branch": base,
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
        """Get file contents from repository."""
        args: dict[str, Any] = {
            "owner": owner,
            "repo": repo,
            "path": path,
        }
        if ref:
            args["ref"] = ref
        return await self._call_tool("get_file_contents", args)

    async def create_or_update_file(
        self, params: MCPParams.CreateOrUpdateFileParams
    ) -> MCPToolResult:
        """Create or update a file in a repository."""
        files: list[dict[str, object]] = [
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

    async def delete_file(self, params: MCPParams.DeleteFileParams) -> MCPToolResult:
        """Delete a file from a repository."""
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
