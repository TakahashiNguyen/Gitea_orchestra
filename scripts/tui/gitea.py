"""Gitea bootstrap (admin sign-up, token creation/verification) for the setup TUI."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Final

import httpx

HTTP_OK: Final[int] = 200
HTTP_CONFLICT: Final[int] = 409
HTTP_BAD_REQUEST: Final[int] = 400
HTTP_NO_CONTENT: Final[int] = 204

# Project root (scripts/tui/../..)
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent.parent


class GiteaBootstrap:
    """Creates the admin user and runner token on a fresh Gitea instance."""

    def __init__(
        self, base_url: str, admin_user: str, admin_password: str, token_name: str
    ) -> None:
        """Create a bootstrap helper for one Gitea instance.

        Args:
            base_url: Gitea base URL.
            admin_user: Admin username.
            admin_password: Admin password.
            token_name: Runner access token name.
        """
        self._base_url = base_url
        self._admin_user = admin_user
        self._admin_password = admin_password
        self._token_name = token_name

    async def signup_admin_if_missing(self, admin_email: str) -> None:
        """Sign up the first Gitea user via Playwright if it does not exist yet.

        The first sign-up auto-promotes to site admin, so an admin API
        bootstrap only needs to run once.

        Args:
            admin_email: Admin email address.
        """
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{self._base_url}/api/v1/users/{self._admin_user}")
            if resp.status_code == HTTP_OK:
                print(f"  Admin user '{self._admin_user}' already exists — skipping sign-up")
                return

        # Playwright is optional at import time so this module stays importable in
        # the unit-test job (no Playwright installed there).
        from playwright.async_api import async_playwright

        # The _signup_admin_user function uses module-level constants from
        # tests.e2e.gitea_bootstrap, so we need to set them before calling
        from tests.e2e import gitea_bootstrap

        gitea_bootstrap.ADMIN_USER = self._admin_user
        gitea_bootstrap.ADMIN_PASSWORD = self._admin_password
        gitea_bootstrap.ADMIN_EMAIL = admin_email

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            try:
                await gitea_bootstrap._signup_admin_user(page, self._base_url)
            finally:
                await context.close()
                await browser.close()

    # Name for the auto-created gitea-mcp access token.
    MCP_TOKEN_NAME: Final[str] = "gitea-mcp"

    async def delete_token(
        self, client: httpx.AsyncClient, auth: str, token_name: str | None = None
    ) -> bool:
        """Delete a token by name if it already exists.

        Args:
            client: HTTP client.
            auth: Basic auth header value.
            token_name: Token name to delete (defaults to the runner token).

        Returns:
            True if a token was deleted, False if none was found.
        """
        target = token_name or self._token_name
        resp = await client.get(
            f"{self._base_url}/api/v1/users/{self._admin_user}/tokens",
            headers={"Authorization": auth},
        )
        if resp.status_code >= HTTP_BAD_REQUEST:
            return False
        token_id = next(
            (item.get("id") for item in resp.json() if item.get("name") == target), None
        )
        if token_id is None:
            return False
        resp = await client.delete(
            f"{self._base_url}/api/v1/users/{self._admin_user}/tokens/{token_id}",
            headers={"Authorization": auth},
        )
        return resp.status_code in (HTTP_OK, HTTP_NO_CONTENT)

    async def _create_token_by_name(self, name: str, recreate_on_conflict: bool) -> str:
        """Create a Gitea access token with the given name via the API.

        Args:
            name: Token name to create.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The new access token.

        Raises:
            RuntimeError: If token creation fails or recreation is not allowed.
        """
        auth = (
            "Basic "
            + base64.b64encode(f"{self._admin_user}:{self._admin_password}".encode()).decode()
        )
        payload = {"name": name, "scopes": ["all"]}
        url = f"{self._base_url}/api/v1/users/{self._admin_user}/tokens"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"Authorization": auth}, data=payload)
            text = resp.text
            if resp.status_code == HTTP_CONFLICT or (
                resp.status_code == HTTP_BAD_REQUEST and "has been used already" in text
            ):
                if not recreate_on_conflict:
                    msg = (
                        f"token '{name}' already exists; re-run without --no-restart "
                        "so it is recreated with the new token"
                    )
                    raise RuntimeError(msg)
                print(f"  Token '{name}' already exists, deleting and recreating...")
                await self.delete_token(client, auth, name)
                resp = await client.post(url, headers={"Authorization": auth}, json=payload)
                text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"token creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            token_data = resp.json()
            token = token_data.get("token") or token_data.get("sha1")
            if not token:
                msg = f"token not found in response: {token_data}"
                raise RuntimeError(msg)
            return str(token)

    async def create_runner_token(self, recreate_on_conflict: bool = True) -> str:
        """Create the runner access token via the Gitea API and return its value.

        Args:
            recreate_on_conflict: Delete and recreate the token when it already
                exists (requires the runner to be restarted afterwards).

        Returns:
            The new access token.

        Raises:
            RuntimeError: If token creation fails or recreation is not allowed.
        """
        return await self._create_token_by_name(self._token_name, recreate_on_conflict)

    async def create_mcp_token(self, recreate_on_conflict: bool = True) -> str:
        """Create the gitea-mcp access token via the Gitea API and return its value.

        Args:
            recreate_on_conflict: Delete and recreate the token when it already
                exists (requires re-registration afterwards).

        Returns:
            The new access token.

        Raises:
            RuntimeError: If token creation fails or recreation is not allowed.
        """
        return await self._create_token_by_name(self.MCP_TOKEN_NAME, recreate_on_conflict)

    async def verify_token(self, token: str) -> None:
        """Check that the new token authenticates as the admin user.

        Args:
            token: Access token to verify.

        Raises:
            RuntimeError: If the token does not belong to the admin user.
        """
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{self._base_url}/api/v1/user",
                headers={"Authorization": f"token {token}"},
            )
            resp.raise_for_status()
            user_login = resp.json().get("login")
            if user_login != self._admin_user:
                msg = f"token belongs to {user_login!r}, expected {self._admin_user!r}"
                raise RuntimeError(msg)

    async def create_system_webhook(
        self,
        runner_url: str,
        secret: str,
        recreate_on_conflict: bool = True,
        use_internal_network: bool = True,
    ) -> dict[str, Any]:
        """Create a system-level webhook for all repositories.

        Args:
            runner_url: The AI Orchestra runner URL (e.g., http://host.docker.internal:5647/webhook).
            secret: Webhook secret for HMAC verification.
            recreate_on_conflict: Delete and recreate when it already exists.
            use_internal_network: If True, use internal Docker network address (ai-orchestra-runner:5647)
                instead of host.docker.internal for container-to-container communication.

        Returns:
            The created webhook data.

        Raises:
            RuntimeError: If webhook creation fails or recreation is not allowed.
        """
        # Use internal network address for container-to-container communication
        if use_internal_network and "host.docker.internal" in runner_url:
            runner_url = runner_url.replace("host.docker.internal", "ai-orchestra-runner")
        # Ensure webhook URL has /webhook path for the runner endpoint
        if not runner_url.endswith("/webhook"):
            runner_url = runner_url.rstrip("/") + "/webhook"
        auth = (
            "Basic "
            + base64.b64encode(f"{self._admin_user}:{self._admin_password}".encode()).decode()
        )
        payload = {
            "type": "gitea",
            "config": {
                "url": runner_url,
                "content_type": "json",
                "secret": secret,
            },
            "events": [
                "issue_comment",
                "pull_request_comment",
                "issues",
                "pull_request",
                "push",
                "repository",
                "release",
            ],
            "active": True,
        }
        url = f"{self._base_url}/api/v1/admin/hooks"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code == HTTP_CONFLICT or (
                resp.status_code == HTTP_BAD_REQUEST and "already exists" in text
            ):
                if not recreate_on_conflict:
                    msg = (
                        "system webhook already exists; re-run without --no-restart "
                        "so it is recreated with the new configuration"
                    )
                    raise RuntimeError(msg)
                print("  System webhook already exists, deleting and recreating...")
                # List and delete existing system webhooks
                list_resp = await client.get(
                    f"{self._base_url}/api/v1/admin/hooks",
                    headers={"Authorization": auth},
                )
                if list_resp.status_code == HTTP_OK:
                    for hook in list_resp.json():
                        if hook.get("config", {}).get("url") == runner_url:
                            hook_id = hook.get("id")
                            if hook_id:
                                await client.delete(
                                    f"{self._base_url}/api/v1/admin/hooks/{hook_id}",
                                    headers={"Authorization": auth},
                                )
                resp = await client.post(url, headers={"Authorization": auth}, json=payload)
                text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"system webhook creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

    async def create_repo_webhook(
        self,
        owner: str,
        repo: str,
        runner_url: str,
        secret: str,
        recreate_on_conflict: bool = True,
    ) -> dict[str, Any]:
        """Create a repository-level webhook.

        Args:
            owner: Repository owner.
            repo: Repository name.
            runner_url: The AI Orchestra runner URL.
            secret: Webhook secret for HMAC verification.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The created webhook data.

        Raises:
            RuntimeError: If webhook creation fails or recreation is not allowed.
        """
        # Ensure webhook URL has /webhook path for the runner endpoint
        if not runner_url.endswith("/webhook"):
            runner_url = runner_url.rstrip("/") + "/webhook"
        auth = (
            "Basic "
            + base64.b64encode(f"{self._admin_user}:{self._admin_password}".encode()).decode()
        )
        payload = {
            "type": "gitea",
            "config": {
                "url": runner_url,
                "content_type": "json",
                "secret": secret,
            },
            "events": [
                "issue_comment",
                "pull_request_comment",
                "issues",
                "pull_request",
                "push",
                "repository",
                "release",
            ],
            "active": True,
        }
        url = f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks"

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, headers={"Authorization": auth}, json=payload)
            text = resp.text
            if resp.status_code == HTTP_CONFLICT or (
                resp.status_code == HTTP_BAD_REQUEST and "already exists" in text
            ):
                if not recreate_on_conflict:
                    msg = (
                        f"repo webhook for {owner}/{repo} already exists; "
                        "re-run without --no-restart to recreate"
                    )
                    raise RuntimeError(msg)
                print(
                    f"  Repo webhook for {owner}/{repo} already exists, deleting and recreating..."
                )
                # List and delete existing repo webhooks matching our URL
                list_resp = await client.get(
                    f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks",
                    headers={"Authorization": auth},
                )
                if list_resp.status_code == HTTP_OK:
                    for hook in list_resp.json():
                        if hook.get("config", {}).get("url") == runner_url:
                            hook_id = hook.get("id")
                            if hook_id:
                                await client.delete(
                                    f"{self._base_url}/api/v1/repos/{owner}/{repo}/hooks/{hook_id}",
                                    headers={"Authorization": auth},
                                )
                resp = await client.post(url, headers={"Authorization": auth}, json=payload)
                text = resp.text

            if resp.status_code >= HTTP_BAD_REQUEST:
                msg = f"repo webhook creation failed ({resp.status_code}): {text}"
                raise RuntimeError(msg)
            return resp.json()  # type: ignore[no-any-return]

    async def create_template_repo(
        self,
        name: str,
        description: str = "",
        runner_url: str = "",
        secret: str = "",
        recreate_on_conflict: bool = True,
    ) -> dict[str, Any]:
        """Create a template repository with webhook configured.

        Args:
            name: Repository name.
            description: Repository description.
            runner_url: Runner URL for webhook.
            secret: Webhook secret.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The created repository data.
        """
        auth = (
            "Basic "
            + base64.b64encode(f"{self._admin_user}:{self._admin_password}".encode()).decode()
        )
        # Check if repo exists
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{self._base_url}/api/v1/repos/{self._admin_user}/{name}",
                headers={"Authorization": auth},
            )
            if resp.status_code == HTTP_OK:
                if not recreate_on_conflict:
                    raise RuntimeError(f"template repo '{name}' already exists")
                # Delete existing repo
                del_resp = await client.delete(
                    f"{self._base_url}/api/v1/repos/{self._admin_user}/{name}",
                    headers={"Authorization": auth},
                )
                if del_resp.status_code >= HTTP_BAD_REQUEST:
                    raise RuntimeError(f"failed to delete existing template repo: {del_resp.text}")

        # Create template repo
        payload = {
            "name": name,
            "description": description,
            "private": False,
            "auto_init": True,
            "default_branch": "main",
            "template": True,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{self._base_url}/api/v1/user/repos",
                headers={"Authorization": auth},
                json=payload,
            )
            if resp.status_code >= HTTP_BAD_REQUEST:
                raise RuntimeError(
                    f"template repo creation failed ({resp.status_code}): {resp.text}"
                )
            repo_data = resp.json()

            # Create webhook for template repo if runner_url provided
            if runner_url and secret:
                webhook_payload = {
                    "type": "gitea",
                    "config": {
                        "url": runner_url
                        if runner_url.endswith("/webhook")
                        else runner_url.rstrip("/") + "/webhook",
                        "content_type": "json",
                        "secret": secret,
                    },
                    "events": [
                        "issue_comment",
                        "pull_request_comment",
                        "issues",
                        "pull_request",
                        "push",
                        "repository",
                        "release",
                    ],
                    "active": True,
                }
                hook_resp = await client.post(
                    f"{self._base_url}/api/v1/repos/{self._admin_user}/{name}/hooks",
                    headers={"Authorization": auth},
                    json=webhook_payload,
                )
                if hook_resp.status_code >= HTTP_BAD_REQUEST:
                    print(f"  Warning: template repo webhook creation failed: {hook_resp.text}")

            return repo_data  # type: ignore[no-any-return]
