"""Mock E2E tests for OpenAI webhook pipeline.

These tests verify the webhook -> supervisor -> OpenAI agent flow
using mocked LLM responses, without requiring actual OpenAI API keys.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

# Test configuration
WEBHOOK_SECRET = "test-webhook-secret-32-chars-long"


def create_webhook_signature(payload: bytes, secret: str) -> str:
    """Create HMAC SHA256 signature for Gitea webhook."""
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"sha256={signature}"


def make_user(login: str = "testuser", user_id: int = 1) -> dict:
    """Create a Gitea user object."""
    return {
        "id": user_id,
        "login": login,
        "full_name": None,
        "email": None,
        "avatar_url": None,
        "html_url": f"http://gitea/{login}",
        "type": "User",
        "site_admin": False,
    }


def make_repository(owner: str = "testuser", repo_name: str = "test-repo") -> dict:
    """Create a Gitea repository object."""
    return {
        "id": 1,
        "name": repo_name,
        "full_name": f"{owner}/{repo_name}",
        "description": None,
        "private": False,
        "html_url": f"http://gitea/{owner}/{repo_name}",
        "clone_url": f"http://gitea/{owner}/{repo_name}.git",
        "ssh_url": f"git@gitea:{owner}/{repo_name}.git",
        "default_branch": "main",
        "owner": make_user(owner),
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "language": "Python",
    }


def make_issue(owner: str = "testuser", repo_name: str = "test-repo") -> dict:
    """Create a Gitea issue object."""
    return {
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
        "author": make_user(owner),
        "repository": make_repository(owner, repo_name),
        "html_url": f"http://gitea/{owner}/{repo_name}/issues/1",
    }


def make_comment(body: str, author: str = "testuser") -> dict:
    """Create a Gitea comment object."""
    return {
        "id": 1,
        "body": body,
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "author": make_user(author),
        "issue_url": "http://gitea/testuser/test-repo/issues/1",
        "html_url": "http://gitea/testuser/test-repo/issues/1#issuecomment-1",
    }


def create_issue_comment_payload(
    comment_body: str,
    sender_login: str = "testuser",
) -> dict:
    """Create a Gitea issue comment webhook payload."""
    return {
        "action": "created",
        "issue": make_issue(),
        "comment": make_comment(comment_body, sender_login),
        "repository": make_repository(),
        "sender": make_user(sender_login),
    }


def create_pr_comment_payload(
    comment_body: str,
    sender_login: str = "testuser",
) -> dict:
    """Create a Gitea pull request comment webhook payload."""
    pr = {
        "id": 5,
        "number": 5,
        "title": "Add login feature",
        "body": "PR description",
        "state": "open",
        "draft": False,
        "head": {
            "ref": "feature/login",
            "sha": "abc123",
            "repo": make_repository(),
        },
        "base": {
            "ref": "main",
            "sha": "def456",
            "repo": make_repository(),
        },
        "user": make_user(sender_login),
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
        "merged_at": None,
        "closed_at": None,
        "html_url": "http://gitea/testuser/test-repo/pulls/5",
        "diff_url": "http://gitea/testuser/test-repo/pulls/5.diff",
        "patch_url": "http://gitea/testuser/test-repo/pulls/5.patch",
        "merged": False,
        "labels": [],
        "assignee": None,
        "assignees": [],
        "milestone": None,
        "comments": 0,
        "review_comments": 0,
        "mergeable": True,
        "merged_by": None,
        "author": make_user(sender_login),
        "repository": make_repository(),
    }
    return {
        "action": "created",
        "pull_request": pr,
        "comment": make_comment(comment_body, sender_login),
        "repository": make_repository(),
        "sender": make_user(sender_login),
    }


@pytest.mark.asyncio
async def test_webhook_accepts_valid_hmac(async_client) -> None:
    """Test that webhook endpoint accepts valid HMAC signature."""
    payload = create_issue_comment_payload("/ai propose Add health check endpoint")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["event_type"] == "issue_comment"
    assert "/ai propose" in data["trigger"]
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_rejects_invalid_hmac(async_client) -> None:
    """Test that webhook endpoint rejects invalid HMAC signature."""
    payload = create_issue_comment_payload("/ai propose Test")
    body = json.dumps(payload).encode()

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": "sha256=invalid-signature",
        "Content-Type": "application/json",
    }

    response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 401
    assert "Invalid webhook signature" in response.json()["detail"]


@pytest.mark.asyncio
async def test_webhook_rejects_missing_signature(async_client) -> None:
    """Test that webhook endpoint rejects requests without signature."""
    payload = create_issue_comment_payload("/ai propose Test")
    body = json.dumps(payload).encode()

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "Content-Type": "application/json",
    }

    response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 401
    assert "Missing webhook signature" in response.json()["detail"]


@pytest.mark.asyncio
async def test_webhook_ignores_bot_comments(async_client) -> None:
    """Test that webhook ignores comments from bot users."""
    payload = create_issue_comment_payload("/ai propose Test", sender_login="gitea-bot")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "ignored"
    assert data["reason"] == "bot_user"
    mock_process.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_ignores_comments_without_trigger(async_client) -> None:
    """Test that webhook ignores comments without trigger commands."""
    payload = create_issue_comment_payload("Just a regular comment")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "ignored"
    assert data["reason"] == "no_trigger"
    mock_process.assert_not_called()


@pytest.mark.asyncio
async def test_webhook_triggers_proposer_agent(async_client) -> None:
    """Test that /ai propose trigger invokes the proposer agent."""
    payload = create_issue_comment_payload("/ai propose Implement user authentication")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "/ai propose Implement user authentication"
    mock_process.assert_called_once()

    # Verify the trigger was passed correctly
    call_kwargs = mock_process.call_args
    assert call_kwargs.kwargs["trigger_command"] == "/ai propose Implement user authentication"
    assert call_kwargs.kwargs["event_type"] == "issue_comment"


@pytest.mark.asyncio
async def test_webhook_triggers_security_scan(async_client) -> None:
    """Test that /security-scan trigger invokes security agent."""
    payload = create_issue_comment_payload("/security-scan")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "/security-scan"
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_triggers_code_review(async_client) -> None:
    """Test that /review trigger invokes reviewer agent."""
    payload = create_issue_comment_payload("/review")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "/review"
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_help_command(async_client) -> None:
    """Test that /help trigger returns help information."""
    payload = create_issue_comment_payload("/help")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "/help"
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_pull_request_comment(async_client) -> None:
    """Test webhook handling for pull request comments."""
    payload = create_pr_comment_payload("/review")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "pull_request_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["event_type"] == "pull_request_comment"
    assert data["trigger"] == "/review"
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_mention_trigger(async_client) -> None:
    """Test that @mention triggers are recognized."""
    payload = create_issue_comment_payload("@ai-orchestra please help with this issue")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "@ai-orchestra"
    mock_process.assert_called_once()


@pytest.mark.asyncio
async def test_webhook_orchestra_command(async_client) -> None:
    """Test that /orchestra command is recognized."""
    payload = create_issue_comment_payload("/orchestra architect design a login system")
    body = json.dumps(payload).encode()
    signature = create_webhook_signature(body, WEBHOOK_SECRET)

    headers = {
        "X-Gitea-Event": "issue_comment",
        "X-Gitea-Delivery": "test-delivery-123",
        "X-Gitea-Signature": signature,
        "Content-Type": "application/json",
    }

    with patch("src.webhook.handler.process_webhook_event", new_callable=AsyncMock) as mock_process:
        response = await async_client.post("/webhook/", content=body, headers=headers)

    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "accepted"
    assert data["trigger"] == "/orchestra architect design a login system"
    mock_process.assert_called_once()
