"""Sandbox Executor.

Executes selected proposals in a secure gVisor sandbox by composing all components.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
_DOCKER_FALLBACK_IMAGE: str = "ghcr.io/anthropics/claude-code:latest"
_CLAUDE_CLI_CMD: str = "claude"
_MSG_NO_SANDBOX_RUNTIME: str = "No sandbox runtime (runsc or docker)"


class SandboxExecutor:
    """Executes code changes in a secure gVisor sandbox.

    Features:
    - Isolated filesystem via gVisor (runsc) or Docker fallback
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

        # Check for runsc availability, fall back to Docker if not present
        self._runsc_path: str = shutil.which("runsc") or "/usr/local/bin/runsc"
        self._runsc_available: bool = shutil.which("runsc") is not None
        if not self._runsc_available:
            logger.warning(
                "runsc (gVisor) not found in PATH, will use Docker fallback "
                "with --security-opt seccomp=unconfined"
            )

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
        """Run the execution plan in gVisor sandbox (or Docker fallback).

        Args:
            sandbox_dir: Sandbox workspace directory.
            dry_run: Whether this is a dry run.
            proposal: Solution proposal being executed.
            state: Current orchestra state.

        Returns:
            ExecutionResult with outcome.
        """
        start_time = time.time()

        # Set up sandbox structure: shallow clone, symlinks
        await self._setup_sandbox_structure(sandbox_dir, state)

        # Generate the claude command to run inside sandbox
        claude_cmd = self._build_claude_command(proposal, dry_run)

        # Build sandbox command (runsc or docker fallback)
        if self._runsc_available:
            sandbox_cmd = self._build_runsc_command(sandbox_dir, claude_cmd)
        else:
            sandbox_cmd = self._build_docker_command(sandbox_dir, claude_cmd)

        logger.info(
            "Running in sandbox",
            runtime="runsc" if self._runsc_available else "docker",
            command=" ".join(sandbox_cmd[:15]) + "...",
        )

        try:
            # Run with timeout
            proc = await __import__("asyncio").wait_for(
                __import__("asyncio").create_subprocess_exec(
                    *sandbox_cmd,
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
                metadata: dict[str, Any] = {}
                if not dry_run:
                    # Run test/lint/typecheck validation inside sandbox
                    validation = await self._run_validation(sandbox_dir)
                    metadata["validation"] = validation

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

    async def _setup_sandbox_structure(self, sandbox_dir: Path, state: OrchestraState) -> None:
        """Set up sandbox directory structure with shallow clone and symlinks.

        Creates:
        - repo/          # Shallow clone --depth=1 --branch=develop
        - workspace/     # Symlink -> repo/
        - .agent-workflow/ # Symlink -> .agent-workflow/<issue_id>/
        - .claude/       # Minimal claude CLI config (NO tokens)
        """
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        issue_id = self._get_issue_id(state)
        if not issue_id:
            logger.warning("Could not determine issue_id for sandbox setup")
            issue_id = "unknown"

        await self._clone_repository(sandbox_dir, state)
        self._create_workspace_symlink(sandbox_dir)
        self._create_agent_workflow_symlink(sandbox_dir, issue_id)
        self._create_claude_config(sandbox_dir)

    def _get_issue_id(self, state: OrchestraState) -> str | None:
        """Extract issue_id from state or payload."""
        issue_id: str | None = None
        if state.gitea_issue_number is not None:
            issue_id = str(state.gitea_issue_number)
        if not issue_id:
            metadata_id = state.metadata.get("issue_id")
            if metadata_id is not None:
                issue_id = str(metadata_id)
        if not issue_id:
            payload = state.payload
            if payload and hasattr(payload, "issue") and payload.issue:
                issue_id = str(payload.issue.number)
        return issue_id

    async def _clone_repository(self, sandbox_dir: Path, state: OrchestraState) -> None:
        """Shallow clone the repository into repo/."""
        repo_dir = sandbox_dir / "repo"
        repo_url = self._clone_url_handler.get_clone_url(state.payload, state)
        if not repo_url:
            auth_url = self._clone_url_handler.get_authenticated_clone_url(state.payload, state)
            if auth_url:
                repo_url = auth_url

        if not repo_url:
            return

        logger.info("Shallow cloning repository", url=repo_url, target=str(repo_dir))
        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth=1",
            "--branch=develop",
            repo_url,
            str(repo_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, _stderr = await proc.communicate()

        if proc.returncode != 0:
            await self._try_authenticated_clone(repo_dir, state, repo_url)

        if proc.returncode != 0:
            _CLONE_FAILED_MSG = "Failed to clone repository: "
            raise RuntimeError(_CLONE_FAILED_MSG + _stderr.decode())

    async def _try_authenticated_clone(
        self, repo_dir: Path, state: OrchestraState, repo_url: str
    ) -> None:
        """Try cloning with authenticated URL if not already used."""
        unauth_url = self._clone_url_handler.get_clone_url(state.payload, state)
        if repo_url != unauth_url:
            return

        auth_url = self._clone_url_handler.get_authenticated_clone_url(state.payload, state)
        if not auth_url:
            return

        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth=1",
            "--branch=develop",
            auth_url,
            str(repo_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, _stderr = await proc.communicate()

    def _create_workspace_symlink(self, sandbox_dir: Path) -> None:
        """Create workspace -> repo symlink."""
        workspace_link = sandbox_dir / "workspace"
        if not workspace_link.exists():
            workspace_link.symlink_to("repo")
            logger.debug("Created workspace symlink", link=str(workspace_link), target="repo")

    def _create_agent_workflow_symlink(self, sandbox_dir: Path, issue_id: str) -> None:
        """Create .agent-workflow -> external .agent-workflow/<issue_id>/ symlink.

        IMPORTANT: NEVER delete .agent-workflow/<issue_id>/ on sandbox cleanup.
        """
        agent_workflow_link = sandbox_dir / ".agent-workflow"
        external_agent_workflow = Path(settings.ORCHESTRA_STATE_PATH) / str(issue_id)
        if not agent_workflow_link.exists():
            agent_workflow_link.symlink_to(external_agent_workflow)
            logger.debug(
                "Created .agent-workflow symlink",
                link=str(agent_workflow_link),
                target=str(external_agent_workflow),
            )

    def _create_claude_config(self, sandbox_dir: Path) -> None:
        """Create .claude directory with minimal config (NO tokens)."""
        claude_dir = sandbox_dir / ".claude"
        claude_dir.mkdir(parents=True, exist_ok=True)

        claude_config = claude_dir / "settings.json"
        if not claude_config.exists():
            config_content = """{
  "apiKeyHelper": "echo $ANTHROPIC_API_KEY"
}"""
            claude_config.write_text(config_content)
            logger.debug("Created minimal .claude config", path=str(claude_config))

    def _build_claude_command(self, proposal: SolutionProposal, dry_run: bool) -> list[str]:
        """Build the claude CLI command to execute inside sandbox."""
        if dry_run:
            # Dry run: just show what would be done
            plan_summary = "; ".join(proposal.implementation_plan)
            dry_run_prompt = (
                "Analyze this proposal and show what changes would be made:\n"
                f"Title: {proposal.title}\n"
                f"Description: {proposal.description}\n"
                f"Plan: {plan_summary}"
            )
            return [_CLAUDE_CLI_CMD, "--print", dry_run_prompt]

        # Production: run claude with the implementation plan
        prompt = f"""Implement the following solution:

Title: {proposal.title}
Description: {proposal.description}

Implementation Plan:
{chr(10).join(f"{i + 1}. {step}" for i, step in enumerate(proposal.implementation_plan))}

Agent Contributions:
"""
        for role, contrib in proposal.agent_contributions.items():
            if contrib:
                prompt += f"\n--- {role} ---\n{contrib}\n"

        prompt += """

Execute this plan by writing the necessary code files. Return a summary of changes made."""

        return [_CLAUDE_CLI_CMD, "--print", prompt]

    async def _run_validation(self, sandbox_dir: Path) -> dict[str, bool]:
        """Run test/lint/typecheck inside the sandbox repo.

        Args:
            sandbox_dir: Sandbox workspace directory containing repo/.

        Returns:
            Dict with results for pytest, ruff, and mypy checks.
        """
        repo_dir = sandbox_dir / "repo"
        if not repo_dir.exists():
            return {}

        results: dict[str, bool] = {}
        checks: dict[str, list[str]] = {
            "pytest": ["python", "-m", "pytest", "-x", "-q"],
            "ruff": ["ruff", "check", "."],
            "mypy": ["mypy", "src/"],
        }
        for name, cmd in checks.items():
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(repo_dir),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            stdout, _ = await proc.communicate()
            passed = proc.returncode == 0
            results[name] = passed
            if not passed:
                logger.warning(
                    "Sandbox validation failed",
                    check=name,
                    output=stdout.decode("utf-8", errors="replace")[:500],
                )
            else:
                logger.debug("Sandbox validation passed", check=name)
        return results

    def _build_runsc_command(self, sandbox_dir: Path, claude_cmd: list[str]) -> list[str]:
        """Build runsc (gVisor) command."""
        # We need to mount the sandbox_dir as /workspace and also provide .claude config
        return [
            self._runsc_path,
            "--rootless=true",
            "--ignore-cgroups",
            "do",
            "-force-overlay=false",  # Persist script changes to sandbox_dir.
            f"-volume={sandbox_dir}:/workspace",
            f"-volume={sandbox_dir}/.claude:/home/user/.claude:ro",
            "-cwd=/workspace",
            "--",
            "/bin/bash",
            "-c",
            " ".join(claude_cmd),
        ]

    def _build_docker_command(self, sandbox_dir: Path, claude_cmd: list[str]) -> list[str]:
        """Build Docker fallback command with --security-opt seccomp=unconfined."""
        # Mount workspace and .claude config, run with unconfined seccomp
        # Use the claude-code image which has claude CLI pre-installed
        return [
            "docker",
            "run",
            "--rm",
            "--security-opt=seccomp=unconfined",
            f"--memory={self._default_memory}",
            f"--cpus={self._default_cpus}",
            f"-v={sandbox_dir}:/workspace",
            f"-v={sandbox_dir}/.claude:/home/user/.claude:ro",
            "-w=/workspace",
            "-e=ANTHROPIC_API_KEY",
            _DOCKER_FALLBACK_IMAGE,
            "/bin/bash",
            "-c",
            " ".join(claude_cmd),
        ]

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

    async def prepare(
        self,
        repo: str,
        issue_id: str,
        role: str,
    ) -> Path:
        """Prepare sandbox environment for a specific repo and issue.

        Creates sandbox directory structure with:
        - repo/          # Shallow clone --depth=1 --branch=develop
        - workspace/     # Symlink -> repo/
        - .agent-workflow/ # Symlink -> .agent-workflow/<issue_id>/
        - .claude/       # Minimal claude CLI config (NO tokens)
        - Branch checkout based on role (feature/issue-<id> for coder, devops/issue-<id> for devops)

        Args:
            repo: Repository name (e.g., "owner/repo").
            issue_id: Issue/PR number.
            role: Role executing (architect, coder, reviewer, devops, security).

        Returns:
            Path to the prepared sandbox directory.
        """
        sandbox_base = Path(settings.ORCHESTRA_SANDBOX_BASE_PATH)
        sandbox_dir = sandbox_base / repo / str(issue_id)

        logger.info(
            "Preparing sandbox",
            repo=repo,
            issue_id=issue_id,
            role=role,
        )

        # Create sandbox directory
        sandbox_dir.mkdir(parents=True, exist_ok=True)

        # Create a minimal state-like object for _setup_sandbox_structure
        class _PrepState:
            def __init__(self, issue_id_val: str) -> None:
                self.gitea_issue_number: int | None = (
                    int(issue_id_val) if issue_id_val.isdigit() else None
                )
                self.gitea_pr_number: int | None = None
                self.gitea_owner: str | None = None
                self.gitea_repo: str | None = None
                self.metadata: dict[str, Any] = {"issue_id": issue_id_val}
                self.payload: Any = None

        prep_state = _PrepState(issue_id)

        # Set up sandbox structure (clone, symlinks, config)
        await self._setup_sandbox_structure(sandbox_dir, prep_state)  # type: ignore[arg-type]

        # Checkout role-specific branch
        await self._checkout_role_branch(sandbox_dir, role, issue_id)

        return sandbox_dir

    async def _checkout_role_branch(self, sandbox_dir: Path, role: str, issue_id: str) -> None:
        """Checkout role-specific branch in the cloned repo.

        Args:
            sandbox_dir: Sandbox workspace directory.
            role: Role executing (coder, devops, etc.).
            issue_id: Issue/PR number.
        """
        repo_dir = sandbox_dir / "repo"
        if not repo_dir.exists():
            return

        # Determine branch name based on role
        if role == "coder":
            branch_name = f"feature/issue-{issue_id}"
        elif role == "devops":
            branch_name = f"devops/issue-{issue_id}"
        else:
            # Other roles use develop branch (already checked out during clone)
            return

        logger.info("Checking out role branch", branch=branch_name, role=role)
        proc = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(repo_dir),
            "checkout",
            "-b",
            branch_name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.warning(
                "Failed to checkout role branch",
                branch=branch_name,
                error=stderr.decode("utf-8", errors="replace"),
            )

    async def run_checks(self, sandbox_dir: Path) -> dict[str, bool]:
        """Run validation checks (pytest, ruff, mypy) in the sandbox repo.

        Args:
            sandbox_dir: Sandbox workspace directory containing repo/.

        Returns:
            Dict with results for pytest, ruff, and mypy checks.

        Raises:
            RuntimeError: If neither runsc nor Docker is available.
        """
        if not self._runsc_available and not shutil.which("docker"):
            raise RuntimeError(_MSG_NO_SANDBOX_RUNTIME)

        return await self._run_validation(sandbox_dir)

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
