"""Tests for webhook handler."""

import json
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

# HTTP Status Codes
HTTP_OK = 200
HTTP_UNAUTHORIZED = 401


class TestWebhookHandler:
    """Tests for webhook handler endpoints."""

    @pytest.mark.asyncio
    async def test_health_endpoint(self, async_client: AsyncClient) -> None:
        """Test health check endpoint."""
        response = await async_client.get("/healthz")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "ai-orchestra-runner"
        assert data["version"] == "1.0.0"

    @pytest.mark.asyncio
    async def test_ready_endpoint(self, async_client: AsyncClient) -> None:
        """Test readiness check endpoint."""
        response = await async_client.get("/readyz")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ready"
        assert data["service"] == "ai-orchestra-runner"

    @pytest.mark.asyncio
    async def test_metrics_endpoint(self, async_client: AsyncClient) -> None:
        """Test Prometheus metrics endpoint."""
        response = await async_client.get("/metrics")
        assert response.status_code == HTTP_OK
        assert "text/plain" in response.headers.get("content-type", "")

    @pytest.mark.asyncio
    async def test_webhook_test_endpoint(self, async_client: AsyncClient) -> None:
        """Test webhook test endpoint."""
        response = await async_client.get("/webhook/test")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ok"
        assert "Webhook endpoint is reachable" in data["message"]

    @pytest.mark.asyncio
    async def test_webhook_valid_hmac(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test webhook with a valid HMAC signature (sha256= prefix)."""
        payload = {
            "action": "created",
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"

        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["event_type"] == "issue_comment"
        assert data["trigger"] == "/orchestra coder implement feature"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_valid_raw_hex(
        self,
        async_client: AsyncClient,
        webhook_headers_raw: Callable[[dict[str, Any]], dict[str, str]],
    ) -> None:
        """Test webhook with a valid raw hex HMAC signature (no prefix)."""
        payload = {
            "action": "created",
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
        headers = webhook_headers_raw(payload)
        headers["X-Gitea-Event"] = "issue_comment"

        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post("/webhook", content=body, headers=headers)

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["event_type"] == "issue_comment"
        assert data["trigger"] == "/orchestra coder implement feature"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_invalid_signature(self, async_client: AsyncClient) -> None:
        """Test webhook with an invalid HMAC signature."""
        payload = {
            "action": "created",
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": "sha256=invalid",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }
        body = json.dumps(payload).encode()

        response = await async_client.post(
            "/webhook", content=body, headers=headers, follow_redirects=False
        )

        assert response.status_code == HTTP_UNAUTHORIZED
        assert "Invalid webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_missing_signature(self, async_client: AsyncClient) -> None:
        """Test webhook with a missing signature header."""
        payload = {
            "action": "created",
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }
        body = json.dumps(payload).encode()

        response = await async_client.post(
            "/webhook", content=body, headers=headers, follow_redirects=False
        )

        assert response.status_code == HTTP_UNAUTHORIZED
        assert "Missing webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_bot_user_filtered(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test that bot users are filtered out."""
        # Create an issue_comment payload with bot user
        bot_payload = {
            "action": "created",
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
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra architect analyze",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
                "user": {
                    "id": 1,
                    "login": "gitea-orchestra-bot",
                    "full_name": None,
                    "email": None,
                    "avatar_url": None,
                    "html_url": "http://gitea/gitea-orchestra-bot",
                    "type": "Bot",
                    "site_admin": False,
                },
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
                "login": "gitea-orchestra-bot",
                "full_name": None,
                "email": None,
                "avatar_url": None,
                "html_url": "http://gitea/gitea-orchestra-bot",
                "type": "Bot",
                "site_admin": False,
            },
        }

        headers = webhook_headers(bot_payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(bot_payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ignored"
        assert data["reason"] == "bot_user"
        mock_process.assert_not_called()

    @pytest.mark.asyncio
    async def test_webhook_invalid_json(self, async_client: AsyncClient) -> None:
        """Test webhook with invalid JSON."""
        headers = {
            "X-Gitea-Event": "issues",
            "X-Gitea-Signature": "sha256=invalid",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }
        body = b"not valid json"

        response = await async_client.post(
            "/webhook", content=body, headers=headers, follow_redirects=False
        )

        assert response.status_code == HTTP_UNAUTHORIZED  # Invalid signature is checked first
        assert "Invalid webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_comment_without_trigger(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test issue comment webhook without trigger command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "Just a regular comment",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
                "created_at": "2024-01-01T00:01:00Z",
                "updated_at": "2024-01-01T00:01:00Z",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ignored"
        assert data["reason"] == "no_valid_command"
        mock_process.assert_not_called()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_trigger(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test issue comment webhook with trigger command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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
                "created_at": "2024-01-01T00:01:00Z",
                "updated_at": "2024-01-01T00:01:00Z",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra coder implement feature"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_choose_command(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test issue comment webhook with /choose command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra architect propose",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra architect propose"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_execute_command(
        self,
        async_client: AsyncClient,
        webhook_headers: Callable[[dict[str, Any]], dict[str, str]],
    ) -> None:
        """Test issue comment webhook with /execute command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra coder implement"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_dry_run_command(
        self,
        async_client: AsyncClient,
        webhook_headers: Callable[[dict[str, Any]], dict[str, str]],
    ) -> None:
        """Test issue comment webhook with /dry-run command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder plan",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra coder plan"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_abort_command(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test issue comment webhook with /abort command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra architect cancel",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_approval_command", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra architect cancel"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_refine_command(
        self, async_client: AsyncClient, webhook_headers: Callable[[dict[str, Any]], dict[str, str]]
    ) -> None:
        """Test issue comment webhook with /refine command."""
        payload = {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Some issue",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 1,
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder fix Please use async/await pattern instead of threads",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
                "issue_url": "http://gitea/testuser/test-repo/issues/1",
                "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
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

        headers = webhook_headers(payload)
        headers["X-Gitea-Event"] = "issue_comment"
        body = json.dumps(payload).encode()

        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"].startswith("/orchestra coder fix")
        mock_process.assert_called_once()
