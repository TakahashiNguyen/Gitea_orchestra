"""Configuration for PhaseRunner."""

from dataclasses import dataclass

from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.orchestra.agents.claude_sdk_agent_pool import ClaudeSDKAgentPool
from src.orchestra.host_workspace.gitea_workspace import GiteaWorkspace
from src.orchestra.state.new_models.state_manager import StateManager


@dataclass(frozen=True, slots=True)
class _PhaseRunnerConfig:
    """Configuration for PhaseRunner (reduces constructor parameters)."""

    issue_id: int
    owner: str
    repo: str
    state_manager: StateManager
    mcp_client: GiteaMCPClient
    agent_pool: ClaudeSDKAgentPool
    gitea_workspace: GiteaWorkspace
