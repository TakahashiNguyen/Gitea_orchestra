"""Tests for MCPToolGuard permission checks."""

from __future__ import annotations

import pytest

from src.orchestra.mcp_guard import MCPToolGuard


class TestMCPToolGuard:
    """Tests for MCPToolGuard permission checks."""

    def test_forbidden_tools_hard_blocked_regardless_of_role(self) -> None:
        """FORBIDDEN_TOOLS are denied even in apply mode."""
        guard = MCPToolGuard("architect", mode="apply")
        for tool in ("create_issue", "delete_issue", "merge_pull_request", "delete_branch"):
            assert guard.check(tool)[0] is False, tool

    def test_admin_glob_blocked(self) -> None:
        """admin_* pattern matches any admin tool."""
        guard = MCPToolGuard("devops", mode="apply")
        assert guard.check("admin_repo")[0] is False

    def test_forbidden_method_on_write_tool_blocked(self) -> None:
        """Write tool with forbidden method param is denied."""
        guard = MCPToolGuard("architect", mode="apply")
        allowed, reason = guard.check("issue_write", {"method": "create_issue"})
        assert allowed is False
        assert "create_issue" in reason

    def test_merge_method_blocked(self) -> None:
        """merge_pull_request method on pull_request_write is denied."""
        guard = MCPToolGuard("devops", mode="apply")
        assert guard.check("pull_request_write", {"method": "merge_pull_request"})[0] is False

    def test_allowed_propose_tool(self) -> None:
        """Read tools in the role allowlist pass in propose mode."""
        guard = MCPToolGuard("architect", mode="propose")
        assert guard.check("get_file_contents")[0] is True
        assert guard.check("list_issues")[0] is True

    def test_apply_tool_denied_in_propose_mode(self) -> None:
        """Write tools are not available in propose mode."""
        guard = MCPToolGuard("architect", mode="propose")
        assert guard.check("issue_write")[0] is False

    def test_apply_tool_allowed_in_apply_mode(self) -> None:
        """Write tools in the role apply allowlist pass in apply mode."""
        guard = MCPToolGuard("architect", mode="apply")
        assert guard.check("pull_request_write", {"method": "create_pull_request"})[0] is True
        assert guard.check("create_or_update_file")[0] is True

    def test_role_scoping(self) -> None:
        """Tools outside the role allowlist are denied."""
        reviewer = MCPToolGuard("reviewer", mode="apply")
        assert reviewer.check("pull_request_review_write")[0] is True
        assert reviewer.check("pull_request_write")[0] is False
        assert reviewer.check("issue_write")[0] is False

    def test_extract_method(self) -> None:
        """extract_method parses the method param from tool input."""
        assert MCPToolGuard.extract_method({"method": "create_issue"}) == "create_issue"
        assert MCPToolGuard.extract_method({}) is None
        assert MCPToolGuard.extract_method(None) is None

    def test_assert_allowed_raises(self) -> None:
        """assert_allowed raises PermissionError on denial."""
        guard = MCPToolGuard("security", mode="propose")
        with pytest.raises(PermissionError):
            guard.assert_allowed("issue_write", {"method": "create_issue"})
