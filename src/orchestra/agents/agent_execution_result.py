"""Agent Execution Result.

Defines the result structure for agent execution.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AgentExecutionResult:
    """Result of agent execution.

    Attributes:
        success: Whether the execution succeeded.
        output: Agent output content.
        error: Error message if execution failed.
        files_changed: List of files modified during execution.
    """

    success: bool
    output: str
    error: str | None = None
    files_changed: list[str] | None = None
