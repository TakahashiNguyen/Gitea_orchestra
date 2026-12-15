"""Playwright async fixtures for E2E testing."""

from __future__ import annotations

import asyncio
import hmac
import hashlib
import json
from typing import TYPE_CHECKING

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator
    from playwright.async_api import Browser, BrowserContext, Page
    from playwright.async_api import async_playwright as _async_playwright

try:
    from playwright.async_api import Browser, BrowserContext, Page, async_playwright
except ImportError:  # pragma: no cover - playwright missing (CI unit tests)

    class _NoPlaywright:
        """Placeholder when playwright is not installed (CI unit-test job)."""

    async_playwright = None  # type: ignore[assignment]
    Browser = _NoPlaywright  # type: ignore[assignment]
    BrowserContext = _NoPlaywright  # type: ignore[assignment]
    Page = _NoPlaywright  # type: ignore[assignment]

from src.gitea_orchestra.config import settings
from src.main import app


def _playwright_required() -> None:
    """Skip when playwright is not installed (e.g. CI unit-test job)."""
    if async_playwright is None:
        pytest.skip("playwright is not installed; e2e tests require playwright")


@pytest_asyncio.fixture(scope="function")
async def playwright() -> AsyncGenerator:
    """Playwright instance for each test."""
    _playwright_required()
    async with async_playwright() as pw:  # type: ignore[union-attr]
        yield pw


@pytest_asyncio.fixture(scope="function")
async def browser(playwright: object) -> AsyncGenerator[Browser, None]:
    """Browser instance for each test."""
    browser = await playwright.chromium.launch(
        headless=settings.playwright_headless,
        args=["--no-sandbox", "--disable-setuid-sandbox"],
    )
    yield browser
    await browser.close()


@pytest_asyncio.fixture(scope="function")
async def context(browser: Browser) -> AsyncGenerator[BrowserContext, None]:
    """Browser context for each test."""
    context = await browser.new_context(
        viewport={"width": 1280, "height": 720},
        ignore_https_errors=True,
    )
    yield context
    await context.close()


@pytest_asyncio.fixture(scope="function")
async def page(context: BrowserContext) -> AsyncGenerator[Page, None]:
    """Page for each test."""
    page = await context.new_page()
    page.set_default_timeout(settings.playwright_timeout)
    yield page
    await page.close()


@pytest_asyncio.fixture(scope="function")
async def gitea_page(page: Page) -> AsyncGenerator[Page, None]:
    """Page logged into Gitea."""
    # Navigate to Gitea
    await page.goto(f"{settings.gitea_host}/user/login")

    # Wait for login form
    await page.wait_for_selector("#user_name", state="visible")

    # Fill login form (password field has id="password")
    await page.fill("#user_name", settings.gitea_admin_user)
    await page.fill("#password", settings.gitea_admin_password)

    # Submit - use text selector
    await page.click('button:has-text("Sign In")')

    # Wait for redirect - handle forced password change on first login
    await page.wait_for_url(f"{settings.gitea_host}/**", wait_until="domcontentloaded")

    # If forced to change password, fill the form and submit
    if "/user/settings/change_password" in page.url:
        await page.fill('input[name="password"]', settings.gitea_admin_password)
        await page.fill('input[name="retype"]', settings.gitea_admin_password)
        await page.click('button:has-text("Update Password")')
        await page.wait_for_url(f"{settings.gitea_host}/**", wait_until="domcontentloaded")

    yield page


@pytest_asyncio.fixture(scope="function")
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for API testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def sample_issue_payload() -> dict:
    """Sample issue payload for webhook testing."""
    return {
        "action": "opened",
        "issue": {
            "id": 1,
            "number": 1,
            "title": "Test Issue",
            "body": "Test issue body",
            "state": "open",
            "labels": [],
            "assignee": None,
            "assignees": [],
            "milestone": None,
            "comments": 0,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "closed_at": None,
            "author": {
                "id": 1,
                "login": "testuser",
                "full_name": None,
                "email": None,
                "avatar_url": None,
                "html_url": "http://gitea/testuser",
                "type": "User",
                "site_admin": False,
            },
            "repository": {
                "id": 1,
                "name": "test-repo",
                "full_name": "testuser/test-repo",
                "description": None,
                "private": False,
                "html_url": "http://gitea/testuser/test-repo",
                "clone_url": "http://gitea/testuser/test-repo.git",
                "ssh_url": "git@gitea:testuser/test-repo.git",
                "default_branch": "main",
                "owner": {
                    "id": 1,
                    "login": "testuser",
                    "full_name": None,
                    "email": None,
                    "avatar_url": None,
                    "html_url": "http://gitea/testuser",
                    "type": "User",
                    "site_admin": False,
                },
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
                "language": "Python",
            },
            "html_url": "http://gitea/testuser/test-repo/issues/1",
        },
        "repository": {
            "id": 1,
            "name": "test-repo",
            "full_name": "testuser/test-repo",
            "description": None,
            "private": False,
            "html_url": "http://gitea/testuser/test-repo",
            "clone_url": "http://gitea/testuser/test-repo.git",
            "ssh_url": "git@gitea:testuser/test-repo.git",
            "default_branch": "main",
            "owner": {
                "id": 1,
                "login": "testuser",
                "full_name": None,
                "email": None,
                "avatar_url": None,
                "html_url": "http://gitea/testuser",
                "type": "User",
                "site_admin": False,
            },
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "language": "Python",
        },
        "sender": {
            "id": 1,
            "login": "testuser",
            "full_name": None,
            "email": None,
            "avatar_url": None,
            "html_url": "http://gitea/testuser",
            "type": "User",
            "site_admin": False,
        },
    }


@pytest.fixture
def webhook_headers() -> callable:
    """Generate webhook headers with valid HMAC signature for a given payload."""
    from src.config import settings as app_settings

    def _headers(payload: dict) -> dict[str, str]:
        # Use the secret from app settings (src.config which the app uses)
        secret = app_settings.GITEA_WEBHOOK_SECRET
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

        return {
            "X-Gitea-Signature": f"sha256={signature}",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _headers


@pytest.fixture
def webhook_headers_raw() -> callable:
    """Generate webhook headers with raw hex HMAC signature (no sha256= prefix)."""
    from src.config import settings as app_settings

    def _headers(payload: dict) -> dict[str, str]:
        secret = app_settings.GITEA_WEBHOOK_SECRET
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

        return {
            "X-Gitea-Signature": signature,  # raw hex, no prefix
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _headers


@pytest.fixture
def gitea_base_url() -> str:
    """Gitea base URL for API calls."""
    return settings.gitea_host


@pytest.fixture
def test_repo_name() -> str:
    """Test repository name."""
    return "ai-orchestra-demo"


@pytest.fixture
def test_owner() -> str:
    """Test repository owner."""
    return "gitea_admin"
