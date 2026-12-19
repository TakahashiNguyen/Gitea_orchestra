"""Main Sandbox Executor.

Public interface for executing proposals in the sandbox.
Delegates to the internal modular SandboxExecutor implementation.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.orchestra.sandbox.executor import SandboxExecutor as InternalSandboxExecutor

if TYPE_CHECKING:
    from src.orchestra.state.execution_result import ExecutionResult
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal


class SandboxExecutor:
    """Main executor - public interface for sandbox execution.

    This class provides the public API and delegates to the internal
    modular SandboxExecutor implementation.

    Attributes:
        _executor: Internal sandbox executor instance.
    """

    def __init__(self) -> None:
        """Initialize the main sandbox executor."""
        self._executor = InternalSandboxExecutor()

    async def execute(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
        dry_run: bool = False,
    ) -> ExecutionResult:
        """Execute a proposal in the sandbox.

        Args:
            proposal: The selected solution proposal.
            state: Current orchestra state with context.
            dry_run: If True, only simulate without making permanent changes.

        Returns:
            ExecutionResult with success status, output, and changes.
        """
        return await self._executor.execute(proposal, state, dry_run)

    async def dry_run_proposal(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
    ) -> ExecutionResult:
        """Convenience method for dry-run execution.

        Args:
            proposal: Solution proposal to execute.
            state: Current orchestra state.

        Returns:
            ExecutionResult from dry run.
        """
        return await self._executor.dry_run_proposal(proposal, state)

    async def execute_proposal(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
    ) -> ExecutionResult:
        """Convenience method for production execution.

        Args:
            proposal: Solution proposal to execute.
            state: Current orchestra state.

        Returns:
            ExecutionResult from production execution.
        """
        return await self._executor.execute_proposal(proposal, state)
