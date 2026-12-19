"""Sandbox Manager for Orchestra.

Handles sandbox workspace setup, git operations, and cleanup.
"""

from __future__ import annotations

import asyncio
import shutil
from typing import TYPE_CHECKING

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.sandbox.clone_url_handler import CloneURLHandler

if TYPE_CHECKING:
    from pathlib import Path

logger = LoggingConfig.get_logger(__name__)


class SandboxManager:
    """Manages sandbox workspace for a workflow."""

    def __init__(self, sandbox_base: Path, owner: str, repo: str) -> None:
        """Initialize sandbox manager.

        Args:
            sandbox_base: Base sandbox directory path.
            owner: Repository owner.
            repo: Repository name.
        """
        self.sandbox_base = sandbox_base
        self.owner = owner
        self.repo = repo
        self.clone_url_handler = CloneURLHandler(
            gitea_url=settings.GITEA_URL,
            gitea_root_url=settings.GITEA_ROOT_URL,
            gitea_runner_token=settings.GITEA_RUNNER_TOKEN,
        )

    @property
    def repo_path(self) -> Path:
        """Get the repository path in sandbox."""
        return self.sandbox_base / "repo"

    async def setup(self) -> Path:
        """Setup sandbox workspace: clone repo, create branch.

        Returns:
            Sandbox base path.
        """
        self.sandbox_base.mkdir(parents=True, exist_ok=True)

        # Shallow clone if not exists
        if not self.repo_path.exists():
            await self._clone_repo()

        # Create feature branch
        await self._create_feature_branch()

        return self.sandbox_base

    async def _clone_repo(self) -> None:
        """Clone repository into sandbox."""
        clone_url = f"{settings.GITEA_URL}/{self.owner}/{self.repo}.git"
        # Rewrite clone URL to use internal Gitea hostname
        clone_url = self.clone_url_handler._rewrite_clone_url(clone_url)
        # Use token for auth
        token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
        auth_url = clone_url.replace("http://", f"http://oauth2:{token}@")

        # Get default branch from remote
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

        proc = await asyncio.create_subprocess_exec(
            "git",
            "clone",
            "--depth=1",
            f"--branch={default_branch}",
            auth_url,
            str(self.repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()

        logger.info("Repository cloned", repo=self.repo, branch=default_branch)

    async def _create_feature_branch(self) -> None:
        """Create feature branch for the issue."""
        branch_name = f"feature/issue-{self.sandbox_base.name}"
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
        logger.info("Feature branch created", branch=branch_name)

    async def run_guardrails(self) -> bool:
        """Run tests, lint, typecheck in sandbox.

        Returns:
            True if all guardrails pass.
        """
        repo_path = self.repo_path

        # Run pytest
        proc = await asyncio.create_subprocess_exec(
            "python",
            "-m",
            "pytest",
            "-x",
            "-q",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            logger.warning(
                "Tests failed",
                stdout=stdout.decode()[:500],
                stderr=stderr.decode()[:500],
            )
            return False

        # Run ruff
        proc = await asyncio.create_subprocess_exec(
            "ruff",
            "check",
            ".",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        if proc.returncode != 0:
            logger.warning("Lint failed")
            return False

        # Run mypy
        proc = await asyncio.create_subprocess_exec(
            "mypy",
            "src/",
            cwd=str(repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
        if proc.returncode != 0:
            logger.warning("Type check failed")
            return False

        return True

    async def cleanup(self) -> None:
        """Clean up sandbox workspace."""
        if self.sandbox_base.exists():
            shutil.rmtree(self.sandbox_base, ignore_errors=True)
            logger.info("Sandbox cleaned up", path=str(self.sandbox_base))
