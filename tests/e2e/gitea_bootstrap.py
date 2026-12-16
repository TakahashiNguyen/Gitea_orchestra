"""Playwright-based Gitea bootstrap for CI e2e tests.

Creates the first admin user via browser sign-up (which auto-promotes to site
admin), then creates the access token and demo repository via Gitea API.

Usage:
    GITEA_URL=http://localhost:3000 python tests/e2e/gitea_bootstrap.py

Environment:
    GITEA_URL: Base URL of the Gitea instance.
    GITEA_ADMIN_USER: Username for the first (admin) user.
    GITEA_ADMIN_PASSWORD: Password for the first (admin) user.
    GITEA_ADMIN_EMAIL: Email for the first (admin) user.
    GITEA_DEMO_REPO: Name of the demo repository to create.
    GITEA_TOKEN_NAME: Name of the runner access token to create.
"""

from __future__ import annotations

import asyncio
import base64
import os
import sys
from typing import Final

from playwright.async_api import APIRequestContext, Page, async_playwright

# Configuration from environment (matches CI e2e-tests job)
GITEA_URL: Final[str] = os.getenv("GITEA_URL", "http://localhost:3000")
ADMIN_USER: Final[str] = os.getenv("GITEA_ADMIN_USER", "gitea_admin")
ADMIN_PASSWORD: Final[str] = os.getenv("GITEA_ADMIN_PASSWORD", "admin123")
ADMIN_EMAIL: Final[str] = os.getenv("GITEA_ADMIN_EMAIL", "admin@example.com")
DEMO_REPO: Final[str] = os.getenv("GITEA_DEMO_REPO", "ai-orchestra-demo")
TOKEN_NAME: Final[str] = os.getenv("GITEA_TOKEN_NAME", "ai-orchestra-runner")


class GiteaBootstrapError(RuntimeError):
    """Raised when a Gitea API bootstrap step fails."""

    def __init__(self, status_code: int, body: str) -> None:
        """Build the error with the HTTP status and response body."""
        super().__init__(f"Gitea bootstrap call failed ({status_code}): {body}")
        self.status_code: Final[int] = status_code
        self.body: Final[str] = body


def _basic_auth_header() -> str:
    """Build the Basic auth header for the admin user's API calls."""
    return "Basic " + base64.b64encode(f"{ADMIN_USER}:{ADMIN_PASSWORD}".encode()).decode()


async def _signup_admin_user(
    page: Page,
    base_url: str,
    user_name: str | None = None,
    password: str | None = None,
    email: str | None = None,
) -> None:
    """Sign up the first user via the browser form (auto-promotes to site admin).

    Args:
        page: Playwright page to drive.
        base_url: Gitea base URL.
        user_name: Username (defaults to GITEA_ADMIN_USER).
        password: Password (defaults to GITEA_ADMIN_PASSWORD).
        email: Email (defaults to GITEA_ADMIN_EMAIL).
    """
    user_name = user_name or ADMIN_USER
    password = password or ADMIN_PASSWORD
    email = email or ADMIN_EMAIL
    await page.goto(f"{base_url}/user/sign_up")
    await page.wait_for_selector('input[name="user_name"]', timeout=10000)

    # Gitea 28.4 sign-up fields: user_name, email, password, retype (no __csrf)
    await page.fill('input[name="user_name"]', user_name)
    await page.fill('input[name="email"]', email)
    await page.fill('input[name="password"]', password)
    await page.fill('input[name="retype"]', password)

    # Gitea 28.4 submit button text is "Register Account"
    await page.click('button.ui.primary.button:has-text("Register Account")')

    # Wait for redirect to the dashboard; "load" only, since the dashboard
    # keeps polling (heatmap/repo search) so networkidle never settles
    await page.wait_for_url(f"{base_url}/", timeout=30000)
    await page.wait_for_selector("[role='menu'][aria-label*='Profile and Settings']", timeout=10000)
    print(f"Admin user '{user_name}' created and logged in")


async def _create_access_token(api: APIRequestContext) -> None:
    """Create the AI Orchestra runner access token via Gitea API."""
    # Gitea 28.4 expects the "name" field (not "token_name")
    resp = await api.post(
        f"/api/v1/users/{ADMIN_USER}/tokens",
        headers={"Authorization": _basic_auth_header()},
        data={"name": TOKEN_NAME, "scopes": ["all"]},
    )
    if resp.status >= 400:
        raise GiteaBootstrapError(resp.status, await resp.text())
    token_payload = await resp.json()
    token_sha1 = token_payload.get("sha1", "")
    if token_sha1:
        # Let CI hand the real token to the runner (see ci.yml restart step);
        # written unmasked because the runner needs it as a compose env var.
        print(f"Created access token for '{TOKEN_NAME}': {token_sha1}")
    else:
        print(f"Access token '{TOKEN_NAME}' already exists")


async def _create_demo_repo(api: APIRequestContext) -> None:
    """Create the demo repository via Gitea API."""
    resp = await api.post(
        "/api/v1/user/repos",
        headers={"Authorization": _basic_auth_header()},
        data={"name": DEMO_REPO, "auto_init": True},
    )
    if resp.status >= 400:
        raise GiteaBootstrapError(resp.status, await resp.text())
    print(f"Demo repository '{DEMO_REPO}' created successfully")


async def main() -> int:
    """Run the Gitea bootstrap sequence."""
    base_url = GITEA_URL.rstrip("/")
    print(f"Bootstrapping Gitea at {base_url}")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        exit_code = 0
        try:
            await _signup_admin_user(page, base_url)
            # API context for authenticated calls (sign-up session cookies not needed)
            api = await pw.request.new_context(
                base_url=base_url,
                extra_http_headers={"Content-Type": "application/json"},
            )
            try:
                await _create_access_token(api)
                await _create_demo_repo(api)
                print("Gitea bootstrap completed successfully")
            finally:
                await api.dispose()
        except Exception as e:
            print(f"Bootstrap failed: {e}", file=sys.stderr)
            exit_code = 1
        finally:
            await context.close()
            await browser.close()
        return exit_code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
