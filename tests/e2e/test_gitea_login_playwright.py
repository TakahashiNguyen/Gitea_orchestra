"""Playwright E2E tests for Gitea login and admin token verification.

These tests require a running Gitea instance and the admin user to be created
via the setup_gitea_admin.sh script.
"""

from __future__ import annotations

import os

import pytest
from playwright.async_api import Page, expect

# Configuration from environment
GITEA_URL = os.getenv("GITEA_URL", "http://localhost:3000")
ADMIN_USER = os.getenv("GITEA_ADMIN_USER", "admin")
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
    await expect(page).to_have_title("Sign in · Gitea: AI Orchestra")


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
    await page.click('button[type="submit"]')

    # Wait for navigation to dashboard
    await page.wait_for_url(f"{gitea_base_url}/")

    # Verify we're on the dashboard by checking for user avatar/dropdown
    await expect(page.locator(".user-avatar, .dropdown-toggle, [data-user-menu]")).to_be_visible(
        timeout=10000
    )

    # Verify username appears in the UI
    user_element = page.locator(".user-avatar, .dropdown-toggle, [data-user-menu]").first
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
    await page.click('button[type="submit"]')
    await page.wait_for_url(f"{gitea_base_url}/")

    # Navigate to applications settings
    await page.goto(f"{gitea_base_url}/user/settings/applications")

    # Check for the token in the "Manage Access Tokens" section
    # The token name should be "ai-orchestra-runner" (from setup script)
    token_name = "ai-orchestra-runner"

    # Wait for the tokens table to load
    await expect(page.locator("table, .ui.table, .token-list")).to_be_visible(timeout=10000)

    # Check if our token exists in the list
    token_row = page.locator(f"tr:has-text('{token_name}'), .token-item:has-text('{token_name}')")
    await expect(token_row).to_be_visible(timeout=10000)

    # Verify token has appropriate scopes (repo, admin:repo_hook, etc.)
    await expect(token_row).to_contain_text("repo")
    await expect(token_row).to_contain_text("admin:repo_hook")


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
    await page.click('button[type="submit"]')
    await page.wait_for_url(f"{gitea_base_url}/")

    # Navigate to repositories
    await page.goto(f"{gitea_base_url}/explore/repos")

    # Verify repositories page loads
    await expect(page.locator(".repo-list, .repository-list, table")).to_be_visible(timeout=10000)

    # Check for the initial demo repository
    await expect(page.locator("text=ai-orchestra-demo")).to_be_visible(timeout=10000)
