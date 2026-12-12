"""
Pytest configuration and fixtures for AI Orchestra Runner tests.
"""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# Add project root to path so we can import src as a package
sys.path.insert(0, str(Path(__file__).parent.parent))

# Set test environment variables before importing app
os.environ.setdefault("GITEA_URL", "http://localhost:3000")
os.environ.setdefault("GITEA_TOKEN", "test-token")
os.environ.setdefault("GITEA_WEBHOOK_SECRET", "test-webhook-secret-32-chars-long")
os.environ.setdefault("GITEA_RUNNER_TOKEN", "test-runner-token-16-chars")
os.environ.setdefault("OPENAI_API_KEY", "sk-test-key")
os.environ.setdefault("OPENAI_MODEL", "gpt-4o")
os.environ.setdefault("OPENAI_WEBHOOK_SECRET", "test-openai-webhook-secret-32-chars-long")
os.environ.setdefault("LOG_LEVEL", "DEBUG")
os.environ.setdefault("SANDBOX_RUNTIME", "runsc")
os.environ.setdefault("SANDBOX_WORKSPACE", "/tmp/workspace")
os.environ.setdefault("SANDBOX_TIMEOUT", "300")
os.environ.setdefault("SANDBOX_MEMORY", "512M")
os.environ.setdefault("SANDBOX_CPUS", "1.0")
os.environ.setdefault("SANDBOX_KEEP_ON_FAILURE", "false")
os.environ.setdefault("LOG_FORMAT", "json")
os.environ.setdefault("OTEL_ENABLED", "false")
os.environ.setdefault("OTEL_CONSOLE_EXPORT", "false")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("RUNNER_HOST", "0.0.0.0")
os.environ.setdefault("RUNNER_PORT", "8080")
os.environ.setdefault("WORKSPACE_ROOT", "/workspace")
os.environ.setdefault("SKILLS_DIR", "/app/skills")


@pytest.fixture
def mock_settings():
    """Mock settings for testing."""
    with patch("src.config.settings") as mock:
        mock.GITEA_WEBHOOK_SECRET = "test-webhook-secret-32-chars-long"
        mock.OPENAI_API_KEY = "sk-test-key"
        mock.OPENAI_MODEL = "gpt-4o"
        mock.LOG_LEVEL = "DEBUG"
        mock.SANDBOX_RUNTIME = "runsc"
        mock.SANDBOX_WORKSPACE = "/tmp/workspace"
        mock.SANDBOX_TIMEOUT = 300
        mock.SANDBOX_MEMORY = "512M"
        mock.SANDBOX_CPUS = 1.0
        mock.SANDBOX_KEEP_ON_FAILURE = False
        mock.LOG_FORMAT = "json"
        mock.OTEL_ENABLED = False
        mock.OTEL_CONSOLE_EXPORT = False
        mock.REDIS_URL = "redis://localhost:6379/0"
        mock.GITEA_URL = "http://localhost:3000"
        mock.GITEA_TOKEN = "test-token"
        mock.RUNNER_HOST = "0.0.0.0"
        mock.RUNNER_PORT = 8080
        mock.WORKSPACE_ROOT = "/workspace"
        yield mock


@pytest.fixture
def app(mock_settings):
    """Create FastAPI app for testing."""
    from src.main import app

    return app


@pytest_asyncio.fixture
async def async_client(app):
    """Create async HTTP client for testing."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=True
    ) as client:
        yield client

# REPLACED
# @pytest.fixture(scope="session")
# async def async_client(app):
#     """Create async HTTP client for testing."""
#     transport = ASGITransport(app=app)
#     async with AsyncClient(
#         transport=transport, base_url="http://test", follow_redirects=True
#     ) as client:
#         yield client


@pytest.fixture
def sample_issue_payload():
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
def sample_pr_payload():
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


@pytest.fixture
def webhook_headers():
    """Generate valid webhook headers with HMAC signature."""
    import hmac
    import hashlib
    import json

    def _make_headers(payload: dict, secret: str = "test-webhook-secret-32-chars-long") -> dict:
        body = json.dumps(payload).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return {
            "X-Gitea-Signature": f"sha256={signature}",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }

    return _make_headers


@pytest.fixture
def mock_llm():
    """Mock LLM for testing agents without API calls."""
    with patch("langchain_openai.ChatOpenAI") as mock:
        mock_instance = AsyncMock()
        mock_instance.ainvoke = AsyncMock(return_value=MagicMock(content="Test response"))
        mock.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_gitea_client():
    """Mock Gitea client for testing."""
    with patch("src.gitea_client.GiteaClient") as mock:
        mock_instance = AsyncMock()
        mock_instance.post_comment = AsyncMock(return_value={"id": 1})
        mock_instance.get_repository = AsyncMock(return_value={"id": 1, "name": "test-repo"})
        mock.return_value = mock_instance
        yield mock_instance
