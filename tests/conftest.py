"""Pytest configuration and fixtures for AI Orchestra Runner tests."""

import hashlib
import hmac
import json
import os
import sys
from collections.abc import AsyncGenerator, Callable, Generator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

# Add project root to path so we can import src as a package
sys.path.insert(0, str(Path(__file__).parent.parent))

# Set test environment variables BEFORE importing any src modules
# (use direct assignment to override .env)
os.environ["GITEA_URL"] = "http://localhost:3000"
os.environ["GITEA_TOKEN"] = "test-token"
os.environ["GITEA_WEBHOOK_SECRET"] = "test-webhook-secret-32-chars-long"
os.environ["GITEA_RUNNER_TOKEN"] = "test-runner-token-16-chars"
os.environ["OPENAI_WEBHOOK_SECRET"] = "test-openai-webhook-secret-32-chars-long"
os.environ["LOG_LEVEL"] = "DEBUG"
os.environ["SANDBOX_RUNTIME"] = "runsc"
os.environ["SANDBOX_WORKSPACE"] = "/tmp/workspace"
os.environ["SANDBOX_TIMEOUT"] = "300"
os.environ["SANDBOX_MEMORY"] = "512M"
os.environ["SANDBOX_CPUS"] = "1.0"
os.environ["SANDBOX_KEEP_ON_FAILURE"] = "false"
os.environ["LOG_FORMAT"] = "json"
os.environ["OTEL_ENABLED"] = "false"
os.environ["OTEL_CONSOLE_EXPORT"] = "false"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["RUNNER_HOST"] = "0.0.0.0"
os.environ["RUNNER_PORT"] = "8080"
os.environ["WORKSPACE_ROOT"] = "/workspace"
os.environ["SKILLS_DIR"] = "/app/skills"

# Clear the settings cache so the new env vars are picked up
from src.config import get_settings

get_settings.cache_clear()

from src.main import app as fastapi_app


@pytest.fixture
def app() -> FastAPI:
    """Create FastAPI app for testing."""
    return fastapi_app


@pytest_asyncio.fixture
async def async_client(app: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    """Create async HTTP client for testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=True
    ) as client:
        yield client


@pytest.fixture
def sample_issue_payload() -> dict[str, Any]:
    """Sample issue webhook payload."""
    return {
        "action": "opened",
        "issue": {
            "id": 1,
            "number": 1,
            "title": "Test Issue",
            "body": "/orchestra architect design a login system",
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
def sample_pr_payload() -> dict[str, Any]:
    """Sample pull request webhook payload."""
    return {
        "action": "opened",
        "number": 5,
        "pull_request": {
            "id": 5,
            "number": 5,
            "title": "Add login feature",
            "body": "/orchestra coder implement login API",
            "state": "open",
            "draft": False,
            "head": {
                "ref": "feature/login",
                "sha": "abc123",
                "repo": {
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
            },
            "base": {
                "ref": "main",
                "sha": "def456",
                "repo": {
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
            },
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
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-01T00:00:00Z",
            "merged_at": None,
            "closed_at": None,
            "html_url": "http://gitea/testuser/test-repo/pulls/5",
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


_TEST_SECRET = "test-webhook-secret-32-chars-long"


@pytest.fixture
def webhook_headers() -> Callable[[dict[str, Any], str], dict[str, str]]:
    """Generate valid webhook headers with HMAC signature (sha256= prefix)."""

    def _make_headers(payload: dict[str, Any], secret: str = _TEST_SECRET) -> dict[str, str]:
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return {
            "X-Gitea-Signature": f"sha256={signature}",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _make_headers


@pytest.fixture
def webhook_headers_raw() -> Callable[[dict[str, Any], str], dict[str, str]]:
    """Generate valid webhook headers with raw HMAC signature (no prefix)."""

    def _make_headers(payload: dict[str, Any], secret: str = _TEST_SECRET) -> dict[str, str]:
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return {
            "X-Gitea-Signature": signature,
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _make_headers


@pytest.fixture
def mock_gitea_client() -> Generator[AsyncMock, None, None]:
    """Mock Gitea client for testing."""
    with patch("src.gitea_client.GiteaClient") as mock:
        mock_instance = AsyncMock()
        mock_instance.post_comment = AsyncMock(return_value={"id": 1})
        mock_instance.get_repository = AsyncMock(return_value={"id": 1, "name": "test-repo"})
        mock.return_value = mock_instance
        yield mock_instance
