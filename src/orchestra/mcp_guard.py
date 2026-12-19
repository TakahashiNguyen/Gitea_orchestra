"""Runtime MCP tool guard for Orchestra agents.

Enforces role x mode permissions at the Python wrapper level, independent of
what the MCP server exposes. Write tools (issue_write, pull_request_write, ...)
select their operation via a `method` parameter, so the guard parses tool input
and hard-blocks forbidden tools/methods before any call reaches the server.
"""

from __future__ import annotations

import fnmatch
from typing import Any

from src.orchestra.constants import FORBIDDEN_TOOLS, MCP_TOOLS_APPLY, MCP_TOOLS_PROPOSE

# Methods on write tools that perform forbidden operations
# (matches FORBIDDEN_TOOLS intent: no issue creation/deletion, no PR merges,
# no branch/repo deletion).
FORBIDDEN_METHODS: dict[str, tuple[str, ...]] = {
    "issue_write": ("create_issue", "delete_issue", "close_issue"),
    "pull_request_write": ("merge_pull_request", "delete_pull_request"),
    "branch_write": ("delete_branch",),
    "repo_write": ("delete_repository",),
    "admin_*": ("*",),
}


class MCPToolGuard:
    """Filters MCP tool calls at runtime based on role and mode.

    A call is permitted when the tool name is in the role x mode allowlist
    (constants.MCP_TOOLS_PROPOSE / MCP_TOOLS_APPLY), the tool is not in
    FORBIDDEN_TOOLS, and its `method` param (if any) is not a forbidden
    operation on that tool.
    """

    def __init__(self, role: str, mode: str = "propose") -> None:
        """Build the allowlist for a role/mode pair.

        Args:
            role: Agent role (architect, coder, reviewer, devops, security).
            mode: "propose", "apply", or "all".
        """
        self.role = role
        self.mode = mode
        allowed: set[str] = set(MCP_TOOLS_PROPOSE.get(role, ()))
        if mode in ("apply", "all"):
            allowed |= set(MCP_TOOLS_APPLY.get(role, ()))
        self._allowed_tools = allowed

    @staticmethod
    def _match_any(name: str, patterns: tuple[str, ...]) -> bool:
        """Return True if name matches any glob pattern (e.g. admin_*)."""
        return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)

    @staticmethod
    def extract_method(tool_input: dict[str, Any] | None) -> str | None:
        """Extract the operation method from tool input, if present.

        Write tools like issue_write / pull_request_write take a `method` param
        selecting the operation (e.g. create_issue, merge_pull_request).
        """
        if tool_input is None:
            return None
        method = tool_input.get("method")
        return str(method) if method is not None else None

    def check(self, tool_name: str, tool_input: dict[str, Any] | None = None) -> tuple[bool, str]:
        """Check whether a tool call is permitted for this guard's role/mode.

        Args:
            tool_name: MCP tool name (e.g. issue_write, get_file_contents).
            tool_input: Tool arguments; `method` param is parsed when present.

        Returns:
            (allowed, reason) — reason is empty when allowed.
        """
        # Hard block forbidden tools regardless of MCP server exposure.
        if self._match_any(tool_name, FORBIDDEN_TOOLS):
            return False, f"tool '{tool_name}' is forbidden"

        # Hard block forbidden methods on write tools.
        method = self.extract_method(tool_input)
        if method:
            for tool_pattern, methods in FORBIDDEN_METHODS.items():
                if self._match_any(tool_name, (tool_pattern,)) and self._match_any(method, methods):
                    return False, f"method '{method}' is forbidden on '{tool_name}'"

        # Tool must be in the role x mode allowlist.
        if tool_name not in self._allowed_tools:
            return (
                False,
                f"tool '{tool_name}' not allowed for role '{self.role}' mode '{self.mode}'",
            )

        return True, ""

    def assert_allowed(self, tool_name: str, tool_input: dict[str, Any] | None = None) -> None:
        """Raise PermissionError if the call is not permitted."""
        allowed, reason = self.check(tool_name, tool_input)
        if not allowed:
            raise PermissionError(reason)


if __name__ == "__main__":
    # Self-check
    guard = MCPToolGuard("architect", mode="apply")
    assert guard.check("issue_write", {"method": "create_issue"}) == (
        False,
        "method 'create_issue' is forbidden on 'issue_write'",
    )
    assert guard.check("create_issue")[0] is False  # FORBIDDEN_TOOLS
    assert guard.check("merge_pull_request")[0] is False
    assert guard.check("pull_request_write", {"method": "create_pull_request"})[0] is True
    assert guard.check("get_file_contents")[0] is True
    assert guard.check("pull_request_write")[0] is True  # in architect apply list
    assert MCPToolGuard("reviewer", mode="apply").check("pull_request_write")[0] is False
    assert MCPToolGuard("coder", mode="propose").check("pull_request_write")[0] is False
    assert MCPToolGuard("architect", mode="propose").check("admin_anything")[0] is False
    print("mcp_guard self-check OK")
