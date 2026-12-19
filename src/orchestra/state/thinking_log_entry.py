"""Thinking Log Entry Model.

A single thinking/log entry from an agent execution.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from src.orchestra.state.agent_role import AgentRole  # required at runtime by Pydantic v2  # noqa: TC001


class ThinkingLogEntry(BaseModel):
    """A single thinking/log entry from an agent execution.

    Attributes:
        timestamp: When this log entry was created.
        agent_role: The agent that produced this log.
        phase: The phase of execution (e.g., "thinking", "tool_use", "output").
        content: The log content (thinking, tool call, output, etc.).
    """

    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    agent_role: AgentRole | None = None
    phase: str  # "thinking", "tool_use", "output", "error"
    content: str
