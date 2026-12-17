"""Tests for webhook handler."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestWebhookHandler:
    """Tests for webhook handler endpoints."""

    @pytest.mark.asyncio
    async def test_health_endpoint(self, async_client):
        """Test health check endpoint."""
        response = await async_client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "ai-orchestra-runner"
        assert data["version"] == "1.0.0"

    @pytest.mark.asyncio
    async def test_ready_endpoint(self, async_client):
        """Test readiness check endpoint."""
        response = await async_client.get("/readyz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert data["service"] == "ai-orchestra-runner"

    @pytest.mark.asyncio
    async def test_metrics_endpoint(self, async_client):
        """Test Prometheus metrics endpoint."""
        response = await async_client.get("/metrics")
        assert response.status_code == 200
        assert "text/plain" in response.headers.get("content-type", "")

    @pytest.mark.asyncio
    async def test_webhook_test_endpoint(self, async_client):
        """Test webhook test endpoint."""
        response = await async_client.get("/webhook/test")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "Webhook endpoint is reachable" in data["message"]

    @pytest.mark.asyncio
    async def test_webhook_valid_hmac(self, async_client, sample_issue_payload, webhook_headers):
        """Test webhook with a valid HMAC signature (sha256= prefix)."""
        headers = webhook_headers(sample_issue_payload)
        headers["X-Gitea-Event"] = "issues"

        body = json.dumps(sample_issue_payload).encode()

        with patch(
            "src.webhook.handler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["event_type"] == "issues"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_valid_raw_hex(
        self, async_client, sample_issue_payload, webhook_headers_raw
    ):
        """Test webhook with a valid raw hex HMAC signature (no prefix)."""
        headers = webhook_headers_raw(sample_issue_payload)
        headers["X-Gitea-Event"] = "issues"

        body = json.dumps(sample_issue_payload).encode()

        with patch(
            "src.webhook.handler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post("/webhook", content=body, headers=headers)

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["event_type"] == "issues"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_invalid_signature(self, async_client, sample_issue_payload):
        """Test webhook with an invalid HMAC signature."""
        headers = {
            "X-Gitea-Event": "issues",
            "X-Gitea-Signature": "sha256=invalid",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }
        body = json.dumps(sample_issue_payload).encode()

        response = await async_client.post(
            "/webhook", content=body, headers=headers, follow_redirects=False
        )

        assert response.status_code == 401
        assert "Invalid webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_missing_signature(self, async_client, sample_issue_payload):
        """Test webhook with a missing signature header."""
        headers = {
            "X-Gitea-Event": "issues",
            "X-Gitea-Delivery": "test-delivery-123",
            "Content-Type": "application/json",
        }
        body = json.dumps(sample_issue_payload).encode()

        response = await async_client.post(
            "/webhook", content=body, headers=headers, follow_redirects=False
        )

        assert response.status_code == 401
        assert "Missing webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_bot_user_filtered(
        self, async_client, sample_issue_payload, webhook_headers
    ):
        """Test that bot users are filtered out."""
        # Modify payload to have bot user
        bot_payload = sample_issue_payload.copy()
        bot_payload["sender"]["login"] = "github-actions[bot]"

        headers = webhook_headers(bot_payload)
        headers["X-Gitea-Event"] = "issues"
        body = json.dumps(bot_payload).encode()

        with patch(
            "src.webhook.handler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "ignored"
        assert data["reason"] == "bot_user"
        mock_process.assert_not_called()

    @pytest.mark.asyncio
    async def test_webhook_invalid_json(self, async_client):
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

        assert response.status_code == 401  # Invalid signature is checked first
        assert "Invalid webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_webhook_comment_without_trigger(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "Just a regular comment",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
            "src.webhook.handler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "ignored"
        assert data["reason"] == "no_trigger"
        mock_process.assert_not_called()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_trigger(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/orchestra coder implement feature",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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
            "src.webhook.handler._process_webhook_background", new_callable=AsyncMock
        ) as mock_process:
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "/orchestra coder implement feature"
        mock_process.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_choose_command(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/choose 2",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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

        # Mock the supervisor and graph
        mock_graph = AsyncMock()
        mock_supervisor = MagicMock()
        mock_supervisor._graph = mock_graph
        mock_graph.ainvoke.return_value = {"status": "resumed"}

        # Mock _find_state_from_comments to return a valid state
        from src.orchestra.state.serialization import MinimalOrchestraState

        mock_state = MinimalOrchestraState(
            delivery_id="testuser/test-repo/issue/1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[
                {"index": 0, "title": "T0", "description": "D0"},
                {"index": 1, "title": "T1", "description": "D1"},
                {"index": 2, "title": "T2", "description": "D2"},
            ],
        )

        with (
            patch("src.orchestra.webhook_processor.get_supervisor", return_value=mock_supervisor),
            patch(
                "src.orchestra.webhook_processor._find_state_from_comments", return_value=mock_state
            ),
        ):
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "choose"  # action name, not full command
        mock_graph.ainvoke.assert_called_once()

    @pytest.mark.asyncio
    async def test_webhook_comment_with_execute_command(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/execute 1",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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

        # Mock the supervisor and graph
        mock_graph = AsyncMock()
        mock_supervisor = MagicMock()
        mock_supervisor._graph = mock_graph
        mock_graph.ainvoke.return_value = {"status": "resumed"}

        from src.orchestra.state.serialization import MinimalOrchestraState

        mock_state = MinimalOrchestraState(
            delivery_id="testuser/test-repo/issue/1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[
                {"index": 0, "title": "T0", "description": "D0"},
                {"index": 1, "title": "T1", "description": "D1"},
                {"index": 2, "title": "T2", "description": "D2"},
            ],
        )

        with (
            patch("src.webhook.handler._process_webhook_background", new_callable=AsyncMock),
            patch(
                "src.orchestra.router.endpoints._get_state_for_status",
                return_value=mock_state.to_orchestra_state(),
            ),
            patch("src.orchestra.router.endpoints._update_state_comment", new_callable=AsyncMock),
        ):
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "execute"  # action name

    @pytest.mark.asyncio
    async def test_webhook_comment_with_dry_run_command(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/dry-run 1",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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

        # Mock the supervisor and graph
        mock_graph = AsyncMock()
        mock_supervisor = MagicMock()
        mock_supervisor._graph = mock_graph
        mock_graph.ainvoke.return_value = {"status": "resumed"}

        from src.orchestra.state.serialization import MinimalOrchestraState

        mock_state = MinimalOrchestraState(
            delivery_id="testuser/test-repo/issue/1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[
                {"index": 0, "title": "T0", "description": "D0"},
                {"index": 1, "title": "T1", "description": "D1"},
                {"index": 2, "title": "T2", "description": "D2"},
            ],
        )

        with (
            patch("src.webhook.handler._process_webhook_background", new_callable=AsyncMock),
            patch(
                "src.orchestra.router.endpoints._get_state_for_status",
                return_value=mock_state.to_orchestra_state(),
            ),
            patch("src.orchestra.router.endpoints._update_state_comment", new_callable=AsyncMock),
        ):
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "dry-run"  # action name

    @pytest.mark.asyncio
    async def test_webhook_comment_with_abort_command(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/abort",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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

        # Mock the supervisor and graph
        mock_graph = AsyncMock()
        mock_supervisor = MagicMock()
        mock_supervisor._graph = mock_graph
        mock_graph.ainvoke.return_value = {"status": "resumed"}

        from src.orchestra.state.serialization import MinimalOrchestraState

        mock_state = MinimalOrchestraState(
            delivery_id="testuser/test-repo/issue/1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[
                {"index": 0, "title": "T0", "description": "D0"},
                {"index": 1, "title": "T1", "description": "D1"},
                {"index": 2, "title": "T2", "description": "D2"},
            ],
        )

        with (
            patch("src.webhook.handler._process_webhook_background", new_callable=AsyncMock),
            patch(
                "src.orchestra.router.endpoints._get_state_for_status",
                return_value=mock_state.to_orchestra_state(),
            ),
            patch("src.orchestra.router.endpoints._update_state_comment", new_callable=AsyncMock),
        ):
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "abort"  # action name

    @pytest.mark.asyncio
    async def test_webhook_comment_with_refine_command(self, async_client, webhook_headers):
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
            "comment": {
                "id": 1,
                "body": "/refine Please use async/await pattern instead of threads",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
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

        from src.orchestra.state.serialization import MinimalOrchestraState

        mock_state = MinimalOrchestraState(
            delivery_id="testuser/test-repo/issue/1",
            event_type="issue_comment",
            trigger_command="/propose",
            status="proposing",
            proposals=[
                {"index": 0, "title": "T0", "description": "D0"},
                {"index": 1, "title": "T1", "description": "D1"},
                {"index": 2, "title": "T2", "description": "D2"},
            ],
        )

        with (
            patch("src.webhook.handler._process_webhook_background", new_callable=AsyncMock),
            patch(
                "src.orchestra.router.endpoints._get_state_for_status",
                return_value=mock_state.to_orchestra_state(),
            ),
            patch("src.orchestra.router.endpoints._update_state_comment", new_callable=AsyncMock),
        ):
            response = await async_client.post(
                "/webhook", content=body, headers=headers, follow_redirects=False
            )

        assert response.status_code == 202
        data = response.json()
        assert data["status"] == "accepted"
        assert data["trigger"] == "refine"  # action name
