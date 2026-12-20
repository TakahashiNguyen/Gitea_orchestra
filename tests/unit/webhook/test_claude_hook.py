"""Tests for the Claude hook server (src/webhook/claude_hook.py)."""

import json
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from src.orchestra.models.claude_code import ClaudeSDKError

HTTP_OK = 200
HTTP_BAD_GATEWAY = 502
HTTP_UNAUTHORIZED = 401


class TestClaudeHook:
    """Gitea -> Claude CLI round-trip tests for the hook server."""

    @pytest.mark.asyncio
    async def test_simulate_round_trip(
        self,
        async_client: AsyncClient,
        sample_issue_payload: dict[str, Any],
        webhook_headers: Any,
    ) -> None:
        """A signed Gitea event is forwarded to the CLI and its reply is returned."""
        headers = webhook_headers(sample_issue_payload)
        headers["X-Gitea-Event"] = "issues"
        body = json.dumps(sample_issue_payload).encode()

        with patch(
            "src.webhook.claude_hook.run_claude_cli",
            new_callable=AsyncMock,
            return_value="proposal A",
        ) as mock_cli:
            response = await async_client.post(
                "/claude-webhook/simulate", content=body, headers=headers
            )

        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ok"
        assert data["event_type"] == "issues"
        assert data["ai_response"] == "proposal A"
        mock_cli.assert_awaited_once()
        # Check that the issue title and body reached the CLI
        call = mock_cli.await_args
        assert call is not None
        called_with = call.args[0]
        assert "Test Issue" in called_with
        assert "Test issue body" in called_with

    @pytest.mark.asyncio
    async def test_simulate_issue_comment(
        self, async_client: AsyncClient, webhook_headers: Any
    ) -> None:
        """Comment payloads are reduced to the comment body for the CLI."""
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
                "body": "Explain this bug",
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

        with patch(
            "src.webhook.claude_hook.run_claude_cli",
            new_callable=AsyncMock,
            return_value="fix: the off-by-one",
        ) as mock_cli:
            response = await async_client.post(
                "/claude-webhook/simulate", content=body, headers=headers
            )

        assert response.status_code == HTTP_OK
        assert response.json()["ai_response"] == "fix: the off-by-one"
        call = mock_cli.await_args
        assert call is not None
        assert "Explain this bug" in call.args[0]

    @pytest.mark.asyncio
    async def test_simulate_cli_failure(
        self,
        async_client: AsyncClient,
        sample_issue_payload: dict[str, Any],
        webhook_headers: Any,
    ) -> None:
        """CLI failures surface as 502, not 500."""
        headers = webhook_headers(sample_issue_payload)
        headers["X-Gitea-Event"] = "issues"
        body = json.dumps(sample_issue_payload).encode()

        with patch(
            "src.webhook.claude_hook.run_claude_cli",
            new_callable=AsyncMock,
            side_effect=ClaudeSDKError("Claude Code CLI not found on PATH"),
        ):
            response = await async_client.post(
                "/claude-webhook/simulate", content=body, headers=headers
            )

        assert response.status_code == HTTP_BAD_GATEWAY
        assert "Claude CLI failed" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_simulate_invalid_signature(
        self,
        async_client: AsyncClient,
        sample_issue_payload: dict[str, Any],
    ) -> None:
        """Unsigned or badly authenticated events are rejected before reaching the CLI."""
        headers = {
            "X-Gitea-Event": "issues",
            "Authorization": "Bearer invalid",
            "Content-Type": "application/json",
        }
        body = json.dumps(sample_issue_payload).encode()

        with patch(
            "src.webhook.claude_hook.run_claude_cli", new_callable=AsyncMock
        ) as mock_cli:
            response = await async_client.post(
                "/claude-webhook/simulate", content=body, headers=headers
            )

        assert response.status_code == HTTP_UNAUTHORIZED
        mock_cli.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_reachability_endpoint(self, async_client: AsyncClient) -> None:
        """GET /test reports reachability and CLI presence without calling it."""
        response = await async_client.get("/claude-webhook/test")
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ok"
        assert "claude_cli_available" in data
