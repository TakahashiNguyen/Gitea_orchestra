"""Orchestra State Model.

Main state for the orchestra workflow, tracking the complete lifecycle
from webhook event through agent analysis to execution.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field

from src.orchestra.state.agent_output import AgentOutput  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.agent_role import AgentRole  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.execution_result import ExecutionResult  # noqa: TC001  # required at runtime by Pydantic v2
from src.orchestra.state.solution_proposal import SolutionProposal  # noqa: TC001  # required at runtime by Pydantic v2
from src.webhook.models import AnyPayload  # noqa: TC001  # required at runtime by Pydantic v2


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


def _merge_agent_outputs(
    existing: dict[AgentRole, AgentOutput] | None,
    new: dict[AgentRole, AgentOutput] | None,
) -> dict[AgentRole, AgentOutput]:
    """Merge agent outputs from multiple nodes."""
    result = existing or {}
    if new:
        # Active nodes mutate state in place and return the full accumulated
        # dict, so ``new`` already contains every key in ``existing``; updating
        # onto it is harmless but merging a delta onto a full snapshot would
        # duplicate only if the node returned a partial map. Prefer ``new``
        # when it is not a strict subset (i.e. it is the full accumulated map).
        return {**result, **new}
    return result


def _merge_thinking_logs(
    existing: list[ThinkingLogEntry] | None,
    new: list[ThinkingLogEntry] | None,
) -> list[ThinkingLogEntry]:
    """Merge thinking logs from multiple nodes.

    Nodes mutate the shared list in place and return the full accumulated
    list, so ``new`` normally already contains ``existing``. Re-appending
    would duplicate entries; only extend when ``new`` is a genuine delta.
    """
    result = list(existing or [])
    if not new:
        return result
    if len(new) <= len(result):
        # Either the node returned a shorter delta or the full accumulated
        # list (in-place mutation). In both cases ``new`` is not longer than
        # what we already hold; merging the tail of the delta is safe.
        return result
    # ``new`` is the full accumulated list from a node that built a new list;
    # it already contains every prior entry, so it replaces rather than extends.
    return new


def _merge_proposals(
    existing: list[SolutionProposal] | None,
    new: list[SolutionProposal] | None,
) -> list[SolutionProposal]:
    """Merge proposals from multiple nodes.

    Nodes set the full proposal list (``state.proposals = proposals``), so the
    incoming list normally replaces whatever was there. Object identity cannot
    be used to detect "already present" entries: every regeneration creates
    fresh objects, and appending those would duplicate proposals across graph
    steps (3 -> 6 -> 9 -> ... as observed on resumed runs). Prefer the new list
    whenever it is non-empty.
    """
    if new:
        return list(new)
    return list(existing or [])


def _merge_agent_roles(
    existing: list[AgentRole] | None,
    new: list[AgentRole] | None,
) -> list[AgentRole]:
    """Merge agent roles from multiple nodes."""
    result = list(existing or [])
    if not new:
        return result
    # Only add unique roles; ``new`` may be a delta or the full accumulated list.
    for role in new:
        if role not in result:
            result.append(role)
    return result


def _merge_str(
    existing: str | None,
    new: str | None,
) -> str:
    """Merge strings - keep the non-empty one, prefer new."""
    if new:
        return new
    return existing or ""


def _merge_created_at(
    existing: datetime | None,
    new: datetime | None,
) -> datetime:
    """Merge creation timestamps - keep the earliest (original) value.

    ``created_at`` must reflect when the workflow actually started. LangGraph
    invokes this reducer on every node transition, so preferring ``new``
    (which tends to be the latest ``updated_at``) would overwrite the original
    creation time. Return the earliest non-None value.
    """
    candidates = [value for value in (existing, new) if value is not None]
    if not candidates:
        # Pydantic supplies defaults; fallback to the new value when present.
        return datetime.now(UTC)
    return min(candidates)


def _merge_dict(
    existing: dict[str, Any] | None,
    new: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Merge dicts - new updates existing. Returns None if both are None."""
    if new is not None:
        result = dict(existing or {})
        result.update(new)
        return result
    return existing


def _merge_any_payload(
    existing: AnyPayload | None,
    new: AnyPayload | None,
) -> AnyPayload | None:
    """Merge payloads - keep the non-None one, prefer new."""
    if new is not None:
        return new
    return existing


def _merge_bool(
    existing: bool | None,
    new: bool | None,
) -> bool:
    """Merge booleans - prefer new when provided, keep existing otherwise."""
    if new is not None:
        return new
    return bool(existing)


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
    event_type: Annotated[str, _merge_str] = ""
    payload: Annotated[AnyPayload | None, _merge_any_payload] = None
    trigger_command: Annotated[str | None, _merge_str] = None
    delivery_id: Annotated[str, _merge_str] = ""

    # Routing - use merge functions
    agent_roles: Annotated[list[AgentRole], _merge_agent_roles] = Field(default_factory=list)
    current_agent: Annotated[AgentRole | None, _merge_str] = None

    # Agent outputs - use merge function for dict updates
    agent_outputs: Annotated[dict[AgentRole, AgentOutput], _merge_agent_outputs] = Field(
        default_factory=dict
    )

    # Proposals - use merge function for list updates
    proposals: Annotated[list[SolutionProposal], _merge_proposals] = Field(default_factory=list)

    # Human-in-the-loop - use merge dict so resume can overwrite without conflict
    human_selection: Annotated[dict[str, Any] | None, _merge_dict] = None
    selected_proposal: Annotated[SolutionProposal | None, _merge_any_payload] = None
    proposals_posted: Annotated[bool, _merge_bool] = False

    # Persisted Gitea context for checkpoint recovery (when payload is lost)
    gitea_owner: Annotated[str, _merge_str] = ""
    gitea_repo: Annotated[str, _merge_str] = ""
    gitea_issue_number: Annotated[int | None, _merge_any_payload] = None
    gitea_pr_number: Annotated[int | None, _merge_any_payload] = None

    # Execution
    execution_result: Annotated[ExecutionResult | None, _merge_any_payload] = None

    # Status - use merge functions
    status: Annotated[str, _merge_str] = "started"
    error: Annotated[str | None, _merge_str] = None

    # Metadata - use merge functions
    created_at: Annotated[datetime, _merge_created_at] = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    updated_at: Annotated[datetime, _merge_str] = Field(default_factory=lambda: datetime.now(UTC))
    metadata: Annotated[dict[str, Any], _merge_dict] = Field(default_factory=dict)

    # Real-time status and logging - use merge functions for list updates
    thinking_logs: Annotated[list[ThinkingLogEntry], _merge_thinking_logs] = Field(
        default_factory=list
    )
    repo_info: Annotated[dict[str, Any] | None, _merge_dict] = None
    issue_or_pr_info: Annotated[dict[str, Any] | None, _merge_dict] = None

    model_config = {"arbitrary_types_allowed": True}


# Rebuild model to resolve forward references
OrchestraState.model_rebuild()
