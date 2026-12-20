"""Sandbox Manager for Orchestra (MCP-only).

Handles feature-branch creation and pull-request creation via the Gitea MCP
server. No git clone/commit/push via subprocess is performed; all repository
writes go through ``create_or_update_file`` on a feature branch, and the PR is
created via ``pull_request_write``.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from src.config import settings
from src.gitea_client.client import GiteaClient
from src.gitea_orchestra.mcp_params import MCPParams
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from src.gitea_orchestra.mcp_client import GiteaMCPClient

logger = LoggingConfig.get_logger(__name__)


class GiteaWorkspace:
    """Manages Gitea feature-branch workspace for a workflow using MCP only."""

    def __init__(
        self,
        mcp: GiteaMCPClient,
        owner: str,
        repo: str,
        issue_id: int | None = None,
    ) -> None:
        """Initialize Gitea workspace manager.

        Args:
            mcp: Connected Gitea MCP client.
            owner: Repository owner.
            repo: Repository name.
            issue_id: Optional issue ID used to name the feature branch.
        """
        self.mcp = mcp
        self.owner = owner
        self.repo = repo
        self.issue_id = issue_id

    @property
    def feature_branch(self) -> str:
        """Feature branch name derived from the issue id."""
        if self.issue_id is not None:
            return f"feature/issue-{self.issue_id}"
        return "feature/orchestra"

    async def setup(self) -> None:
        """Ensure the feature branch exists in the repository (no clone).

        Creates the branch from the default branch if it does not already exist.
        All file writes later go through ``create_or_update_file`` targeting
        this branch.
        """
        default_branch = await self._default_branch()
        result = await self.mcp.create_branch(
            owner=self.owner,
            repo=self.repo,
            name=self.feature_branch,
            base=default_branch,
        )
        if result.success:
            logger.info(
                "Feature branch ensured",
                branch=self.feature_branch,
                base=default_branch,
            )
        else:
            # Branch may already exist; that is acceptable.
            logger.info(
                "Feature branch setup completed",
                branch=self.feature_branch,
                success=result.success,
                error=result.error,
            )

    async def create_pull_request(self, title: str, body: str) -> int | None:
        """Create a PR from the feature branch to the default branch via MCP.

        Args:
            title: PR title.
            body: PR body.

        Returns:
            PR number, or None on failure.
        """
        base = await self._default_branch()
        result = await self.mcp.create_pull_request(
            MCPParams.CreatePullRequestParams(
                owner=self.owner,
                repo=self.repo,
                title=title,
                body=body,
                head=self.feature_branch,
                base=base,
            )
        )
        if not result.success:
            logger.warning("PR creation failed", error=result.error)
            return None

        text = self.mcp.tool_call_result(result.data)
        try:
            data: dict[str, Any] = json.loads(text)
        except Exception:
            data = {}
        number = data.get("number")
        if number is None:
            logger.warning("Pull request created with no number", data=text)
            return None
        pr_number = int(str(number))
        logger.info("Pull request created", pr_number=pr_number)
        return pr_number

    async def _default_branch(self) -> str:
        """Get the default branch name via the Gitea REST API.

        Returns:
            Default branch name (e.g., "main" or "develop").
        """
        token = settings.MCP_GITEA_TOKEN or settings.GITEA_RUNNER_TOKEN
        async with GiteaClient(base_url=settings.GITEA_URL, token=token) as client:
            try:
                data = await client.files.get_repo(self.owner, self.repo)
            except Exception as exc:
                logger.warning("Failed to get default branch", repo=self.repo, error=str(exc))
                return "main"
        return str(data.get("default_branch") or "main")

    async def run_guardrails(self) -> bool:
        """Quality gates are not enforced in the host runner (no sandbox).

        Returns:
            Always True.
        """
        return True

    async def cleanup(self) -> None:
        """No-op cleanup (no local workspace to remove)."""
        return None
