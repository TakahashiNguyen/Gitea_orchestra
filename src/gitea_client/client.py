"""Gitea REST API Client.

Wrapper for interacting with Gitea API.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx

from src.config import settings
from src.observability.logging import get_logger

logger = get_logger(__name__)


class GiteaAPIError(Exception):
    """Exception raised for Gitea API errors.

    Attributes:
        message: Error message.
        status_code: HTTP status code.
        response: Optional response body as dictionary.
    """

    def __init__(self, message: str, status_code: int, response: dict[str, Any] | None = None) -> None:
        """Initialize the exception.

        Args:
            message: Error message.
            status_code: HTTP status code.
            response: Optional response body.
        """
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class GiteaClient:
    """Async client for Gitea REST API.

    Attributes:
        base_url: Gitea server base URL.
        token: Authentication token.
        timeout: Request timeout in seconds.
    """

    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        """Initialize the Gitea client.

        Args:
            base_url: Gitea server base URL. Defaults to settings.GITEA_URL.
            token: Authentication token. Defaults to settings.GITEA_TOKEN.
            timeout: Request timeout in seconds.
        """
        self.base_url = base_url or settings.GITEA_URL
        self.token = token or settings.GITEA_TOKEN
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> GiteaClient:
        """Enter async context manager.

        Returns:
            Self for chaining.
        """
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"token {self.token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=self.timeout,
        )
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: Any) -> None:
        """Exit async context manager and close client."""
        if self._client:
            await self._client.aclose()

    @property
    def client(self) -> httpx.AsyncClient:
        """Get the HTTP client.

        Returns:
            AsyncClient instance.

        Raises:
            RuntimeError: If client not initialized.
        """
        if not self._client:
            raise RuntimeError("Client not initialized. Use async context manager.")
        return self._client

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> httpx.Response:
        """Make HTTP request with error handling.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: API path.
            **kwargs: Additional arguments for httpx request.

        Returns:
            HTTP response.

        Raises:
            GiteaAPIError: On HTTP error or request failure.
        """
        from urllib.parse import urljoin
        url = urljoin(self.base_url + "/", path.lstrip("/"))
        try:
            response = await self.client.request(method, url, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as e:
            logger.error(
                "Gitea API error",
                method=method,
                path=path,
                status_code=e.response.status_code,
                response=e.response.text,
            )
            raise GiteaAPIError(
                f"Gitea API error: {e.response.status_code}",
                e.response.status_code,
                e.response.json() if e.response.content else None,
            )
        except httpx.RequestError as e:
            logger.error("Gitea request failed", method=method, path=path, error=str(e))
            raise GiteaAPIError(f"Request failed: {e}", 0)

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

    # Issue operations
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
        owner: str,
        repo: str,
        state: str = "open",
        labels: str | None = None,
        page: int = 1,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List issues for a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            state: Issue state (open, closed, all).
            labels: Comma-separated label names.
            page: Page number.
            limit: Items per page.

        Returns:
            List of issue data dictionaries.
        """
        params: dict[str, Any] = {"state": state, "page": page, "limit": limit}
        if labels:
            params["labels"] = labels
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/issues",
            params=params,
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

    # Pull Request operations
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
        owner: str,
        repo: str,
        state: str = "open",
        page: int = 1,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List pull requests for a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            state: PR state (open, closed, all).
            page: Page number.
            limit: Items per page.

        Returns:
            List of pull request data.
        """
        params = {"state": state, "page": page, "limit": limit}
        response = await self._request(
            "GET",
            f"/api/v1/repos/{owner}/{repo}/pulls",
            params=params,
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

    async def create_pr_review(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        body: str,
        event: str = "COMMENT",
    ) -> dict[str, Any]:
        """Create a pull request review.

        Args:
            owner: Repository owner.
            repo: Repository name.
            pr_number: Pull request number.
            body: Review body.
            event: Review event (COMMENT, APPROVE, REQUEST_CHANGES).

        Returns:
            Created review data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
            json={"body": body, "event": event},
        )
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
        owner: str,
        repo: str,
        filepath: str,
        content: str,
        message: str,
        branch: str = "main",
    ) -> dict[str, Any]:
        """Create a new file in repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            filepath: File path.
            content: File content.
            message: Commit message.
            branch: Target branch.

        Returns:
            Created file data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/contents/{filepath}",
            json={
                "content": base64.b64encode(content.encode()).decode(),
                "message": message,
                "branch": branch,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    async def update_file(
        self,
        owner: str,
        repo: str,
        filepath: str,
        content: str,
        message: str,
        sha: str,
        branch: str = "main",
    ) -> dict[str, Any]:
        """Update an existing file in repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            filepath: File path.
            content: New file content.
            message: Commit message.
            sha: File SHA.
            branch: Target branch.

        Returns:
            Updated file data.
        """
        response = await self._request(
            "PUT",
            f"/api/v1/repos/{owner}/{repo}/contents/{filepath}",
            json={
                "content": base64.b64encode(content.encode()).decode(),
                "message": message,
                "sha": sha,
                "branch": branch,
            },
        )
        return response.json()  # type: ignore[no-any-return]

    async def delete_file(
        self,
        owner: str,
        repo: str,
        filepath: str,
        message: str,
        sha: str,
        branch: str = "main",
    ) -> dict[str, Any]:
        """Delete a file from repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            filepath: File path.
            message: Commit message.
            sha: File SHA.
            branch: Target branch.

        Returns:
            Deletion result data.
        """
        response = await self._request(
            "DELETE",
            f"/api/v1/repos/{owner}/{repo}/contents/{filepath}",
            json={
                "message": message,
                "sha": sha,
                "branch": branch,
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
        owner: str,
        repo: str,
        url: str,
        secret: str,
        events: list[str],
    ) -> dict[str, Any]:
        """Create a webhook for a repository.

        Args:
            owner: Repository owner.
            repo: Repository name.
            url: Webhook URL.
            secret: Webhook secret.
            events: List of event names.

        Returns:
            Created webhook data.
        """
        response = await self._request(
            "POST",
            f"/api/v1/repos/{owner}/{repo}/hooks",
            json={
                "type": "gitea",
                "config": {
                    "url": url,
                    "content_type": "json",
                    "secret": secret,
                },
                "events": events,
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

    # User operations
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


# Convenience function for getting a client instance
async def get_gitea_client() -> GiteaClient:
    """Get a configured Gitea client instance.

    Returns:
        GiteaClient instance.
    """
    return GiteaClient()
