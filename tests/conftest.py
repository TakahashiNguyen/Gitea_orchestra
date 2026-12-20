"""Playwright async fixtures for E2E testing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

import docker
import pytest
import pytest_asyncio
from docker.errors import DockerException
from httpx import ASGITransport, AsyncClient

# Set test environment variables BEFORE importing src.config (its module-level
# settings singleton validates required env vars at import time).
os.environ.setdefault("GITEA_WEBHOOK_SECRET", "test-webhook-secret-32-chars-long")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-anthropic-key-32-chars-long")
os.environ.setdefault("GITEA_RUNNER_TOKEN", "runner-token-16-chars")
os.environ.setdefault("GITEA_ROOT_URL", "http://localhost:3000/")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")
os.environ.setdefault("LOG_LEVEL", "DEBUG")
os.environ.setdefault("SANDBOX_RUNTIME", "runsc")
# GITEA_TOKEN is an alias for GITEA_RUNNER_TOKEN; ensure it's not set to avoid
# "extra_forbidden" validation error with extra="forbid"
os.environ.pop("GITEA_TOKEN", None)

_PROJECT_ROOT = Path(__file__).parent.parent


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


def _resolve_gitea_host() -> str:
    """Resolve the actual Gitea host URL, handling dynamic ports from docker compose."""
    port = _get_compose_port("gitea", 3000)
    if port:
        return f"http://localhost:{port}"
    return "http://localhost:3000"


# GITEA_HOST must be resolved BEFORE importing src.config: its module-level
# settings singleton reads the env at import time and freezes the value.
os.environ.setdefault("GITEA_HOST", _resolve_gitea_host())

import src.config as config_module  # noqa: E402  # must come after env setup

# These imports MUST come after GITEA_HOST is set (E402 disabled intentionally)
from src.config import settings  # noqa: E402
from src.main import app  # noqa: E402
from src.orchestra.locks import lock_registry  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from playwright.async_api import Browser, BrowserContext, Page

try:
    from playwright.async_api import Browser, BrowserContext, Page, async_playwright
except ImportError:  # pragma: no cover - playwright missing (CI unit tests)

    class _NoPlaywright:
        """Placeholder when playwright is not installed (CI unit-test job)."""

    async_playwright = None  # type: ignore[assignment]
    Browser = _NoPlaywright  # type: ignore[assignment]
    BrowserContext = _NoPlaywright  # type: ignore[assignment]
    Page = _NoPlaywright  # type: ignore[assignment]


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
        headless=settings.PLAYWRIGHT_HEADLESS,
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
    page.set_default_timeout(settings.PLAYWRIGHT_TIMEOUT)
    yield page
    await page.close()


@pytest_asyncio.fixture(scope="function")
async def gitea_page(page: Page) -> AsyncGenerator[Page, None]:
    """Page logged into Gitea."""
    # Navigate to Gitea
    await page.goto(f"{settings.GITEA_HOST}/user/login")

    # Wait for login form
    await page.wait_for_selector("#user_name", state="visible")

    # Fill login form (password field has id="password")
    await page.fill("#user_name", settings.GITEA_ADMIN_USER)
    await page.fill("#password", settings.GITEA_ADMIN_PASSWORD)

    # Submit - use text selector
    await page.click('button:has-text("Sign In")')

    # Wait for redirect - handle forced password change on first login
    await page.wait_for_url(f"{settings.GITEA_HOST}/**", wait_until="domcontentloaded")

    # If forced to change password, fill the form and submit
    if "/user/settings/change_password" in page.url:
        await page.fill('input[name="password"]', settings.GITEA_ADMIN_PASSWORD)
        await page.fill('input[name="retype"]', settings.GITEA_ADMIN_PASSWORD)
        await page.click('button:has-text("Update Password")')
        await page.wait_for_url(f"{settings.GITEA_HOST}/**", wait_until="domcontentloaded")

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
            "user": {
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

    def _headers(payload: dict) -> dict[str, str]:
        # Gitea's X-Gitea-Signature is a bare lowercase hex digest (no "sha256=" prefix).
        # Use the same secret as in CI env (GITEA_WEBHOOK_SECRET)
        secret = "test-webhook-secret-32-chars-long"
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

        return {
            "X-Gitea-Signature": signature,
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _headers


@pytest.fixture
def webhook_headers_raw() -> callable:
    """Generate webhook headers with raw hex HMAC signature (no sha256= prefix)."""

    def _headers(payload: dict) -> dict[str, str]:
        secret = settings.GITEA_WEBHOOK_SECRET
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
    return settings.GITEA_HOST


@pytest.fixture
def test_repo_name() -> str:
    """Test repository name."""
    return "ai-orchestra-demo"


@pytest.fixture
def test_owner() -> str:
    """Test repository owner."""
    return "gitea_admin"


@pytest.fixture(autouse=True)
def _reset_locks() -> None:
    """Reset lock registry before each test to avoid event loop conflicts."""
    lock_registry.reset()


@pytest.fixture
def sandbox_workspace(tmp_path: Path) -> Path:
    """Create a temporary sandbox workspace for tests."""
    workspace = tmp_path / "sandbox"
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


@pytest.fixture(autouse=True)
def _override_sandbox_workspace(sandbox_workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Override sandbox workspace setting for all tests."""
    monkeypatch.setenv("SANDBOX_WORKSPACE", str(sandbox_workspace))

    config_module.settings.SANDBOX_WORKSPACE = str(sandbox_workspace)
