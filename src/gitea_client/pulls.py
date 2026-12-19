"""Gitea Pull Requests API Client.

Client for Gitea pull request operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.gitea_client.base import GiteaBaseClient

if TYPE_CHECKING:
    from src.gitea_client.params.pr_review_create import CreatePRReviewParams
    from src.gitea_client.params.prs_list import ListPRsParams


class GiteaPullsClient(GiteaBaseClient):
    """Async client for Gitea Pull Requests API."""

    async def get_pr(self, owner: str, repo: str, pr_number: int) -> dict[str, Any]:
        """Get pull request by number.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.

        Returns:
            Pull request data.
        """
        response = await self._request("GET", f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}")
        return response.json()  # type: ignore[no-any-return]

    async def list_prs(
        self,
        params: ListPRsParams,
    ) -> list[dict[str, Any]]:
        """List pull requests for a repository.

        Args:
            params: Parameters for listing pull requests.

        Returns:
            List of pull request data.
        """
        query_params = {"state": params.state, "page": params.page, "limit": params.limit}
        response = await self._request(
            "GET",
            f"/api/v1/repos/{params.owner}/{params.repo}/pulls",
            params=query_params,
        )
        return response.json()  # type: ignore[no-any-return]

    async def get_pr_diff(self, owner: str, repo: str, pr_number: int) -> str:
        """Get pull request diff.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.

        Returns:
            Diff as string.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}.diff",
            headers={"Accept": "application/vnd.github.v3.diff"},
        )
        return response.text

    async def get_pr_files(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """Get pull request changed files.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.

        Returns:
            List of changed file data.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}/files",
        )
        return response.json()  # type: ignore[no-any-return]

    async def create_pr_comment(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        body: str,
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
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}/comments",
            json={"body": body},
        )
        return response.json()  # type: ignore[no-any-return]

    async def list_pr_comments(
        self,
        owner: str,
        repo: str,
        pr_number: int,
    ) -> list[dict[str, Any]]:
        """List comments for a pull request.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.

        Returns:
            List of comment data dictionaries.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}/comments",
        )
        return response.json()  # type: ignore[no-any-return]

    async def create_pr_review(
        self,
        params: CreatePRReviewParams,
    ) -> dict[str, Any]:
        """Create a pull request review.

        Args:
            params: Parameters for creating a pull request review.

        Returns:
            Created review data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{params.owner}/{params.repo}/pulls/{params.pr_number}/reviews",
            json={"body": params.body, "event": params.event},
        )
        return response.json()  # type: ignore[no-any-return]
