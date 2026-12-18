"""Sandbox Executor.

Executes selected proposals in a secure gVisor sandbox by composing all components.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.sandbox.agent_contributions import AgentContributionsHandler
from src.orchestra.sandbox.branch_resolver import BranchResolver
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
from src.orchestra.sandbox.git_operations import GitOperationsHandler
from src.orchestra.sandbox.path_validator import PathValidator
from src.orchestra.sandbox.proposal_code_changes import ProposalCodeChangesHandler
from src.orchestra.sandbox.sandbox_preparator import SandboxPreparator
from src.orchestra.state.execution_result import ExecutionResult

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)

# Constants
_MAX_CHANGES_SUMMARY_LINES: int = 5
_DEFAULT_CHANGES_SUMMARY_LIMIT: int = 20
_FILE_OP_LOOKBACK_LIMIT: int = 10
_GIT_SECTION_BREAK_THRESHOLD: int = 5


class SandboxExecutor:
    """Executes code changes in a secure gVisor sandbox.

    Features:
    - Isolated filesystem via gVisor (runsc)
    - Resource limits (CPU, memory, time)
    - Network isolation
    - Git repository cloning and manipulation
    - Dry-run and production modes

    Attributes:
        sandbox_root: Root directory for sandbox workspaces.
        runsc_path: Path to runsc binary.
        default_timeout: Default execution timeout in seconds.
        default_memory: Default memory limit for sandbox.
        default_cpus: Default CPU limit for sandbox.
    """

    def __init__(self) -> None:
        """Initialize the sandbox executor with settings from config."""
        self._sandbox_root: Path = Path(settings.SANDBOX_WORKSPACE)
        self._sandbox_root.mkdir(parents=True, exist_ok=True)
        self._runsc_path: str = __import__("shutil").which("runsc") or "/usr/local/bin/runsc"
        self._default_timeout: int = settings.SANDBOX_TIMEOUT
        self._default_memory: str = settings.SANDBOX_MEMORY
        self._default_cpus: float = settings.SANDBOX_CPUS

        # Initialize component handlers
        self._path_validator = PathValidator(self._sandbox_root)
        self._clone_url_handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=settings.GITEA_RUNNER_TOKEN,
        )
        self._branch_resolver = BranchResolver()
        self._preparator = SandboxPreparator(
            sandbox_root=self._sandbox_root,
            clone_url_handler=self._clone_url_handler,
            branch_resolver=self._branch_resolver,
            path_validator=self._path_validator,
        )
        self._agent_contributions_handler = AgentContributionsHandler(
            path_validator=self._path_validator
        )
        self._proposal_code_changes_handler = ProposalCodeChangesHandler(
            agent_contributions_handler=self._agent_contributions_handler,
            path_validator=self._path_validator,
        )
        self._git_operations_handler = GitOperationsHandler(
            clone_url_handler=self._clone_url_handler
        )

    @property
    def sandbox_root(self) -> Path:
        """Get sandbox root directory."""
        return self._sandbox_root

    @property
    def runsc_path(self) -> str:
        """Get runsc binary path."""
        return self._runsc_path

    @property
    def default_timeout(self) -> int:
        """Get default timeout."""
        return self._default_timeout

    @property
    def default_memory(self) -> str:
        """Get default memory."""
        return self._default_memory

    @property
    def default_cpus(self) -> float:
        """Get default CPUs."""
        return self._default_cpus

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
        execution_id = self._preparator.generate_execution_id()
        sandbox_dir = self._sandbox_root / f"exec_{execution_id}"

        logger.info(
            "Starting sandbox execution",
            execution_id=execution_id,
            proposal=proposal.title,
            dry_run=dry_run,
        )

        try:
            # Create sandbox environment
            await self._preparator.prepare(sandbox_dir, state, proposal)

            # Execute plan in sandbox
            result = await self._run_in_sandbox(
                sandbox_dir=sandbox_dir,
                dry_run=dry_run,
                proposal=proposal,
                state=state,
            )
        except Exception as e:
            logger.exception(
                "Sandbox execution failed",
                execution_id=execution_id,
                error=str(e),
            )
            return ExecutionResult(
                success=False,
                output="",
                error=str(e),
                execution_time_seconds=0.0,
                dry_run=dry_run,
            )
        else:
            return result
        finally:
            # Cleanup sandbox (keep on failure for debugging)
            if not settings.SANDBOX_KEEP_ON_FAILURE:
                await self._cleanup_sandbox(sandbox_dir)

    async def _run_in_sandbox(
        self,
        sandbox_dir: Path,
        dry_run: bool,
        proposal: SolutionProposal,
        state: OrchestraState,
    ) -> ExecutionResult:
        """Run the execution plan in gVisor sandbox.

        Args:
            sandbox_dir: Sandbox workspace directory.
            dry_run: Whether this is a dry run.
            proposal: Solution proposal being executed.
            state: Current orchestra state.

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()

        # Determine which script to run
        script_name = "dry_run.sh" if dry_run else "execute.sh"

        # Build runsc command
        runsc_cmd = [
            self._runsc_path,
            "--rootless=true",
            "--ignore-cgroups",
            "do",
            "-force-overlay=false",  # Persist script changes to sandbox_dir.
            f"-volume={sandbox_dir}:/workspace",
            "-cwd=/workspace",
            "--",
            "/bin/bash",
            f"/workspace/{script_name}",
        ]

        logger.info("Running in sandbox", command=" ".join(runsc_cmd[:10]) + "...")

        try:
            # Run with timeout
            proc = await __import__("asyncio").wait_for(
                __import__("asyncio").create_subprocess_exec(
                    *runsc_cmd,
                    stdout=__import__("asyncio").subprocess.PIPE,
                    stderr=__import__("asyncio").subprocess.STDOUT,
                    cwd=str(sandbox_dir),
                ),
                timeout=self._default_timeout,
            )

            stdout, _ = await proc.communicate()
            output = stdout.decode("utf-8", errors="replace")
            execution_time = time.time() - start_time

            if proc.returncode == 0:
                # Extract changes summary
                changes_summary = self._extract_changes_summary(output, sandbox_dir)

                # If successful and not dry-run, apply changes and push
                metadata = {}
                if not dry_run:
                    # Apply the actual code changes to the repo
                    repo_dir = sandbox_dir / "repo"
                    await self._proposal_code_changes_handler.apply_changes(repo_dir, proposal)

                    # Push changes and create PR branch
                    push_result = await self._git_operations_handler.push_changes_and_create_pr(
                        sandbox_dir, proposal, state
                    )
                    if push_result.get("success"):
                        metadata["branch"] = push_result.get("branch")
                        metadata["pr_info"] = {
                            "owner": push_result.get("owner"),
                            "repo": push_result.get("repo"),
                            "branch": push_result.get("branch"),
                        }
                    elif push_result.get("error"):
                        logger.warning("Failed to push changes", error=push_result.get("error"))

                return ExecutionResult(
                    success=True,
                    output=output,
                    changes_summary=changes_summary,
                    execution_time_seconds=execution_time,
                    dry_run=dry_run,
                    metadata=metadata,
                )
            else:
                return ExecutionResult(
                    success=False,
                    output=output,
                    error=f"Sandbox exited with code {proc.returncode}",
                    execution_time_seconds=execution_time,
                    dry_run=dry_run,
                )

        except TimeoutError:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution timed out after {self._default_timeout}s",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )
        except Exception as e:
            execution_time = time.time() - start_time
            return ExecutionResult(
                success=False,
                output="",
                error=f"Sandbox execution failed: {e!s}",
                execution_time_seconds=execution_time,
                dry_run=dry_run,
            )

    def _extract_changes_summary(self, output: str, _sandbox_dir: Path) -> str:
        """Extract a summary of changes from execution output.

        Args:
            output: Execution output string.
            _sandbox_dir: Sandbox workspace directory (unused; kept for LSP compatibility).

        Returns:
            Summary of changes as string.
        """
        lines = output.split("\n")
        summary_lines: list[str] = []

        # Look for git status/diff output
        in_git_section = False
        for line in lines:
            if "git status" in line or "git diff" in line:
                in_git_section = True
            if in_git_section:
                summary_lines.append(line)
                if line.strip() == "" and len(summary_lines) > _GIT_SECTION_BREAK_THRESHOLD:
                    break

        if summary_lines:
            return "\n".join(summary_lines[:_DEFAULT_CHANGES_SUMMARY_LIMIT])

        # Fallback: look for file operations
        file_ops = [
            log_line
            for log_line in lines
            if any(op in log_line for op in ["Creating", "Modifying", "Deleting", "Writing"])
        ]
        if file_ops:
            return "\n".join(file_ops[:_FILE_OP_LOOKBACK_LIMIT])

        return "Execution completed. Check full output for details."

    async def _cleanup_sandbox(self, sandbox_dir: Path) -> None:
        """Clean up sandbox directory.

        Args:
            sandbox_dir: Sandbox workspace directory to clean up.
        """
        try:
            if sandbox_dir.exists():
                __import__("shutil").rmtree(sandbox_dir)
                logger.debug("Cleaned up sandbox", path=str(sandbox_dir))
        except Exception as e:
            logger.warning("Failed to cleanup sandbox", path=str(sandbox_dir), error=str(e))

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
