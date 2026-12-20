"""Git Operations Handler.

Handles Git operations for committing and pushing changes in the sandbox.
All classes use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import re
import uuid
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from git import Repo

from src.config import settings
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal

logger = LoggingConfig.get_logger(__name__)


class GitOperationsHandler:
    """Handles Git operations for committing and pushing changes."""

    def __init__(self) -> None:
        """Initialize the Git operations handler."""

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

        auth_url = self._authenticated_clone_url(state)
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

    @staticmethod
    def _authenticated_clone_url(state: OrchestraState) -> str:
        """Build a token-bearing clone URL pointing at the internal Gitea host."""
        token = settings.GITEA_RUNNER_TOKEN
        internal = urlparse(settings.GITEA_URL)
        if not internal.scheme or not internal.netloc:
            return ""
        path = ""
        payload = state.payload
        repository = getattr(payload, "repository", None) if payload is not None else None
        clone_url = getattr(repository, "clone_url", "") if repository is not None else ""
        if clone_url:
            path = urlparse(clone_url).path
        elif state.gitea_owner and state.gitea_repo:
            path = f"/{state.gitea_owner}/{state.gitea_repo}.git"
        if not path:
            return ""
        return f"{internal.scheme}://oauth2:{token}@{internal.netloc}{path}"

    async def _execute_git_operations(
        self,
        repo_dir: Path,
        branch_name: str,
        proposal: SolutionProposal,
    ) -> dict[str, Any]:
        """Execute git config, checkout, add, and commit operations.

        Uses gitpython instead of subprocess for all git operations.

        Args:
            repo_dir: Repository directory.
            branch_name: Name of the new branch.
            proposal: Solution proposal.

        Returns:
            Empty dict on success, error dict on failure.
        """
        repo = Repo(str(repo_dir)) if repo_dir.exists() else None
        if repo is None:
            return {"error": "Repository directory not found or not a git repo"}

        # Configure git identity
        try:
            config_writer = repo.config_writer()
            config_writer.set_value("user", "name", "AI Orchestra").write()
            config_writer.set_value("user", "email", "ai-orchestra@local").write()
        except Exception as e:
            logger.exception("Failed to configure git user")
            return {"error": f"Failed to configure git user: {e}"}

        # Create and checkout new branch
        try:
            if branch_name in repo.heads:
                repo.heads[branch_name].checkout()
            else:
                new_branch = repo.create_head(branch_name)
                new_branch.checkout()
        except Exception as e:
            logger.exception("Failed to create/checkout branch")
            return {"error": f"Failed to create branch {branch_name}: {e}"}

        # Add all changes
        try:
            repo.index.add(["."])
        except Exception as e:
            logger.exception("Failed to stage changes")
            return {"error": f"Failed to stage changes: {e}"}

        # Commit changes
        commit_msg = f"AI Orchestra: {proposal.title}\n\n{proposal.description}"
        try:
            repo.index.commit(commit_msg)
        except Exception as e:
            logger.exception("Failed to commit changes")
            return {"error": f"Failed to commit changes: {e}"}

        return {}

    async def _push_branch(
        self,
        repo_dir: Path,
        auth_url: str,
        branch_name: str,
    ) -> dict[str, Any]:
        """Push branch to remote using gitpython.

        Args:
            repo_dir: Repository directory.
            auth_url: Authenticated push URL.
            branch_name: Name of branch to push.

        Returns:
            Empty dict on success, error dict on failure.
        """
        repo = Repo(str(repo_dir)) if repo_dir.exists() else None
        if repo is None:
            return {"error": "Repository directory not found or not a git repo"}

        try:
            # Set up remote with authenticated URL
            if "runner-remote" in repo.remotes:
                remote = repo.remotes["runner-remote"]
                remote.set_url(auth_url)
            else:
                remote = repo.create_remote("runner-remote", auth_url)

            push_infos = remote.push(refspec=f"{branch_name}:{branch_name}")
            if any(info.flags & info.ERROR for info in push_infos):
                logger.warning("Git push failed", op="push", dir=str(repo_dir))
                return {"error": "Failed to push branch"}
        except Exception as e:
            logger.warning("Git operation failed", op="push", dir=str(repo_dir), error=str(e))
            return {"error": f"Git operation failed: {e}"}

        logger.info("Branch pushed", branch=branch_name, repo=f"{repo_dir.name}")
        return {}
