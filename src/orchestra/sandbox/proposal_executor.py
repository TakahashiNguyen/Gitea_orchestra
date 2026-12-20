"""Main Sandbox Executor (in-process, host runner).

Public interface for executing a selected solution proposal.
No git sandbox or subprocess is used: execution is recorded as a summary on
the host, and all repository writes go through the Gitea MCP client.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from src.orchestra.state.execution_result import ExecutionResult
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)


class ProposalExecutor:
    """In-process executor for a selected solution proposal.

    The host runner does not use a git sandbox. ``execute`` builds an
    ``ExecutionResult`` describing what the proposal intends to do; actual
    repository writes are performed by the MCP client during the workflow.
    """

    def __init__(self) -> None:
        """Initialize the in-process proposal executor."""
        self._executions: list[dict[str, Any]] = []

    async def execute(
        self,
        proposal: "SolutionProposal",
        state: "OrchestraState",
        dry_run: bool = False,
    ) -> "ExecutionResult":
        """Execute a proposal (in-process, no sandbox/subprocess).

        Args:
            proposal: The selected solution proposal.
            state: Current orchestra state with context.
            dry_run: If True, only simulate without making permanent changes.

        Returns:
            ExecutionResult with success status and a changes summary.
        """
        start = time.time()
        title = getattr(proposal, "title", "") or ""
        summary = f"{'[dry-run] ' if dry_run else ''}Execute proposal: {title}"
        if getattr(proposal, "implementation_plan", None):
            summary += f" ({len(proposal.implementation_plan)} steps)"

        self._executions.append(
            {
                "proposal_title": title,
                "dry_run": dry_run,
                "issue_id": getattr(state, "issue_id", None),
                "success": True,
                "timestamp": time.time(),
            }
        )

        logger.info(
            "Proposal executed in-process",
            proposal_title=title,
            dry_run=dry_run,
            execution_time_seconds=round(time.time() - start, 3),
        )

        from src.orchestra.state.execution_result import ExecutionResult

        return ExecutionResult(
            success=True,
            output=summary,
            changes_summary=summary,
            dry_run=dry_run,
            execution_time_seconds=time.time() - start,
            metadata={"executed_in_process": True},
        )

    async def dry_run_proposal(
        self,
        proposal: "SolutionProposal",
        state: "OrchestraState",
    ) -> "ExecutionResult":
        """Convenience method for dry-run execution."""
        return await self.execute(proposal, state, dry_run=True)

    async def execute_proposal(
        self,
        proposal: "SolutionProposal",
        state: "OrchestraState",
    ) -> "ExecutionResult":
        """Convenience method for production execution."""
        return await self.execute(proposal, state, dry_run=False)
