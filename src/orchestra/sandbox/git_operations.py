"""Git Operations Handler.

Handles Git operations for committing and pushing changes in the sandbox.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import TYPE_CHECKING, Any

from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.sandbox.clone_url_handler import CloneURLHandler
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)


class GitOperationsHandler:
    """Handles Git operations for committing and pushing changes.

    Attributes:
        clone_url_handler: Handler for authenticated clone URL generation.
    """

    def __init__(self, clone_url_handler: CloneURLHandler) -> None:
        """Initialize the Git operations handler.

        Args:
            clone_url_handler: Handler for authenticated clone URL generation.
        """
        self._clone_url_handler = clone_url_handler

    async def push_changes_and_create_pr(
        self,
        sandbox_dir: Path,
        proposal: SolutionProposal,
        state: OrchestraState,
    ) -> dict[str, Any]:
        """Push changes to new branch and create PR.

        Args:
            sandbox_dir: Sandbox workspace directory.
            proposal: Solution proposal that was executed.
            state: Current orchestra state.

        Returns:
            Dictionary with PR info (number, url) or error.
        """
        repo_dir = sandbox_dir / "repo"
        if not repo_dir.exists():
            return {"error": "Repository directory not found"}

        repo_info = state.repo_info or {}
        owner = repo_info.get("owner", "")
        repo = repo_info.get("name", "")
        if not owner or not repo:
            return {"error": "Missing repository info"}

        # Generate branch name with sanitization for valid git ref name
        sanitized_title = re.sub(r"[\s/\"'`$\\#~.:@]", "_", proposal.title)
        branch_name = f"ai-orchestra/{sanitized_title.lower()}-{str(uuid.uuid4())[:8]}"

        result = await self._execute_git_operations(repo_dir, branch_name, proposal)
        if "error" in result:
            return result

        auth_url = self._clone_url_handler.get_authenticated_clone_url(state.payload, state)
        if not auth_url:
            return {"error": "Could not get authenticated clone URL"}

        result = await self._push_branch(repo_dir, auth_url, branch_name)
        if "error" in result:
            return result

        return {
            "success": True,
            "branch": branch_name,
            "owner": owner,
            "repo": repo,
            "commit_msg": f"AI Orchestra: {proposal.title}\n\n{proposal.description}",
            "clone_url": auth_url,
        }

    async def _execute_git_operations(
        self,
        repo_dir: Path,
        branch_name: str,
        proposal: SolutionProposal,
    ) -> dict[str, Any]:
        """Execute git config, checkout, add, and commit operations.

        Args:
            repo_dir: Repository directory.
            branch_name: Name of the new branch.
            proposal: Solution proposal.

        Returns:
            Empty dict on success, error dict on failure.
        """
        # Configure git
        if await self._run_git_cmd(repo_dir, "config", "user.name", "AI Orchestra") != 0:
            return {"error": "Failed to configure git user.name"}

        if await self._run_git_cmd(repo_dir, "config", "user.email", "ai-orchestra@local") != 0:
            return {"error": "Failed to configure git user.email"}

        # Create and checkout new branch
        if await self._run_git_cmd(repo_dir, "checkout", "-b", branch_name) != 0:
            return {"error": f"Failed to create branch {branch_name}"}

        # Add all changes
        if await self._run_git_cmd(repo_dir, "add", "-A") != 0:
            return {"error": "Failed to stage changes"}

        # Commit changes
        commit_msg = f"AI Orchestra: {proposal.title}\n\n{proposal.description}"
        if await self._run_git_cmd(repo_dir, "commit", "-m", commit_msg) != 0:
            return {"error": "Failed to commit changes"}

        return {}

    async def _push_branch(
        self,
        repo_dir: Path,
        auth_url: str,
        branch_name: str,
    ) -> dict[str, Any]:
        """Push branch to remote.

        Args:
            repo_dir: Repository directory.
            auth_url: Authenticated push URL.
            branch_name: Name of branch to push.

        Returns:
            Empty dict on success, error dict on failure.
        """
        if await self._run_git_cmd(repo_dir, "push", auth_url, branch_name) != 0:
            return {"error": "Failed to push branch"}
        return {}

    async def _run_git_cmd(self, repo_dir: Path, *args: str) -> int:
        """Run a git command and return exit code.

        Args:
            repo_dir: Repository directory.
            *args: Git command arguments.

        Returns:
            Exit code of the command.
        """
        proc = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(repo_dir),
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.error("Git command failed", args=args, stderr=stderr.decode())
        return proc.returncode if proc.returncode is not None else -1
