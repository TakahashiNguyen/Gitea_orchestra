"""Git Manager for Orchestra.

Handles git operations for the workflow.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler

if TYPE_CHECKING:
    from pathlib import Path

logger = LoggingConfig.get_logger(__name__)


class GitManager:
    """Manages git operations for a workflow."""

    def __init__(self, repo_path: Path, owner: str, repo: str) -> None:
        """Initialize git manager.

        Args:
            repo_path: Path to the repository.
            owner: Repository owner.
            repo: Repository name.
        """
        self.repo_path = repo_path
        self.owner = owner
        self.repo = repo
        self.clone_url_handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=settings.GITEA_RUNNER_TOKEN,
        )

    async def get_default_branch(self) -> str:
        """Get the default branch from remote.

        Returns:
            Default branch name.
        """
        clone_url = f"{settings.GITEA_URL}/{self.owner}/{self.repo}.git"
        clone_url = self.clone_url_handler._rewrite_clone_url(clone_url)
        token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
        auth_url = clone_url.replace("http://", f"http://oauth2:{token}@")

        proc = await asyncio.create_subprocess_exec(
            "git",
            "ls-remote",
            "--symref",
            auth_url,
            "HEAD",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _stderr = await proc.communicate()
        default_branch = "main"
        if proc.returncode == 0 and stdout:
            for line in stdout.decode().splitlines():
                if line.startswith("ref:"):
                    ref_part = line.split("refs/heads/")[-1]
                    default_branch = ref_part.split("\t")[0].strip()
                    break
        return default_branch

    async def clone(self, branch: str, auth_url: str) -> None:
        """Clone repository.

        Args:
            branch: Branch to clone.
            auth_url: Authenticated clone URL.
        """
        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth=1",
            f"--branch={branch}",
            auth_url,
            str(self.repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        logger.info("Repository cloned", repo=self.repo, branch=branch)

    async def checkout_branch(self, branch_name: str) -> None:
        """Create and checkout a new branch.

        Args:
            branch_name: Name of the branch to create.
        """
        proc = await asyncio.create_subprocess_exec(
            "git",
            "checkout",
            "-b",
            branch_name,
            cwd=str(self.repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        logger.info("Branch created", branch=branch_name)

    async def get_current_branch(self) -> str:
        """Get current branch name.

        Returns:
            Current branch name.
        """
        proc = await asyncio.create_subprocess_exec(
            "git",
            "branch",
            "--show-current",
            cwd=str(self.repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        return stdout.decode().strip()
