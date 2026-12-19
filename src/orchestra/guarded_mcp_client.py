"""Guarded wrapper around GiteaMCPClient.

Enforces MCPToolGuard before each tool call and redacts secrets in string
arguments before they reach the MCP server.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.orchestra.secret_redactor import SecretRedactor

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.gitea_orchestra.mcp_client import GiteaMCPClient
    from src.gitea_orchestra.models import MCPToolResult
    from src.orchestra.mcp_guard import MCPToolGuard


class GuardedGiteaMCPClient:
    """Wraps a GiteaMCPClient; denies calls that fail the role/mode guard.

    Direct tool calls go through call_tool(). Any other attribute access is
    forwarded to the wrapped client; methods taking a dict of tool arguments
    are wrapped with the same guard check plus secret redaction of string
    arguments.
    """

    def __init__(self, client: GiteaMCPClient, guard: MCPToolGuard) -> None:
        """Wrap an existing client with a guard.

        Args:
            client: GiteaMCPClient instance.
            guard: MCPToolGuard for the current role/mode.
        """
        self._client = client
        self._guard = guard
        self._redactor = SecretRedactor()

    @property
    def guard(self) -> MCPToolGuard:
        """The active guard."""
        return self._guard

    async def call_tool(self, tool_name: str, arguments: dict[str, object]) -> MCPToolResult:
        """Guard-checked tool call (method-aware).

        Args:
            tool_name: MCP tool name (e.g. issue_write).
            arguments: Tool arguments; may contain a `method` param.

        Returns:
            The underlying tool result.

        Raises:
            PermissionError: If the guard denies the call.
        """
        self._guard.assert_allowed(tool_name, arguments)
        return await self._client._call_tool(tool_name, arguments)

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        """Forward everything else to the wrapped client.

        Callables get a wrapper that runs the guard on the first dict
        argument (tool input) and redacts secrets in string arguments.
        """
        attr = getattr(self._client, name)
        if not callable(attr):
            return attr
        return self._guarded_callable(name, attr)

    def _guarded_callable(
        self, name: str, attr: Callable[..., Awaitable[Any]]
    ) -> Callable[..., Awaitable[Any]]:
        """Build an async wrapper applying guard + redaction to a client call."""

        async def guarded(*args: object, **kwargs: object) -> Any:  # noqa: ANN401
            tool_input: dict[str, object] | None = next(
                (a for a in args if isinstance(a, dict)), None
            )
            if tool_input is None and kwargs:
                tool_input = kwargs
            self._guard.assert_allowed(name, tool_input)
            safe_args = [self._redactor.redact(a) if isinstance(a, str) else a for a in args]
            safe_kwargs = {
                key: self._redactor.redact(value) if isinstance(value, str) else value
                for key, value in kwargs.items()
            }
            return await attr(*safe_args, **safe_kwargs)

        return guarded
