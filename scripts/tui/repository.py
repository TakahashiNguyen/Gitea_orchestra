"""Gitea repository management (template, branch protection, archive)."""

from __future__ import annotations

import base64
from typing import Final, TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from .webhook import GiteaWebhook

HTTP_OK: Final[int] = 200
HTTP_BAD_REQUEST: Final[int] = 400


class GiteaRepository:
    """Repository management for Gitea (template, branch protection, archive)."""

    def __init__(self, base_url: str, admin_user: str, admin_password: str) -> None:
        """Create a repository helper for one Gitea instance.

        Args:
            base_url: Gitea base URL.
            admin_user: Admin username.
            admin_password: Admin password.
        """
        self._base_url = base_url
        self._admin_user = admin_user
        self._admin_password = admin_password

    def _auth_header(self) -> str:
        """Return a Basic auth header value for the admin user."""
        raw = f"{self._admin_user}:{self._admin_password}".encode()
        return "Basic " + base64.b64encode(raw).decode()

    async def create_template_repo(  # noqa: PLR0913
        self,
        owner: str,
        repo: str,
        *,
        description: str = "",
        runner_url: str = "",
        secret: str = "",
        private: bool = False,
        recreate_on_conflict: bool = True,
        webhook: "GiteaWebhook | None" = None,
    ) -> dict[str, object]:
        """Create a template repository with webhook and branch protection.

        The repo is created as a template, then branch protection is added on
        ``main`` (no direct push, PR required) and the repo is archived so it
        cannot be edited directly.

        Args:
            owner: Repository owner.
            repo: Repository name.
            description: Repository description.
            runner_url: The AI Orchestra runner URL (for webhook).
            secret: Webhook secret for HMAC verification.
            private: Whether the repository should be private.
            recreate_on_conflict: Delete and recreate when it already exists.
            webhook: Optional GiteaWebhook instance for creating webhooks.

        Returns:
            The created repository data.
        """
        auth = self._auth_header()

        async with httpx.AsyncClient(timeout=10.0) as client:
            # First, check if repo exists
            resp = await client.get(
                f"{self._base_url}/api/v1/repos/{owner}/{repo}",
                headers={"Authorization": auth},
            )

            if resp.status_code == HTTP_OK:
                if not recreate_on_conflict:
                    msg = f"Repository {owner}/{repo} already exists"
                    raise RuntimeError(msg)
                print(f"  Repository {owner}/{repo} already exists, deleting and recreating...")
                resp = await client.delete(
                    f"{self._base_url}/api/v1/repos/{owner}/{repo}",
                    headers={"Authorization": auth},
                )
                if resp.status_code >= HTTP_BAD_REQUEST:
                    msg = f"Failed to delete existing repo: {resp.text}"
                    raise RuntimeError(msg)

            # Create the repository
            payload = {
                "name": repo,
                "description": description,
                "private": private,
                "auto_init": True,
                "default_branch": "main",
                "template": True,
            }

            # If owner is not the admin user, it must be an organization
            if owner != self._admin_user:
                payload["owner"] = owner

            resp = await client.post(
                f"{self._base_url}/api/v1/user/repos",
                headers={"Authorization": auth},
                json=payload,
            )
            text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"Repository creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)

            repo_data = resp.json()
            print(f"  Template repository {owner}/{repo} created")

            # Create webhook if runner_url and secret provided
            if runner_url and secret and webhook is not None:
                try:
                    await webhook.create_repo_webhook(
                        owner, repo, runner_url, secret, recreate_on_conflict
                    )
                    print(f"  Webhook registered for {owner}/{repo}")
                except Exception as e:
                    print(f"  Warning: Failed to create webhook: {e}")

            # Add branch protection on main: no direct push, PR required
            try:
                await self.add_branch_protection(owner, repo, branch="main")
                print(f"  Branch protection enabled on main for {owner}/{repo}")
            except Exception as e:
                print(f"  Warning: Failed to add branch protection: {e}")

            # Archive the template repo so it cannot be edited directly
            try:
                await self.archive_repo(owner, repo)
                print(f"  Template repository {owner}/{repo} archived (read-only)")
            except Exception as e:
                print(f"  Warning: Failed to archive repo: {e}")

            return repo_data  # type: ignore[no-any-return]

    async def add_branch_protection(
        self,
        owner: str,
        repo: str,
        branch: str = "main",
        *,
        enable_push: bool = False,
        required_approving_reviews: int = 1,
        include_administrators: bool = True,
    ) -> dict[str, object]:
        """Protect a branch so direct push is blocked and PR is required.

        Gitea requires ``new_commit_id`` on the payload, so we fetch the latest
        commit SHA for the branch before calling the API.

        Args:
            owner: Repository owner.
            repo: Repository name.
            branch: Branch name to protect (default: main).
            enable_push: Allow direct push to protected branch (default: False).
            required_approving_reviews: Number of required reviews (default: 1).
            include_administrators: Apply protection to administrators too (default: True).

        Returns:
            The API response data.

        Raises:
            RuntimeError: If branch protection fails.
        """
        auth = self._auth_header()
        async with httpx.AsyncClient(timeout=10.0) as client:
            # Resolve latest commit SHA for the branch (required by Gitea API)
            resp = await client.get(
                f"{self._base_url}/api/v1/repos/{owner}/{repo}/branches/{branch}",
                headers={"Authorization": auth},
            )
            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"Cannot fetch branch {branch}: {resp.text}"
                raise RuntimeError(msg)
            commit_sha = (resp.json().get("commit") or {}).get("sha")

            payload = {
                "enable_push": enable_push,
                "required_approving_reviews": required_approving_reviews,
                "include_administrators": include_administrators,
                "block_on_required_status_checks": False,
                "bypass_actors": [],
                "required_status_checks": [],
                "required_linear_history": False,
                "allow_empty_merge_commits": True,
                "allow_revokes": True,
                "use_merge_commits": True,
                "use_rebase_merge": True,
                "use_squash_merge": True,
                "use_squash_merge_only": False,
                "signed_off_commits": False,
                "signed_commits": False,
            }
            if commit_sha:
                payload["new_commit_id"] = commit_sha

            url = f"{self._base_url}/api/v1/repos/{owner}/{repo}/branches/{branch}/protection"
            resp = await client.put(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"Branch protection failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

    async def archive_repo(self, owner: str, repo: str) -> dict[str, object]:
        """Archive a repository so it becomes read-only (cannot be edited).

        Args:
            owner: Repository owner.
            repo: Repository name.

        Returns:
            The API response data.

        Raises:
            RuntimeError: If archive fails.
        """
        auth = self._auth_header()
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.patch(
                f"{self._base_url}/api/v1/repos/{owner}/{repo}",
                headers={"Authorization": auth},
                json={"archived": True},
            )
            text = resp.text
            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"Archive failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

    async def create_from_template(
        self,
        template_owner: str,
        template_repo: str,
        new_name: str,
        *,
        new_owner: str | None = None,
        description: str = "",
        private: bool = False,
        recreate_on_conflict: bool = True,
    ) -> dict[str, object]:
        """Create a new repository from a template repository.

        Args:
            template_owner: Owner of the template repository.
            template_repo: Name of the template repository.
            new_name: Name for the new repository.
            new_owner: Owner for the new repo (defaults to admin user).
            description: Description for the new repository.
            private: Whether the new repository should be private.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The created repository data.
        """
        owner = new_owner or self._admin_user
        auth = self._auth_header()

        async with httpx.AsyncClient(timeout=10.0) as client:
            # Check if repo already exists
            resp = await client.get(
                f"{self._base_url}/api/v1/repos/{owner}/{new_name}",
                headers={"Authorization": auth},
            )
            if resp.status_code == HTTP_OK:
                if not recreate_on_conflict:
                    msg = f"Repository {owner}/{new_name} already exists"
                    raise RuntimeError(msg)
                print(f"  Repository {owner}/{new_name} already exists, deleting and recreating...")
                resp = await client.delete(
                    f"{self._base_url}/api/v1/repos/{owner}/{new_name}",
                    headers={"Authorization": auth},
                )
                if resp.status_code >= HTTP_BAD_REQUEST:
                    msg = f"Failed to delete existing repo: {resp.text}"
                    raise RuntimeError(msg)

            payload = {
                "name": new_name,
                "description": description,
                "private": private,
                "owner": owner,
            }
            url = f"{self._base_url}/api/v1/repos/{template_owner}/{template_repo}/generate"
            resp = await client.post(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"Create from template failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]
