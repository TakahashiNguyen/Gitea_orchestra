"""E2E tests for Gitea web interaction using Playwright."""

import pytest
from playwright.async_api import Page, expect

from src.gitea_orchestra.config import settings
import subprocess


def get_gitea_host() -> str:
    """Get Gitea host URL from docker-compose port mapping."""
    try:
        result = subprocess.run(
            ["docker-compose", "port", "gitea", "3000"],
            capture_output=True,
            text=True,
            check=True,
            cwd=".",
        )
        host_port = result.stdout.strip()
        # Replace 0.0.0.0 with localhost for browser access
        if host_port.startswith("0.0.0.0:"):
            host_port = host_port.replace("0.0.0.0:", "localhost:")
        return f"http://{host_port}"  # noqa: TRY300
    except Exception:
        return settings.gitea_host


# Override settings.gitea_host for tests
settings.gitea_host = get_gitea_host()


@pytest.mark.asyncio
class TestGiteaLogin:
    """Tests for Gitea login flow."""

    @pytest.mark.asyncio
    async def test_login_success(self, gitea_page: Page) -> None:
        """Test successful login to Gitea."""
        # Should be on dashboard after login (root path)
        await expect(gitea_page).to_have_url(f"{settings.gitea_host}/")

        # Check for user avatar/dropdown in header - target the menu button with gitea_admin accessible name
        await expect(
            gitea_page.get_by_role("menu", name="Profile and Settings").first
        ).to_be_visible()

    @pytest.mark.asyncio
    async def test_login_page_elements(self, page: Page) -> None:
        """Test login page has expected elements."""
        await page.goto(f"{settings.gitea_host}/user/login")

        # Check form elements (password field has id="password")
        await expect(page.locator("#user_name")).to_be_visible()
        await expect(page.locator("#password")).to_be_visible()
        await expect(page.locator('button:has-text("Sign In")')).to_be_visible()


class TestGiteaInfrastructure:
    """Tests to verify Gitea infrastructure is running correctly."""

    @pytest.mark.asyncio
    async def test_gitea_homepage_accessible(self, page: Page) -> None:
        """Test Gitea homepage loads without auth."""
        await page.goto(settings.gitea_host)
        await expect(page).to_have_title("Gitea: Git with a cup of tea")

    @pytest.mark.asyncio
    async def test_gitea_signup_page(self, page: Page) -> None:
        """Test signup page is accessible."""
        await page.goto(f"{settings.gitea_host}/user/sign_up")
        await expect(page.locator("#user_name")).to_be_visible()
        await expect(page.locator("#email")).to_be_visible()

    @pytest.mark.asyncio
    async def test_gitea_explore_page(self, gitea_page: Page) -> None:
        """Test explore page is accessible after login."""
        await gitea_page.goto(f"{settings.gitea_host}/explore/repos")
        # Gitea 28.4 - verify we're on explore page by checking searchbox role
        await expect(gitea_page.get_by_role("searchbox")).to_be_visible()
