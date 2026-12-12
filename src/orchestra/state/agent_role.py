"""Agent Role Enum.

Available agent roles in the orchestra workflow.
"""

from __future__ import annotations

from enum import StrEnum


class AgentRole(StrEnum):
    """Available agent roles in the orchestra.

    Each role represents a specialized agent with distinct responsibilities:
    - ARCHITECT: High-level design and architecture decisions
    - CODER: Implementation and code generation
    - REVIEWER: Code review and quality assurance
    - SECURITY: Security analysis and vulnerability assessment
    - DEVOPS: Infrastructure, deployment, and operations
    - TEAM_LEAD: Q&A, guidance, and question answering
    """

    ARCHITECT = "architect"
    CODER = "coder"
    REVIEWER = "reviewer"
    SECURITY = "security"
    DEVOPS = "devops"
    TEAM_LEAD = "team_lead"
