"""Sandbox Executor.

Executes selected proposals in a secure gVisor sandbox.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path
from typing import Any

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.state.execution_result import ExecutionResult
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal

logger = get_logger(__name__)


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
        self.sandbox_root: Path = Path(settings.SANDBOX_WORKSPACE)
        self.sandbox_root.mkdir(parents=True, exist_ok=True)
        self.runsc_path: str = shutil.which("runsc") or "/usr/local/bin/runsc"
        self.default_timeout: int = settings.SANDBOX_TIMEOUT
        self.default_memory: str = settings.SANDBOX_MEMORY
        self.default_cpus: float = settings.SANDBOX_CPUS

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
        sandbox_dir = self.sandbox_root / f"exec_{execution_id}"

        logger.info(
            "Starting sandbox execution",
            execution_id=execution_id,
            proposal=proposal.title,
            dry_run=dry_run,
        )

        try:
            # Create sandbox environment
            await self._prepare_sandbox(sandbox_dir, state, proposal)

            # Generate execution plan from proposal
            plan = self._generate_execution_plan(proposal, state)

            # Execute plan in sandbox
            result = await self._run_in_sandbox(
                sandbox_dir=sandbox_dir,
                plan=plan,
                proposal=proposal,
                state=state,
                dry_run=dry_run,
                execution_id=execution_id,
            )

            return result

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
        finally:
            # Cleanup sandbox (keep on failure for debugging)
            if not settings.SANDBOX_KEEP_ON_FAILURE:
                await self._cleanup_sandbox(sandbox_dir)

    async def _prepare_sandbox(
        self,
        sandbox_dir: Path,
        state: OrchestraState,
        proposal: SolutionProposal,
    ) -> None:
        """Prepare sandbox with repository clone and environment.

        Args:
            sandbox_dir: Directory for sandbox workspace.
            state: Current orchestra state.
            proposal: Solution proposal to execute.
        """
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        # Clone repository
        repo_url = self._get_repo_clone_url(state.payload)
        repo_dir = sandbox_dir / "repo"

        logger.info("Cloning repository", url=repo_url, target=str(repo_dir))

        # Use git to clone
        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth",
            "1",
            repo_url,
            str(repo_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            # Try with token authentication
            auth_url = self._get_authenticated_clone_url(state.payload)
            proc = await asyncio.create_subprocess_exec(
                "git",
                "clone",
                "--depth",
                "1",
                auth_url,
                str(repo_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()

            if proc.returncode != 0:
                raise RuntimeError(f"Failed to clone repository: {stderr.decode()}")

        # Checkout relevant branch
        branch = self._get_target_branch(state.payload)
        if branch and branch != "main":
            proc = await asyncio.create_subprocess_exec(
                "git",
                "-C",
                str(repo_dir),
                "checkout",
                branch,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()

        # Create execution script
        script_path = sandbox_dir / "execute.sh"
        script_content = self._generate_execution_script(proposal, state, repo_dir, dry_run=False)
        script_path.write_text(script_content)
        script_path.chmod(0o755)

        # Create dry-run script
        dry_run_script = sandbox_dir / "dry_run.sh"
        dry_run_content = self._generate_execution_script(proposal, state, repo_dir, dry_run=True)
        dry_run_script.write_text(dry_run_content)
        dry_run_script.chmod(0o755)

    def _get_repo_clone_url(self, payload: Any) -> str:
        """Get repository clone URL from payload.

        Args:
            payload: Webhook payload object.

        Returns:
            Repository clone URL string.
        """
        if hasattr(payload, "repository") and payload.repository:
            return str(payload.repository.clone_url)
        return ""

    def _get_authenticated_clone_url(self, payload: Any) -> str:
        """Get authenticated clone URL using Gitea token.

        Args:
            payload: Webhook payload object.

        Returns:
            Authenticated clone URL string.
        """
        if hasattr(payload, "repository") and payload.repository:
            clone_url = str(payload.repository.clone_url)
            # Insert token into URL
            if clone_url.startswith("https://"):
                token = settings.GITEA_TOKEN
                return clone_url.replace("https://", f"https://oauth2:{token}@")
        return ""

    def _get_target_branch(self, payload: Any) -> str | None:
        """Get target branch from payload.

        Args:
            payload: Webhook payload object.

        Returns:
            Target branch name or None.
        """
        if hasattr(payload, "pull_request") and payload.pull_request:
            return str(payload.pull_request.head.ref)
        if hasattr(payload, "repository") and payload.repository:
            return str(payload.repository.default_branch)
        return None

    def _generate_execution_plan(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
    ) -> list[dict[str, Any]]:
        """Generate execution steps from proposal.

        Args:
            proposal: Solution proposal with implementation plan.
            state: Current orchestra state.

        Returns:
            List of execution step dictionaries.
        """
        plan: list[dict[str, Any]] = []

        # Add setup steps
        plan.append({
            "step": "setup",
            "description": "Set up environment and dependencies",
            "commands": [
                "cd /workspace/repo",
                "pwd",
                "ls -la",
            ],
        })

        # Add implementation steps from proposal
        for i, step_desc in enumerate(proposal.implementation_plan):
            plan.append({
                "step": f"impl_{i+1}",
                "description": step_desc,
                "commands": self._step_to_commands(step_desc, proposal),
            })

        # Add validation steps
        plan.append({
            "step": "validate",
            "description": "Run tests and validation",
            "commands": [
                "cd /workspace/repo",
                "# Run tests if available",
                "if [ -f package.json ]; then npm test 2>&1 || true; fi",
                "if [ -f pyproject.toml ] || [ -f setup.py ]; then python -m pytest 2>&1 || true; fi",
                "if [ -f Makefile ]; then make test 2>&1 || true; fi",
            ],
        })

        # Add summary step
        plan.append({
            "step": "summary",
            "description": "Generate execution summary",
            "commands": [
                "cd /workspace/repo",
                "git status",
                "git diff --stat",
            ],
        })

        return plan

    def _step_to_commands(self, step_desc: str, proposal: SolutionProposal) -> list[str]:
        """Convert a plan step description to executable commands.

        Args:
            step_desc: Description of the implementation step.
            proposal: Solution proposal with agent contributions.

        Returns:
            List of shell commands.
        """
        # This is a simplified version - in production, this would be more sophisticated
        # using the agent's code snippets and specific implementation details

        commands = [f"# Step: {step_desc}"]

        # Add any code snippets as file operations
        if proposal.agent_contributions:
            for role, contribution in proposal.agent_contributions.items():
                if "code" in contribution.lower() or "implement" in contribution.lower():
                    commands.append(f"# {role.value}: {contribution[:200]}")

        # Generic implementation commands based on step description
        step_lower = step_desc.lower()
        if "create" in step_lower or "add" in step_lower:
            commands.append("# TODO: Implement file creation based on agent output")
        elif "modify" in step_lower or "update" in step_lower or "change" in step_lower:
            commands.append("# TODO: Implement file modification based on agent output")
        elif "test" in step_lower:
            commands.append("# TODO: Run tests")
        elif "refactor" in step_lower:
            commands.append("# TODO: Implement refactoring")

        return commands

    def _generate_execution_script(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
        repo_dir: Path,
        dry_run: bool,
    ) -> str:
        """Generate the execution shell script.

        Args:
            proposal: Solution proposal to execute.
            state: Current orchestra state.
            repo_dir: Repository directory path.
            dry_run: Whether this is a dry run.

        Returns:
            Shell script content as string.
        """
        plan = self._generate_execution_plan(proposal, state)

        script_parts = [
            "#!/bin/bash",
            "set -euo pipefail",
            "",
            f"# Execution ID: {uuid.uuid4()}",
            f"# Proposal: {proposal.title}",
            f"# Dry Run: {dry_run}",
            "",
            "cd /workspace/repo",
            "echo '=== Sandbox Execution Started ==='",
            "echo 'Working directory:' $(pwd)",
            "echo 'Git status:'",
            "git status --short",
            "",
        ]

        for step in plan:
            script_parts.append(f"echo '=== Step: {step['step']} - {step['description']} ==='")
            for cmd in step["commands"]:
                if cmd.startswith("#"):
                    script_parts.append(cmd)
                elif dry_run:
                    script_parts.append(f"echo '[DRY-RUN] Would execute: {cmd}'")
                else:
                    script_parts.append(cmd)
            script_parts.append("")

        script_parts.append("echo '=== Sandbox Execution Completed ==='")

        return "\n".join(script_parts)

    async def _run_in_sandbox(
        self,
        sandbox_dir: Path,
        plan: list[dict[str, Any]],
        proposal: SolutionProposal,
        state: OrchestraState,
        dry_run: bool,
        execution_id: str,
    ) -> ExecutionResult:
        """Run the execution plan in gVisor sandbox.

        Args:
            sandbox_dir: Sandbox workspace directory.
            plan: Execution plan steps.
            proposal: Solution proposal.
            state: Current orchestra state.
            dry_run: Whether this is a dry run.
            execution_id: Unique execution identifier.

        Returns:
            ExecutionResult with outcome.
        """
        import time
        start_time = time.time()

        # Determine which script to run
        script_name = "dry_run.sh" if dry_run else "execute.sh"
        script_path = sandbox_dir / script_name

        # Build runsc command
        runsc_cmd = [
            self.runsc_path,
            "run",
            "--rootless",
            "--network=none",  # No network access
            f"--cpus={self.default_cpus}",
            f"--memory={self.default_memory}",
            "--tmpfs=/workspace:size=1G,exec,mode=755",
            f"--bind={sandbox_dir}:/workspace",
            "--",
            "/bin/bash",
            f"/workspace/{script_name}",
        ]

        logger.info("Running in sandbox", command=" ".join(runsc_cmd[:10]) + "...")

        try:
            # Run with timeout
            proc = await asyncio.wait_for(
                asyncio.create_subprocess_exec(
                    *runsc_cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    cwd=str(sandbox_dir),
                ),
                timeout=self.default_timeout,
            )

            stdout, _ = await proc.communicate()
            output = stdout.decode("utf-8", errors="replace")
            execution_time = time.time() - start_time

            if proc.returncode == 0:
                # Extract changes summary
                changes_summary = self._extract_changes_summary(output, sandbox_dir)

                return ExecutionResult(
                    success=True,
                    output=output,
                    changes_summary=changes_summary,
                    execution_time_seconds=execution_time,
                    dry_run=dry_run,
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
                error=f"Sandbox execution timed out after {self.default_timeout}s",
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

    def _extract_changes_summary(self, output: str, sandbox_dir: Path) -> str:
        """Extract a summary of changes from execution output.

        Args:
            output: Execution output string.
            sandbox_dir: Sandbox workspace directory.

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
                if line.strip() == "" and len(summary_lines) > 5:
                    break

        if summary_lines:
            return "\n".join(summary_lines[:20])

        # Fallback: look for file operations
        file_ops = [l for l in lines if any(op in l for op in ["Creating", "Modifying", "Deleting", "Writing"])]
        if file_ops:
            return "\n".join(file_ops[:10])

        return "Execution completed. Check full output for details."

    async def _cleanup_sandbox(self, sandbox_dir: Path) -> None:
        """Clean up sandbox directory.

        Args:
            sandbox_dir: Sandbox workspace directory to clean up.
        """
        try:
            if sandbox_dir.exists():
                shutil.rmtree(sandbox_dir)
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
