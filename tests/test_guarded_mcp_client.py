"""Tests for GuardedGiteaMCPClient."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.orchestra.guarded_mcp_client import GuardedGiteaMCPClient
from src.orchestra.mcp_guard import MCPToolGuard


class TestGuardedGiteaMCPClient:
    """Tests for GuardedGiteaMCPClient."""

    @staticmethod
    def _fake_client() -> AsyncMock:
        """Build a fake GiteaMCPClient with recorded async methods."""
        client = AsyncMock()
        client._call_tool = AsyncMock(return_value={"success": True})
        client.get_file_contents = AsyncMock(return_value={"success": True})
        client.create_issue = AsyncMock(return_value={"success": True})
        return client

    @pytest.mark.asyncio
    async def test_denied_call_never_reaches_client(self) -> None:
        """Denied calls raise before the wrapped client is touched."""
        client = self._fake_client()
        guarded = GuardedGiteaMCPClient(client, MCPToolGuard("reviewer", mode="propose"))
        with pytest.raises(PermissionError):
            await guarded.create_issue({"title": "x"})
        with pytest.raises(PermissionError):
            await guarded.call_tool("issue_write", {"method": "create_issue"})
        client._call_tool.assert_not_called()
        client.create_issue.assert_not_called()

    @pytest.mark.asyncio
    async def test_allowed_call_reaches_client(self) -> None:
        """Allowed calls are forwarded to the wrapped client."""
        client = self._fake_client()
        guarded = GuardedGiteaMCPClient(client, MCPToolGuard("architect", mode="propose"))
        result = await guarded.get_file_contents("me", "repo", "README.md")
        assert result == {"success": True}
        client.get_file_contents.assert_awaited_once_with("me", "repo", "README.md")

    @pytest.mark.asyncio
    async def test_secrets_redacted_in_string_args(self) -> None:
        """String arguments are redacted before reaching the client."""
        client = self._fake_client()
        guarded = GuardedGiteaMCPClient(client, MCPToolGuard("architect", mode="propose"))
        secret = "ghp_" + "a" * 40
        await guarded.get_file_contents("me", secret, "README.md")
        sent = client.get_file_contents.await_args.args
        assert sent[1] != secret
        assert "ghp_" not in str(sent[1])

    def test_guard_property(self) -> None:
        """The guard is exposed for inspection."""
        guard = MCPToolGuard("coder", mode="apply")
        client = self._fake_client()
        assert GuardedGiteaMCPClient(client, guard).guard is guard
