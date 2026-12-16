"""Orchestra State Model.

Main state for the orchestra workflow, tracking the complete lifecycle
from webhook event through agent analysis to execution.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.orchestra.state.agent_output import AgentOutput  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.agent_role import AgentRole  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.execution_result import ExecutionResult  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.solution_proposal import SolutionProposal  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models import AnyPayload  # noqa: TC001  # required at runtime by Pydantic v2


class OrchestraState(BaseModel):
    """Main state for the orchestra workflow.

    Tracks the complete lifecycle from webhook event through agent analysis
    to proposal selection and execution.

    Attributes:
        event_type: Type of webhook event that triggered the workflow.
        payload: Raw webhook payload.
        trigger_command: Optional trigger command extracted from event.
        delivery_id: Unique delivery ID from Gitea webhook.
        agent_roles: List of agent roles assigned to this workflow.
        current_agent: Currently active agent role.
        agent_outputs: Outputs from each agent by role.
        proposals: List of solution proposals generated.
        human_selection: Human selection data if human-in-the-loop.
        selected_proposal: The proposal selected for execution.
        execution_result: Result of executing the selected proposal.
        status: Current workflow status.
        error: Error message if workflow failed.
        created_at: Timestamp when workflow was created.
        updated_at: Timestamp when workflow was last updated.
        metadata: Additional metadata for extensibility.
    """

    # Input
    event_type: str = ""
    payload: AnyPayload | None = None
    trigger_command: str | None = None
    delivery_id: str = ""

    # Routing
    agent_roles: list[AgentRole] = Field(default_factory=list)
    current_agent: AgentRole | None = None

    # Agent outputs
    agent_outputs: dict[AgentRole, AgentOutput] = Field(default_factory=dict)

    # Proposals
    proposals: list[SolutionProposal] = Field(default_factory=list)

    # Human-in-the-loop
    human_selection: dict[str, Any] | None = None
    selected_proposal: SolutionProposal | None = None
    proposals_posted: bool = False

    # Persisted Gitea context for checkpoint recovery (when payload is lost)
    gitea_owner: str = ""
    gitea_repo: str = ""
    gitea_issue_number: int | None = None
    gitea_pr_number: int | None = None

    # Execution
    execution_result: ExecutionResult | None = None

    # Status
    status: str = "started"  # started, routing, analyzing, proposing, waiting_human
    # executing, completed, error
    error: str | None = None

    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = {"arbitrary_types_allowed": True}


# Rebuild model to resolve forward references
OrchestraState.model_rebuild()
