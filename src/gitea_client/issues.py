"""Gitea Issues API Client.

Client for Gitea issue operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.gitea_client.base import GiteaBaseClient

if TYPE_CHECKING:
    from src.gitea_client.params.issue_create import CreateIssueParams
    from src.gitea_client.params.issues_list import ListIssuesParams


class GiteaIssuesClient(GiteaBaseClient):
    """Async client for Gitea Issues API."""

    async def get_issue(self, owner: str, repo: str, issue_number: int) -> dict[str, Any]:
        """Get issue by number.

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.

        Returns:
            Issue data as dictionary.
        """
        response = await self._request("GET", f"/api/v1/repos/{owner}/{repo}/issues/{issue_number}")
        return response.json()  # type: ignore[no-any-return]

    async def list_issues(
        self,
        params: ListIssuesParams,
    ) -> list[dict[str, Any]]:
        """List issues for a repository.

        Args:
            params: Parameters for listing issues.

        Returns:
            List of issue data dictionaries.
        """
        query_params: dict[str, Any] = {
            "state": params.state,
            "page": params.page,
            "limit": params.limit,
        }
        if params.labels:
            query_params["labels"] = params.labels
        response = await self._request(
            "GET",
            f"/api/v1/repos/{params.owner}/{params.repo}/issues",
            params=query_params,
        )
        return response.json()  # type: ignore[no-any-return]

    async def create_issue(
        self,
        params: CreateIssueParams,
    ) -> dict[str, Any]:
        """Create a new issue.

        Args:
            params: Parameters for creating an issue.

        Returns:
            Created issue data.
        """
        json_data: dict[str, Any] = {"title": params.title}
        if params.body:
            json_data["body"] = params.body
        if params.assignees:
            json_data["assignees"] = params.assignees
        if params.labels:
            json_data["labels"] = params.labels

        response = await self._request(
            "POST",
            f"/api/v1/repos/{params.owner}/{params.repo}/issues",
            json=json_data,
        )
        return response.json()  # type: ignore[no-any-return]

    async def list_issue_comments(
        self,
        owner: str,
        repo: str,
        issue_number: int,
    ) -> list[dict[str, Any]]:
        """List comments for an issue.

        Args:
            owner: Repository owner.
            repo: Repository name.
            issue_number: Issue number.

        Returns:
            List of comment data dictionaries.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/issues/{issue_number}/comments",
        )
        return response.json()  # type: ignore[no-any-return]

    async def create_issue_comment(
        self,
        owner: str,
        repo: str,
        issue_number: int,
        body: str,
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
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/issues/{issue_number}/comments",
            json={"body": body},
        )
        return response.json()  # type: ignore[no-any-return]

    async def edit_issue_comment(
        self,
        owner: str,
        repo: str,
        comment_id: int,
        body: str,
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
        response = await self._request(
            "PATCH",
            f"/api/v1/repos/{owner}/{repo}/issues/comments/{comment_id}",
            json={"body": body},
        )
        return response.json()  # type: ignore[no-any-return]

    async def delete_issue_comment(
        self,
        owner: str,
        repo: str,
        comment_id: int,
    ) -> None:
        """Delete an issue comment.

        Args:
            owner: Repository owner.
            repo: Repository name.
            comment_id: Comment ID.
        """
        await self._request(
            "DELETE",
            f"/api/v1/repos/{owner}/{repo}/issues/comments/{comment_id}",
        )
