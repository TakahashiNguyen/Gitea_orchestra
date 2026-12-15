"""Playwright E2E tests for Gitea login and admin token verification.

These tests require a running Gitea instance with the admin user created
via the TUI setup script (scripts/orchestra_setup_tui.py).
"""

from __future__ import annotations

import os

import pytest
from playwright.async_api import Page, expect

# Configuration from environment
GITEA_URL = os.getenv("GITEA_URL", "http://localhost:3000")
ADMIN_USER = os.getenv("GITEA_ADMIN_USER", "gitea_admin")
ADMIN_PASSWORD = os.getenv("GITEA_ADMIN_PASSWORD", "admin123")


@pytest.fixture(scope="session")
def gitea_base_url() -> str:
    """Return the base URL for Gitea."""
    return GITEA_URL


@pytest.fixture(scope="session")
def admin_credentials() -> tuple[str, str]:
    """Return admin username and password."""
    return (ADMIN_USER, ADMIN_PASSWORD)


@pytest.mark.asyncio
async def test_gitea_login_page_loads(page: Page, gitea_base_url: str) -> None:
    """Test that Gitea login page loads correctly."""
    await page.goto(f"{gitea_base_url}/user/login")
    await expect(page).to_have_title("Sign In - Gitea: Git with a cup of tea")


@pytest.mark.asyncio
async def test_admin_login_success(
    page: Page, gitea_base_url: str, admin_credentials: tuple[str, str]
) -> None:
    """Test successful admin login and dashboard access."""
    username, password = admin_credentials

    # Navigate to login page
    await page.goto(f"{gitea_base_url}/user/login")

    # Fill login form
    await page.fill('input[name="user_name"]', username)
    await page.fill('input[name="password"]', password)

    # Submit form
    await page.click("button.ui.primary.button")

    # Wait for navigation to dashboard
    await page.wait_for_url(f"{gitea_base_url}/")

    # Verify we're on the dashboard by checking for user avatar/dropdown
    # Use the profile menu dropdown which contains the username
    await expect(page.locator("[role='menu'][aria-label*='Profile and Settings']")).to_be_visible(
        timeout=10000
    )

    # Verify username appears in the UI
    user_element = page.locator("[role='menu'][aria-label*='Profile and Settings']")
    await expect(user_element).to_contain_text(username)


@pytest.mark.asyncio
async def test_admin_token_visible_in_settings(
    page: Page, gitea_base_url: str, admin_credentials: tuple[str, str]
) -> None:
    """Test that the AI Orchestra access token is visible in user settings."""
    username, password = admin_credentials

    # Login first
    await page.goto(f"{gitea_base_url}/user/login")
    await page.fill('input[name="user_name"]', username)
    await page.fill('input[name="password"]', password)
    await page.click("button.ui.primary.button")
    await page.wait_for_url(f"{gitea_base_url}/")

    # Navigate to applications settings
    await page.goto(f"{gitea_base_url}/user/settings/applications")

    # Check for the token in the "Manage Access Tokens" section
    # The token name is generated with a timestamp, so check for prefix
    token_prefix = "ai-orchestra-runner"

    # Wait for the tokens section to load
    await expect(page.locator("text=Manage Access Tokens")).to_be_visible(timeout=10000)

    # Check if our token exists in the list (using the group element)
    token_row = page.locator(f":has-text('{token_prefix}')")
    await expect(token_row.first).to_be_visible(timeout=10000)

    # Verify token has appropriate scopes (repo, admin:repo_hook, etc.)
    # These would be in the token details if expanded
    await expect(token_row.first).to_contain_text(token_prefix)


@pytest.mark.asyncio
async def test_repository_list_accessible(
    page: Page, gitea_base_url: str, admin_credentials: tuple[str, str]
) -> None:
    """Test that the admin can access the repository list."""
    username, password = admin_credentials

    # Login
    await page.goto(f"{gitea_base_url}/user/login")
    await page.fill('input[name="user_name"]', username)
    await page.fill('input[name="password"]', password)
    await page.click("button.ui.primary.button")
    await page.wait_for_url(f"{gitea_base_url}/")

    # Navigate to repositories
    await page.goto(f"{gitea_base_url}/explore/repos")

    # Verify repositories page loads
    await expect(page.locator("text=ai-orchestra-demo")).to_be_visible(timeout=10000)

    # Verify repository is accessible
    repo_link = page.locator("a:has-text('ai-orchestra-demo')")
    await expect(repo_link).to_be_visible(timeout=10000)
    await repo_link.click()
    await page.wait_for_url("**/ai-orchestra-demo**")
