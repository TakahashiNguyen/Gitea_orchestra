"""Orchestra State Model.

Main state for the orchestra workflow, tracking the complete lifecycle
from webhook event through agent analysis to execution.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from src.orchestra.state.agent_output import AgentOutput  # required at runtime by Pydantic v2  # noqa: TC001
from src.orchestra.state.agent_role import AgentRole  # required at runtime by Pydantic v2  # noqa: TC001
from src.orchestra.state.execution_result import (
    ExecutionResult,  # required at runtime by Pydantic v2  # noqa: TC001
)
from src.orchestra.state.solution_proposal import (
    SolutionProposal,  # required at runtime by Pydantic v2  # noqa: TC001
)
from src.orchestra.state.state_merger import StateMerger
from src.orchestra.state.thinking_log_entry import (
    ThinkingLogEntry,  # required at runtime by Pydantic v2  # noqa: TC001
)
from src.webhook.models.types import AnyPayload  # required at runtime by Pydantic v2  # noqa: TC001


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
        thinking_logs: List of thinking/log entries from agent executions.
        repo_info: Repository information (owner, name, clone_url) for display.
        issue_or_pr_info: Issue/PR info (type, number, title) for display.
    """

    # Input - use merge functions so resume can overwrite without a LangGraph conflict
    event_type: Annotated[str, StateMerger.merge_str] = ""
    payload: Annotated[AnyPayload | None, StateMerger.merge_any_payload] = None
    trigger_command: Annotated[str | None, StateMerger.merge_str] = None
    delivery_id: Annotated[str, StateMerger.merge_str] = ""

    # Routing - use merge functions
    agent_roles: Annotated[list[AgentRole], StateMerger.merge_agent_roles] = Field(
        default_factory=list
    )
    current_agent: Annotated[AgentRole | None, StateMerger.merge_str] = None

    # Agent outputs - use merge function for dict updates
    agent_outputs: Annotated[dict[AgentRole, AgentOutput], StateMerger.merge_agent_outputs] = Field(
        default_factory=dict
    )

    # Proposals - use merge function for list updates
    proposals: Annotated[list[SolutionProposal], StateMerger.merge_proposals] = Field(
        default_factory=list
    )

    # Human-in-the-loop - use merge dict so resume can overwrite without conflict
    human_selection: Annotated[dict[str, Any] | None, StateMerger.merge_dict] = None
    selected_proposal: Annotated[SolutionProposal | None, StateMerger.merge_any_payload] = None
    proposals_posted: Annotated[bool, StateMerger.merge_bool] = False

    # Persisted Gitea context for checkpoint recovery (when payload is lost)
    gitea_owner: Annotated[str, StateMerger.merge_str] = ""
    gitea_repo: Annotated[str, StateMerger.merge_str] = ""
    gitea_issue_number: Annotated[int | None, StateMerger.merge_any_payload] = None
    gitea_pr_number: Annotated[int | None, StateMerger.merge_any_payload] = None

    # Execution
    execution_result: Annotated[ExecutionResult | None, StateMerger.merge_any_payload] = None

    # Status - use merge functions
    status: Annotated[str, StateMerger.merge_str] = "started"
    error: Annotated[str | None, StateMerger.merge_str] = None

    # Metadata - use merge functions
    created_at: Annotated[datetime, StateMerger.merge_created_at] = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    updated_at: Annotated[datetime, StateMerger.merge_str] = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    metadata: Annotated[dict[str, Any], StateMerger.merge_dict] = Field(default_factory=dict)

    # Real-time status and logging - use merge functions for list updates
    thinking_logs: Annotated[list[ThinkingLogEntry], StateMerger.merge_thinking_logs] = Field(
        default_factory=list
    )
    repo_info: Annotated[dict[str, Any] | None, StateMerger.merge_dict] = None
    issue_or_pr_info: Annotated[dict[str, Any] | None, StateMerger.merge_dict] = None

    model_config = {"arbitrary_types_allowed": True}


# Rebuild model to resolve forward references
OrchestraState.model_rebuild()
