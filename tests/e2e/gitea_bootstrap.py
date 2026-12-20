"""Playwright-based Gitea bootstrap for CI e2e tests.

Creates the first admin user via browser sign-up (which auto-promotes to site
admin), then creates the access token and demo repository via Gitea API.

Usage:
    python tests/e2e/gitea_bootstrap.py

Environment:
    GITEA_ADMIN_USER: Username for the first (admin) user.
    GITEA_ADMIN_PASSWORD: Password for the first (admin) user.
    GITEA_ADMIN_EMAIL: Email for the first (admin) user.
    GITEA_DEMO_REPO: Name of the demo repository to create.
    GITEA_TOKEN_NAME: Name of the runner access token to create.
    E2E_PROJECT_NAME: Docker compose project name (optional).
"""

from __future__ import annotations

import asyncio
import base64
import os
import sys
from pathlib import Path
from typing import Final

import docker
from docker.errors import DockerException
from playwright.async_api import APIRequestContext, Page, async_playwright

# Configuration from environment (matches CI e2e-tests job)
ADMIN_USER: Final[str] = os.getenv("GITEA_ADMIN_USER", "gitea_admin")
ADMIN_PASSWORD: Final[str] = os.getenv("GITEA_ADMIN_PASSWORD", "admin123")
ADMIN_EMAIL: Final[str] = os.getenv("GITEA_ADMIN_EMAIL", "admin@example.com")
DEMO_REPO: Final[str] = os.getenv("GITEA_DEMO_REPO", "ai-orchestra-demo")
TOKEN_NAME: Final[str] = os.getenv("GITEA_TOKEN_NAME", "ai-orchestra-runner")

_HTTP_BAD_REQUEST = 400

_PROJECT_ROOT = Path(__file__).parent.parent.parent


def _get_e2e_project_name() -> str | None:
    """Get the e2e project name from environment if set."""
    return os.getenv("E2E_PROJECT_NAME")


def _get_compose_port(service: str, container_port: int) -> int | None:
    """Get the host port mapped to a container port for a service via docker-py."""
    project_name = _get_e2e_project_name() or _PROJECT_ROOT.name.lower()
    try:
        client = docker.from_env()
    except DockerException:
        return None
    try:
        containers = client.containers.list(
            filters={"label": f"com.docker.compose.project={project_name}"}
        )
    except DockerException:
        return None
    finally:
        client.close()
    for container in containers:
        if container.labels.get("com.docker.compose.service") != service:
            continue
        ports = (container.attrs.get("NetworkSettings") or {}).get("Ports") or {}
        bindings = ports.get(f"{container_port}/tcp") or []
        if bindings:
            try:
                return int(bindings[0]["HostPort"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def _resolve_gitea_url() -> str:
    """Resolve the actual Gitea URL (compose dynamic port or CI services block)."""
    port = _get_compose_port("gitea", 3000)
    if port:
        return f"http://localhost:{port}"
    return os.getenv("GITEA_URL", "http://localhost:3000")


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


async def _create_access_token(api: APIRequestContext) -> str:
    """Create the AI Orchestra runner access token via Gitea API."""
    # Gitea 28.4 expects the "name" field (not "token_name")
    resp = await api.post(
        f"/api/v1/users/{ADMIN_USER}/tokens",
        headers={"Authorization": _basic_auth_header()},
        data={"name": TOKEN_NAME, "scopes": ["all"]},
    )
    if resp.status >= _HTTP_BAD_REQUEST:
        raise GiteaBootstrapError(resp.status, await resp.text())
    token_payload = await resp.json()
    token_sha1 = str(token_payload.get("sha1", "") or "")
    if token_sha1:
        # Let CI hand the real token to the runner (see ci.yml restart step);
        # written unmasked because the runner needs it as a compose env var.
        print(f"Created access token for '{TOKEN_NAME}': {token_sha1}")
    else:
        print(f"Access token '{TOKEN_NAME}' already exists")
    return token_sha1


async def _create_demo_repo(api: APIRequestContext) -> None:
    """Create the demo repository via Gitea API."""
    resp = await api.post(
        "/api/v1/user/repos",
        headers={"Authorization": _basic_auth_header()},
        data={"name": DEMO_REPO, "auto_init": True},
    )
    if resp.status >= _HTTP_BAD_REQUEST:
        raise GiteaBootstrapError(resp.status, await resp.text())
    print(f"Demo repository '{DEMO_REPO}' created successfully")


async def main() -> int:
    """Run the Gitea bootstrap sequence."""
    base_url = _resolve_gitea_url().rstrip("/")
    print(f"Bootstrapping Gitea at {base_url}")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        exit_code = 0
        token_sha1 = ""
        try:
            await _signup_admin_user(page, base_url)
            # API context for authenticated calls (sign-up session cookies not needed)
            api = await pw.request.new_context(
                base_url=base_url,
                extra_http_headers={"Content-Type": "application/json"},
            )
            try:
                token_sha1 = await _create_access_token(api)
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
        # Output token for GitHub Actions step output (using GITHUB_OUTPUT file)
        if token_sha1:
            github_output = os.getenv("GITHUB_OUTPUT")
            if github_output:
                with Path(github_output).open("a", encoding="utf-8") as f:
                    f.write(f"token={token_sha1}\n")
        return exit_code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
