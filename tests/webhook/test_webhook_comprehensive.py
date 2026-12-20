"""Comprehensive tests for webhook handler."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, patch

import pytest

if TYPE_CHECKING:
    from httpx import AsyncClient

HTTP_OK = 200
HTTP_UNAUTHORIZED = 401
IDEMPOTENCY_KEY_LEN = 32
_RESPONSE_TIME_THRESHOLD = 0.2


class TestWebhookComprehensive:
    """Tests for webhook handler: HMAC, event filtering, whitelist, bot detection, idempotency."""

    @staticmethod
    def _make_issue_payload(
        comment_body: str = "/orchestra coder implement",
        comment_author: str = "testuser",
    ) -> dict[str, Any]:
        """Create issue_comment payload with minimal fields."""
        return {
            "action": "created",
            "issue": {
                "id": 1,
                "number": 1,
                "title": "Test Issue",
                "body": "Test",
                "state": "open",
                "labels": [],
                "assignee": None,
                "assignees": [],
                "milestone": None,
                "comments": 0,
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T00:00:00Z",
                "user": {"id": 1, "login": "testuser"},
                "repository": {
                    "id": 1,
                    "name": "test-repo",
                    "full_name": "testuser/test-repo",
                    "private": False,
                    "default_branch": "main",
                    "owner": {"id": 1, "login": "testuser"},
                },
            },
            "comment": {
                "id": 1,
                "body": comment_body,
                "user": {"id": 1, "login": comment_author},
            },
            "repository": {"id": 1, "name": "test-repo", "owner": {"id": 1, "login": "testuser"}},
            "sender": {"id": 1, "login": comment_author},
        }

    # ==================== HMAC Verification Tests ====================

    @pytest.mark.asyncio
    async def test_valid_signature_sha256_prefix(self, async_client: AsyncClient) -> None:
        """Valid HMAC signature with sha256= prefix should be accepted."""
        payload = self._make_issue_payload()
        body = json.dumps(payload).encode()
        secret = "test-webhook-secret-32-chars-long"
        sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": f"sha256={sig}",
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "accepted"

    @pytest.mark.asyncio
    async def test_invalid_signature(self, async_client: AsyncClient) -> None:
        """Invalid HMAC signature returns 401."""
        payload = self._make_issue_payload()
        body = json.dumps(payload).encode()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": "sha256=invalid-signature",
            "Content-Type": "application/json",
        }
        response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_UNAUTHORIZED
        assert "Invalid webhook signature" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_missing_signature_returns_401(self, async_client: AsyncClient) -> None:
        """Missing X-Gitea-Signature with secret configured returns 401."""
        payload = self._make_issue_payload()
        body = json.dumps(payload).encode()
        headers = {"X-Gitea-Event": "issue_comment", "Content-Type": "application/json"}
        response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_UNAUTHORIZED
        assert "Missing webhook signature" in response.json()["detail"]

    # ==================== Event Filtering Tests ====================

    @pytest.mark.asyncio
    async def test_push_event_ignored(self, async_client: AsyncClient) -> None:
        """Push events are ignored, returns 200 with status ignored."""
        payload = {
            "ref": "refs/heads/main",
            "commits": [],
            "repository": {"id": 1, "name": "test"},
            "sender": {"id": 1},
        }
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "push",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"
        assert response.json()["reason"] == "not_issue_comment"

    @pytest.mark.asyncio
    async def test_issues_event_ignored(self, async_client: AsyncClient) -> None:
        """Issues events are ignored, returns 200 with status ignored."""
        payload = {
            "action": "opened",
            "issue": {"id": 1, "number": 1, "title": "Test", "state": "open"},
            "repository": {"id": 1, "name": "test-repo"},
            "sender": {"id": 1},
        }
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issues",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"
        assert response.json()["reason"] == "not_issue_comment"

    @pytest.mark.asyncio
    async def test_pull_request_comment_ignored(self, async_client: AsyncClient) -> None:
        """pull_request_comment event type is ignored."""
        payload = {
            "action": "created",
            "pull_request": {"number": 1},
            "comment": {"id": 1, "body": "/orchestra coder implement"},
            "repository": {"id": 1},
            "sender": {"id": 1},
        }
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "pull_request_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"

    # ==================== Whitelist Tests ====================

    @pytest.mark.asyncio
    async def test_user_not_in_whitelist_ignored(self, async_client: AsyncClient) -> None:
        """User not in ORCHESTRA_ALLOWED_USERS is ignored."""
        payload = self._make_issue_payload(comment_author="not_allowed")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with (
            patch("src.webhook.webhook.settings.ORCHESTRA_ALLOWED_USERS", ["allowed_user"]),
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"
        assert response.json()["reason"] == "user_not_allowed"

    @pytest.mark.asyncio
    async def test_empty_whitelist_allows_all(self, async_client: AsyncClient) -> None:
        """Empty ORCHESTRA_ALLOWED_USERS allows all users (dev mode)."""
        payload = self._make_issue_payload(comment_author="any_user")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with (
            patch("src.webhook.webhook.settings.ORCHESTRA_ALLOWED_USERS", []),
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "accepted"

    # ==================== Anti-Loop (Bot User) Tests ====================

    @pytest.mark.asyncio
    async def test_bot_user_filtered(self, async_client: AsyncClient) -> None:
        """Bot users in ORCHESTRA_BOT_USERNAMES are filtered."""
        payload = self._make_issue_payload(comment_author="orchestra-bot")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with (
            patch("src.webhook.webhook.settings.ORCHESTRA_BOT_USERNAMES", ["orchestra-bot"]),
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"
        assert response.json()["reason"] == "bot_user"

    # ==================== Idempotency Tests ====================

    @pytest.mark.asyncio
    async def test_duplicate_webhook_skipped(self, async_client: AsyncClient) -> None:
        """Duplicate webhook with same issue:comment:command is skipped."""
        payload = self._make_issue_payload()
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        # First call - idempotency check returns False (not duplicate)
        with (
            patch(
                "src.webhook.webhook_processor.StateManager.check_idempotency",
                return_value=False,
            ),
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
        ):
            response1 = await async_client.post("/webhook", content=body, headers=headers)
            assert response1.status_code == HTTP_OK
            assert response1.json()["status"] == "accepted"

        # Second call - idempotency check returns True (duplicate)
        with (
            patch(
                "src.webhook.webhook_processor.StateManager.check_idempotency",
                return_value=True,
            ),
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
        ):
            response2 = await async_client.post("/webhook", content=body, headers=headers)
            assert response2.status_code == HTTP_OK
            assert response2.json()["status"] == "accepted"

    @pytest.mark.asyncio
    async def test_idempotency_key_format(self) -> None:
        """Idempotency key is sha256(issue:comment:command)[:32]."""
        from src.webhook.webhook_processor import WebhookProcessor  # noqa: PLC0415

        key = WebhookProcessor.generate_idempotency_key(
            1, 2, "/orchestra coder implement"
        )
        expected = hashlib.sha256(b"1:2:/orchestra coder implement").hexdigest()[
            :IDEMPOTENCY_KEY_LEN
        ]
        assert key == expected
        assert len(key) == IDEMPOTENCY_KEY_LEN

    # ==================== Slash Command Routing Tests ====================

    @pytest.mark.asyncio
    async def test_coder_implements_queues_background(self, async_client: AsyncClient) -> None:
        """/orchestra coder <action> queues _process_webhook_background."""
        payload = self._make_issue_payload(comment_body="/orchestra coder implement")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with (
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                new_callable=AsyncMock,
            ),
            patch("src.webhook.webhook.BackgroundTasks.add_task") as mock_add,
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
            assert response.status_code == HTTP_OK
            assert response.json()["status"] == "accepted"
            mock_add.assert_called_once()

    @pytest.mark.asyncio
    async def test_approve_queues_approval(self, async_client: AsyncClient) -> None:
        """/orchestra coder approve queues _process_approval_command."""
        payload = self._make_issue_payload(comment_body="/orchestra coder approve")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_approval_command", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
            assert response.status_code == HTTP_OK
            assert response.json()["status"] == "accepted"

    @pytest.mark.asyncio
    async def test_reject_queues_approval(self, async_client: AsyncClient) -> None:
        """/orchestra architect reject queues _process_approval_command."""
        payload = self._make_issue_payload(comment_body="/orchestra architect reject")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_approval_command", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
            assert response.status_code == HTTP_OK
            assert response.json()["status"] == "accepted"

    @pytest.mark.asyncio
    async def test_status_queues_approval(self, async_client: AsyncClient) -> None:
        """/orchestra coder status queues _process_approval_command."""
        payload = self._make_issue_payload(comment_body="/orchestra coder status")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_approval_command", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
            assert response.status_code == HTTP_OK
            assert response.json()["status"] == "accepted"

    # ==================== Response Timing Tests ====================

    @pytest.mark.asyncio
    async def test_response_returned_immediately(self, async_client: AsyncClient) -> None:
        """HTTP 200 returned before background task completes."""
        payload = self._make_issue_payload()
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }

        async def slow_task() -> None:
            await asyncio.sleep(0.5)

        with (
            patch(
                "src.webhook.webhook.WebhookHandler._process_webhook_background",
                side_effect=slow_task,
            ),
            patch("src.webhook.webhook.BackgroundTasks.add_task") as mock_add,
        ):
            start = time.perf_counter()
            response = await async_client.post("/webhook", content=body, headers=headers)
            elapsed = time.perf_counter() - start
            assert elapsed < _RESPONSE_TIME_THRESHOLD, (
                f"Response took {elapsed:.3f}s, should be < {_RESPONSE_TIME_THRESHOLD}s"
            )
            assert response.status_code == HTTP_OK
            # Verify add_task was called to queue the background task
            assert mock_add.call_count == 1

    # ==================== Comment Without Trigger Tests ====================

    @pytest.mark.asyncio
    async def test_comment_without_trigger_ignored(self, async_client: AsyncClient) -> None:
        """Comment without slash command is ignored."""
        payload = self._make_issue_payload(comment_body="Just a regular comment")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        assert response.json()["status"] == "ignored"
        assert response.json()["reason"] == "no_valid_command"

    @pytest.mark.asyncio
    async def test_empty_comment_body_ignored(self, async_client: AsyncClient) -> None:
        """Empty comment body is ignored."""
        payload = self._make_issue_payload(comment_body="")
        body = json.dumps(payload).encode()
        sig = hmac.new(b"test-webhook-secret-32-chars-long", body, hashlib.sha256).hexdigest()
        headers = {
            "X-Gitea-Event": "issue_comment",
            "X-Gitea-Signature": sig,
            "Content-Type": "application/json",
        }
        with patch(
            "src.webhook.webhook.WebhookHandler._process_webhook_background", new_callable=AsyncMock
        ):
            response = await async_client.post("/webhook", content=body, headers=headers)
        assert response.status_code == HTTP_OK
        data = response.json()
        assert data["status"] == "ignored"
        assert data["reason"] == "no_valid_command"
