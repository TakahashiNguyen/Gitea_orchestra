"""Gitea auth helpers (admin sign-up, token creation/verification)."""

from __future__ import annotations

import base64
from typing import Final

import httpx

HTTP_OK: Final[int] = 200
HTTP_CONFLICT: Final[int] = 409
HTTP_BAD_REQUEST: Final[int] = 400
HTTP_NO_CONTENT: Final[int] = 204


class GiteaAuth:
    """Authentication helpers for a Gitea instance (admin user)."""

    def __init__(
        self, base_url: str, admin_user: str, admin_password: str, token_name: str
    ) -> None:
        """Create an auth helper for one Gitea instance.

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

    # Name for the auto-created gitea-mcp access token.
    MCP_TOKEN_NAME: Final[str] = "gitea-mcp"

    def _auth_header(self) -> str:
        """Return a Basic auth header value for the admin user."""
        raw = f"{self._admin_user}:{self._admin_password}".encode()
        return "Basic " + base64.b64encode(raw).decode()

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
        from playwright.async_api import async_playwright  # noqa: PLC0415

        from tests.e2e import gitea_bootstrap  # noqa: PLC0415

        gitea_bootstrap.ADMIN_USER = self._admin_user  # type: ignore[misc]
        gitea_bootstrap.ADMIN_PASSWORD = self._admin_password  # type: ignore[misc]
        gitea_bootstrap.ADMIN_EMAIL = admin_email  # type: ignore[misc]

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            try:
                await gitea_bootstrap._signup_admin_user(page, self._base_url)
            finally:
                await context.close()
                await browser.close()

    async def delete_token(
        self, client: httpx.AsyncClient, token_name: str | None = None
    ) -> bool:
        """Delete a token by name if it already exists.

        Args:
            client: HTTP client.
            token_name: Token name to delete (defaults to the runner token).

        Returns:
            True if a token was deleted, False if none was found.
        """
        target = token_name or self._token_name
        auth = self._auth_header()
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

    async def _create_token_by_name(
        self, name: str, recreate_on_conflict: bool
    ) -> str:
        """Create a Gitea access token with the given name via the API.

        Args:
            name: Token name to create.
            recreate_on_conflict: Delete and recreate when it already exists.

        Returns:
            The new access token.

        Raises:
            RuntimeError: If token creation fails or recreation is not allowed.
        """
        auth = self._auth_header()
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
                await self.delete_token(client, name)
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
