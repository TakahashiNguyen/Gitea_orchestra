"""Gitea Users API Client.

Client for Gitea user operations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.gitea_client.base import GiteaBaseClient


@dataclass(frozen=True)
class CreatePullRequestParams:
    """Parameters for creating a pull request."""

    owner: str
    repo: str
    title: str
    body: str
    head: str
    base: str = "main"


class GiteaUsersClient(GiteaBaseClient):
    """Async client for Gitea Users API."""

    async def get_current_user(self) -> dict[str, Any]:
        """Get current authenticated user.

        Returns:
            User data.
        """
        response = await self._request("GET", "/api/v1/user")
        return response.json()  # type: ignore[no-any-return]

    async def get_user(self, username: str) -> dict[str, Any]:
        """Get user by username.

        Args:
            username: Username.

        Returns:
            User data.
        """
        response = await self._request("GET", f"/api/v1/users/{username}")
        return response.json()  # type: ignore[no-any-return]

    async def create_pull_request(self, params: CreatePullRequestParams) -> dict[str, Any]:
        """Create a pull request.

        Args:
            params: Pull request creation parameters.

        Returns:
            Created pull request data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{params.owner}/{params.repo}/pulls",
            json={
                "title": params.title,
                "body": params.body,
                "head": params.head,
                "base": params.base,
            },
        )
        return response.json()  # type: ignore[no-any-return]
