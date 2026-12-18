"""Agent Output Model.

Output from an agent in the orchestra workflow.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from src.orchestra.state.agent_role import AgentRole  # required at runtime by Pydantic v2  # noqa: TC001


class AgentOutput(BaseModel):
    """Output from an agent in the orchestra workflow.

    Attributes:
        role: The agent role that produced this output.
        analysis: Detailed analysis from the agent.
        recommendations: List of actionable recommendations.
        risks: Identified risks or concerns.
        artifacts: Additional artifacts produced (code snippets, configs, etc.).
        confidence: Confidence score between 0.0 and 1.0.
        metadata: Additional metadata for extensibility.
    """

    role: AgentRole
    analysis: str
    recommendations: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    metadata: dict[str, Any] = Field(default_factory=dict)


# Rebuild model to resolve forward references
AgentOutput.model_rebuild()
