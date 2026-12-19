"""Claude SDK Agent Pool for Orchestra.

Manages a pool of Claude SDK agents for sequential execution.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from src.observability.logging import LoggingConfig
from src.orchestra.agents.claude_sdk_agent import ClaudeSDKAgent

if TYPE_CHECKING:
    from pathlib import Path

    from src.gitea_orchestra.mcp_client import GiteaMCPClient
    from src.orchestra.state.new_models.workflow_state import AgentRole

logger = LoggingConfig.get_logger(__name__)


class ClaudeSDKAgentPool:
    """Manages a pool of Claude SDK agents for sequential execution.

    Attributes:
        issue_id: The issue ID being worked on.
        mcp_client: Gitea MCP client for tool access.
        sandbox_base: Base sandbox directory.
    """

    def __init__(self, issue_id: int, mcp_client: GiteaMCPClient, sandbox_base: Path) -> None:
        """Initialize the agent pool.

        Args:
            issue_id: The issue ID being worked on.
            mcp_client: Gitea MCP client for tool access.
            sandbox_base: Base sandbox directory.
        """
        self.issue_id = issue_id
        self.mcp_client = mcp_client
        self.sandbox_base = sandbox_base

    def create_agent(
        self,
        role: AgentRole,
        mode: Literal["propose", "apply"] = "propose",
        working_dir: Path | None = None,
        owner: str = "",
        repo: str = "",
    ) -> ClaudeSDKAgent:
        """Create an agent for the given role.

        Args:
            role: The agent's role.
            mode: Operation mode ("propose" or "apply").
            working_dir: Working directory for the agent.
            owner: Repository owner.
            repo: Repository name.

        Returns:
            Configured ClaudeSDKAgent instance.
        """
        wd = working_dir or self.sandbox_base / "workspace"
        # Ensure working directory exists
        wd.mkdir(parents=True, exist_ok=True)
        return ClaudeSDKAgent(
            ClaudeSDKAgent.Config(
                role=role,
                issue_id=self.issue_id,
                mcp_client=self.mcp_client,
                working_dir=wd,
                mode=mode,
                owner=owner,
                repo=repo,
            )
        )
