"""Sandbox Manager for Orchestra.

Handles sandbox workspace setup, git operations, and cleanup.
"""

from __future__ import annotations

import asyncio
import shutil
from typing import TYPE_CHECKING

from src.config import settings
from src.gitea_orchestra.mcp_client import GiteaMCPClient
from src.gitea_orchestra.mcp_params import CreatePullRequestParams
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

        # Set git identity for commits
        await self._git("config", "user.email", "orchestra@local.test")
        await self._git("config", "user.name", "Orchestra Bot")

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

    async def _git(self, *args: str) -> tuple[bool, str]:
        """Run a git command in the sandbox repo.

        Args:
            args: Git arguments.

        Returns:
            Tuple of (success, combined output).
        """
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(self.repo_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        return proc.returncode == 0, (stdout + stderr).decode()[:500]

    async def commit_and_push(self, message: str) -> bool:
        """Commit all changes in the sandbox and push the feature branch.

        Args:
            message: Commit message.

        Returns:
            True if commit and push succeeded.
        """
        branch_name = f"feature/issue-{self.sandbox_base.name}"
        for op in (
            ("add", "-A"),
            ("commit", "-m", message),
        ):
            ok, output = await self._git(*op)
            if not ok and op[0] == "commit" and "nothing to commit" not in output:
                logger.warning("Git commit failed", output=output)
                return False
        ok, output = await self._git(
            "push", "-u", "origin", f"{branch_name}:{branch_name}", "--force"
        )
        if not ok:
            logger.warning("Git push failed", output=output)
            return False
        logger.info("Changes pushed", branch=branch_name)
        return True

    async def create_pull_request(self, _issue_id: int, title: str, body: str) -> int | None:
        """Create a PR from the feature branch to develop via MCP.

        Args:
            _issue_id: Issue ID the PR is for (reserved for logging).
            title: PR title.
            body: PR body.

        Returns:
            PR number, or None on failure.
        """
        branch_name = f"feature/issue-{self.sandbox_base.name}"
        base = await self._default_branch()
        mcp_client = GiteaMCPClient()
        async with mcp_client.connect():
            result = await mcp_client.create_pull_request(
                CreatePullRequestParams(
                    owner=self.owner,
                    repo=self.repo,
                    title=title,
                    body=body,
                    head=branch_name,
                    base=base,
                )
            )
        if not result.success:
            logger.warning("PR creation failed", error=result.error)
            return None
        data = result.data or {}
        number = data.get("number")
        if number is None:
            logger.warning("Pull request created with no number", data=data)
            return None
        pr_number = int(str(number))
        logger.info("Pull request created", pr_number=pr_number)
        return pr_number

    async def _default_branch(self) -> str:
        """Get the default branch name from the remote repository.

        Returns:
            Default branch name (e.g., "main" or "develop").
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
        if proc.returncode != 0 or not stdout:
            logger.warning("Failed to get default branch", repo=self.repo)
            return "main"
        for line in stdout.decode().splitlines():
            if line.startswith("ref:"):
                ref_part = line.split("refs/heads/")[-1]
                return ref_part.split("\t")[0].strip()
        return "main"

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
