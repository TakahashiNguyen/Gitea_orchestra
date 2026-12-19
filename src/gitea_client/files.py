"""Gitea Files/Repository API Client.

Client for Gitea file and repository operations.
"""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING, Any

from src.gitea_client.base import GiteaBaseClient

if TYPE_CHECKING:
    from src.gitea_client.params.file_create import CreateFileParams
    from src.gitea_client.params.file_delete import DeleteFileParams
    from src.gitea_client.params.file_update import UpdateFileParams
    from src.gitea_client.params.webhook_create import CreateWebhookParams


class GiteaFilesClient(GiteaBaseClient):
    """Async client for Gitea Files/Repository API."""

    # Repository operations
    async def get_repo(self, owner: str, repo: str) -> dict[str, Any]:
        """Get repository information.

        Args:
            owner: Repository owner.
            repo: Repository name.

        Returns:
            Repository data as dictionary.
        """
        response = await self._request("GET", f"/api/v1/repos/{owner}/{repo}")
        return response.json()  # type: ignore[no-any-return]

    async def list_repos(self, owner: str) -> list[dict[str, Any]]:
        """List repositories for an owner.

        Args:
            owner: Owner username.

        Returns:
            List of repository data dictionaries.
        """
        response = await self._request("GET", f"/api/v1/users/{owner}/repos")
        return response.json()  # type: ignore[no-any-return]

    # Git operations
    async def get_file_content(
        self,
        owner: str,
        repo: str,
        filepath: str,
        ref: str = "main",
    ) -> dict[str, Any]:
        """Get file content from repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            filepath: File path.
            ref: Git reference (branch, tag, commit).

        Returns:
            File content data.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/contents/{filepath}",
            params={"ref": ref},
        )
        return response.json()  # type: ignore[no-any-return]

    async def get_repo_tree(
        self,
        owner: str,
        repo: str,
        ref: str = "main",
        recursive: bool = True,
    ) -> dict[str, Any]:
        """Get repository tree (file listing).

        Args:
            owner: Repository owner.
            repo: Repository name.
            ref: Git reference.
            recursive: Whether to list recursively.

        Returns:
            Repository tree data.
        """
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/git/trees/{ref}",
            params={"recursive": str(recursive).lower()},
        )
        return response.json()  # type: ignore[no-any-return]

    async def create_file(
        self,
        params: CreateFileParams,
    ) -> dict[str, Any]:
        """Create a new file in repository.

        Args:
            params: Parameters for creating a file.

        Returns:
            Created file data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{params.owner}/{params.repo}/contents/{params.filepath}",
            json={
                "content": base64.b64encode(params.content.encode()).decode(),
                "message": params.message,
                "branch": params.branch,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    async def update_file(
        self,
        params: UpdateFileParams,
    ) -> dict[str, Any]:
        """Update an existing file in repository.

        Args:
            params: Parameters for updating a file.

        Returns:
            Updated file data.
        """
        response = await self._request(
            "PUT",
            f"/api/v1/repos/{params.owner}/{params.repo}/contents/{params.filepath}",
            json={
                "content": base64.b64encode(params.content.encode()).decode(),
                "message": params.message,
                "sha": params.sha,
                "branch": params.branch,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    async def delete_file(
        self,
        params: DeleteFileParams,
    ) -> dict[str, Any]:
        """Delete a file from repository.

        Args:
            params: Parameters for deleting a file.

        Returns:
            Deletion result data.
        """
        response = await self._request(
            "DELETE",
            f"/api/v1/repos/{params.owner}/{params.repo}/contents/{params.filepath}",
            json={
                "message": params.message,
                "sha": params.sha,
                "branch": params.branch,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    # Branch operations
    async def create_branch(
        self,
        owner: str,
        repo: str,
        branch_name: str,
        from_branch: str = "main",
    ) -> dict[str, Any]:
        """Create a new branch.

        Args:
            owner: Repository owner.
            repo: Repository name.
            branch_name: New branch name.
            from_branch: Source branch.

        Returns:
            Created branch reference data.
        """
        # Get the SHA of the source branch
        refs = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/git/refs/heads/{from_branch}",
        )
        ref_data = refs.json()
        sha = ref_data["object"]["sha"]

        # Create new branch reference
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/git/refs",
            json={
                "ref": f"refs/heads/{branch_name}",
                "sha": sha,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    # Webhook operations
    async def create_webhook(
        self,
        params: CreateWebhookParams,
    ) -> dict[str, Any]:
        """Create a webhook for a repository.

        Args:
            params: Parameters for creating a webhook.

        Returns:
            Created webhook data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{params.owner}/{params.repo}/hooks",
            json={
                "type": "gitea",
                "config": {
                    "url": params.url,
                    "content_type": "json",
                    "secret": params.secret,
                },
                "events": params.events,
                "active": True,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    async def list_webhooks(self, owner: str, repo: str) -> list[dict[str, Any]]:
        """List webhooks for a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.

        Returns:
            List of webhook data.
        """
        response = await self._request("GET", f"/api/v1/repos/{owner}/{repo}/hooks")
        return response.json()  # type: ignore[no-any-return]

    async def delete_webhook(self, owner: str, repo: str, hook_id: int) -> None:
        """Delete a webhook.

        Args:
            owner: Repository owner.
            repo: Repository name.
            hook_id: Webhook ID.
        """
        await self._request("DELETE", f"/api/v1/repos/{owner}/{repo}/hooks/{hook_id}")
