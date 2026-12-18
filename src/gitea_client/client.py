"""Gitea REST API Client Facade.

Unified client combining all Gitea API operations.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from src.gitea_client.files import GiteaFilesClient
from src.gitea_client.issues import GiteaIssuesClient
from src.gitea_client.pulls import GiteaPullsClient
from src.gitea_client.users import GiteaUsersClient

if TYPE_CHECKING:
    from types import TracebackType

    from src.gitea_client.base import GiteaBaseClient


class GiteaClient:
    """Unified Gitea client combining all API operations via composition.

    Attributes:
        issues: Issue operations client.
        pulls: Pull request operations client.
        files: File and repository operations client.
        users: User operations client.
    """

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        """Initialize the unified Gitea client.

        Args:
            base_url: Gitea server base URL.
            token: Authentication token.
            timeout: Request timeout in seconds.
        """
        self.issues = GiteaIssuesClient(base_url=base_url, token=token, timeout=timeout)
        self.pulls = GiteaPullsClient(base_url=base_url, token=token, timeout=timeout)
        self.files = GiteaFilesClient(base_url=base_url, token=token, timeout=timeout)
        self.users = GiteaUsersClient(base_url=base_url, token=token, timeout=timeout)

    async def __aenter__(self) -> GiteaClient:
        """Enter async context manager for all sub-clients.

        Returns:
            Self for chaining.

        Raises:
            Exception: If any sub-client fails to initialize, already initialized
                clients are properly cleaned up before re-raising.
        """
        initialized: list[GiteaBaseClient] = []
        try:
            await self.issues.__aenter__()
            initialized.append(self.issues)
            await self.pulls.__aenter__()
            initialized.append(self.pulls)
            await self.files.__aenter__()
            initialized.append(self.files)
            await self.users.__aenter__()
            initialized.append(self.users)
        except Exception:
            # Rollback: clean up already initialized clients
            for client in reversed(initialized):
                with contextlib.suppress(Exception):
                    await client.__aexit__(None, None, None)
            raise
        else:
            return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit async context manager and close all sub-clients."""
        await self.issues.__aexit__(exc_type, exc_val, exc_tb)
        await self.pulls.__aexit__(exc_type, exc_val, exc_tb)
        await self.files.__aexit__(exc_type, exc_val, exc_tb)
        await self.users.__aexit__(exc_type, exc_val, exc_tb)

    async def get_pr_comments(self, owner: str, repo: str, pr_number: int) -> list[dict[str, Any]]:
        """Get pull request comments.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.

        Returns:
            List of comment data dictionaries.
        """
        return await self.pulls.list_pr_comments(owner, repo, pr_number)

    async def get_issue_comments(
        self, owner: str, repo: str, issue_number: int
    ) -> list[dict[str, Any]]:
        """Get issue comments.

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.

        Returns:
            List of comment data dictionaries.
        """
        return await self.issues.list_issue_comments(owner, repo, issue_number)

    async def edit_issue_comment(
        self, owner: str, repo: str, comment_id: int, body: str
    ) -> dict[str, Any]:
        """Edit an issue comment.

        Args:
            owner: Repository owner.
            repo: Repository name.
            comment_id: Comment ID.
            body: New comment body.

        Returns:
            Updated comment data.
        """
        return await self.issues.edit_issue_comment(owner, repo, comment_id, body)

    async def list_issue_comments(
        self, owner: str, repo: str, issue_number: int
    ) -> list[dict[str, Any]]:
        """List comments for an issue (alias for get_issue_comments).

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.

        Returns:
            List of comment data dictionaries.
        """
        return await self.issues.list_issue_comments(owner, repo, issue_number)

    async def create_issue_comment(
        self, owner: str, repo: str, issue_number: int, body: str
    ) -> dict[str, Any]:
        """Create a comment on an issue.

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.
            body: Comment body.

        Returns:
            Created comment data.
        """
        return await self.issues.create_issue_comment(owner, repo, issue_number, body)

    async def create_pr_comment(
        self, owner: str, repo: str, pr_number: int, body: str
    ) -> dict[str, Any]:
        """Create a comment on a pull request.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.
            body: Comment body.

        Returns:
            Created comment data.
        """
        return await self.pulls.create_pr_comment(owner, repo, pr_number, body)

    @classmethod
    async def create(cls) -> GiteaClient:
        """Create a configured Gitea client instance.

        Returns:
            GiteaClient instance.
        """
        return cls()
