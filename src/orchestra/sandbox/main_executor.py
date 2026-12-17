"""Main Sandbox Executor.

Composes all sandbox components for executing proposals.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from src.observability.logging import get_logger
from src.orchestra.sandbox.cleanup import SandboxCleanup
from src.orchestra.sandbox.executor import SandboxExecutor as BaseSandboxExecutor
from src.orchestra.sandbox.plan import ExecutionPlanGenerator
from src.orchestra.sandbox.runner import SandboxRunner
from src.orchestra.sandbox.script_generator import ExecutionScriptGenerator
from src.orchestra.state.execution_result import ExecutionResult

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = get_logger(__name__)


class SandboxExecutor:
    """Main executor that composes all sandbox components.

    This is the public interface for executing proposals in the sandbox.

    Attributes:
        base_executor: Base sandbox executor instance.
        plan_generator: Execution plan generator instance.
        script_generator: Execution script generator instance.
        runner: Sandbox runner instance.
        cleanup: Sandbox cleanup handler instance.
    """

    def __init__(self) -> None:
        """Initialize the main sandbox executor with all components."""
        self.base_executor = BaseSandboxExecutor()
        self.plan_generator = ExecutionPlanGenerator()
        self.script_generator = ExecutionScriptGenerator()
        self.runner = SandboxRunner()
        self.cleanup = SandboxCleanup()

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
        execution_id = str(uuid.uuid4())[:8]
        sandbox_dir = self.base_executor.sandbox_root / f"exec_{execution_id}"

        logger.info(
            "Starting sandbox execution",
            execution_id=execution_id,
            proposal=proposal.title,
            dry_run=dry_run,
        )

        try:
            # Create sandbox environment
            await self.base_executor._prepare_sandbox(sandbox_dir, state, proposal)

            # Generate execution plan from proposal
            plan = self.plan_generator.generate(proposal, state)

            # Generate execution script
            script_name = "dry_run.sh" if dry_run else "execute.sh"
            script_content = self.script_generator.generate(
                proposal, state, sandbox_dir / "repo", dry_run
            )
            script_path = sandbox_dir / script_name
            # Ensure sandbox directory exists
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            script_path.write_text(script_content)
            script_path.chmod(0o755)

        except Exception as e:
            logger.exception("Sandbox execution failed", execution_id=execution_id, error=str(e))
            return ExecutionResult(
                success=False,
                output="",
                error=str(e),
                execution_time_seconds=0.0,
                dry_run=dry_run,
            )
        else:
            # Execute plan in sandbox
            result = await self.runner.run(sandbox_dir, script_name, dry_run)
            # On a successful production run, apply proposal changes and push a
            # branch so the supervisor can open a PR (mirrors the base executor).
            if result.success and not dry_run:
                repo_dir = sandbox_dir / "repo"
                await self.base_executor._apply_proposal_code_changes(repo_dir, proposal)
                push_result = await self.base_executor.push_changes_and_create_pr(
                    sandbox_dir, proposal, state
                )
                if push_result.get("success"):
                    result.metadata["branch"] = push_result.get("branch")
                    result.metadata["pr_info"] = {
                        "owner": push_result.get("owner"),
                        "repo": push_result.get("repo"),
                        "branch": push_result.get("branch"),
                    }
                elif push_result.get("error"):
                    logger.warning("Failed to push changes", error=push_result.get("error"))
            return result
        finally:
            # Cleanup sandbox
            success = result.success if "result" in locals() else False
            await self.cleanup.cleanup(sandbox_dir, success=success)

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
        return await self.execute(proposal, state, dry_run=True)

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
        return await self.execute(proposal, state, dry_run=False)
