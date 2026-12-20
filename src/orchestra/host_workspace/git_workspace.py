"""Git Manager for Orchestra.

Handles git operations for the workflow using gitpython instead of subprocess.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from git import Repo

from src.config import settings
from src.gitea_client.client import GiteaClient
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from pathlib import Path

logger = LoggingConfig.get_logger(__name__)


class GitWorkspace:
    """Manages git operations for a workflow using gitpython."""

    def __init__(self, repo_path: Path, owner: str, repo: str) -> None:
        """Initialize git workspace manager.

        Args:
            repo_path: Path to the repository.
            owner: Repository owner.
            repo: Repository name.
        """
        self.repo_path = repo_path
        self.owner = owner
        self.repo = repo

    async def get_default_branch(self) -> str:
        """Get the default branch name via the Gitea REST API.

        Replaces the former `git ls-remote` subprocess with a direct
        HTTP call to /api/v1/repos/{owner}/{repo}.

        Returns:
            Default branch name, or "main" when it cannot be determined.
        """
        token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
        async with GiteaClient(base_url=settings.GITEA_URL, token=token) as client:
            try:
                data = await client.files.get_repo(self.owner, self.repo)
            except Exception as exc:
                logger.warning("Failed to get default branch", repo=self.repo, error=str(exc))
                return "main"
        default_branch = str(data.get("default_branch") or "main")
        return default_branch

    async def clone(self, branch: str, auth_url: str) -> None:
        """Clone repository using gitpython.

        Args:
            branch: Branch to clone.
            auth_url: Authenticated clone URL.
        """
        Repo.clone_from(auth_url, str(self.repo_path), depth=1, branch=branch)
        logger.info("Repository cloned", repo=self.repo, branch=branch)

    async def checkout_branch(self, branch_name: str) -> None:
        """Create and checkout a new branch using gitpython.

        Args:
            branch_name: Name of the branch to create.
        """
        repo = Repo(str(self.repo_path))
        new_branch = repo.create_head(branch_name)
        new_branch.checkout()
        logger.info("Branch created", branch=branch_name)

    async def get_current_branch(self) -> str:
        """Get current branch name using gitpython.

        Returns:
            Current branch name.
        """
        repo = Repo(str(self.repo_path))
        return str(repo.active_branch)
