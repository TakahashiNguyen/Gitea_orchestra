#!/usr/bin/env python3
"""Live integration test for the Anthropic webhook pipeline with Gitea.

This script:
1. Registers a webhook on a test repository pointing to ai-orchestra-runner
2. Creates a test issue
3. Posts a comment with the /ai propose trigger
4. Polls for the AI Orchestra response

Requires:
- Running Gitea instance with the admin user created by
  scripts/setup_gitea_admin.sh
- Running ai-orchestra-runner with a valid OpenAI API key
- GITEA_RUNNER_TOKEN configured in the environment (via src/config.py)
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import httpx

# Add the repository root to sys.path so `src` imports resolve when this
# script is run directly (python scripts/test_openai_gitea_hook.py).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import settings
from src.gitea_client.client import GiteaClient
from src.gitea_client.params.issue_create import CreateIssueParams
from src.gitea_client.params.webhook_create import CreateWebhookParams
from src.observability.logging import LoggingConfig

LoggingConfig.setup_logging()
logger = LoggingConfig.get_logger(__name__)

# Configuration
RUNNER_HEALTH_URL = "http://localhost:5678/healthz"  # Runner health endpoint (host)
# Webhook URL reachable from the Gitea container on the compose network
RUNNER_WEBHOOK_URL = "http://ai-orchestra-runner:5678/webhook"
WEBHOOK_SECRET = settings.GITEA_WEBHOOK_SECRET  # Shared secret for webhook HMAC validation
ADMIN_USER = os.getenv("GITEA_ADMIN_USER", "admin")  # Gitea admin username
TEST_REPO = "ai-orchestra-webhook-test"  # Repository used for the live test
ISSUE_TITLE = "Test Issue for AI Orchestra Webhook"  # Title of the created test issue
ISSUE_BODY = "This is a test issue to verify the webhook pipeline works."  # Body of the test issue
TRIGGER_COMMENT = "/ai propose Add a simple health check endpoint"  # AI trigger comment
POLL_TIMEOUT = 120  # seconds to wait for the AI response
POLL_INTERVAL = 5  # seconds between comment polls
HTTP_OK = 200  # HTTP status code for a successful health check
BOT_USERS = ("ai-orchestra-runner", "gitea-bot")  # Usernames treated as the AI responder


async def wait_for_runner_ready(timeout: int = 60) -> bool:
    """Wait for ai-orchestra-runner to be ready.

    Args:
        timeout: Maximum seconds to wait for the health endpoint.

    Returns:
        True if the runner responded with HTTP 200, False on timeout.
    """
    logger.info("Waiting for ai-orchestra-runner to be ready...")
    start = time.time()
    ready = False
    while time.time() - start < timeout and not ready:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(RUNNER_HEALTH_URL, timeout=5.0)
                ready = response.status_code == HTTP_OK
        except Exception:  # Runner may not be up yet; keep polling
            ready = False
        if not ready:
            await asyncio.sleep(2)
    if ready:
        logger.info("ai-orchestra-runner is ready!")
    else:
        logger.error("ai-orchestra-runner did not become ready in time")
    return ready


async def ensure_webhook_registered(client: GiteaClient, owner: str, repo: str) -> bool:
    """Ensure a webhook pointing at the runner is registered for the repository.

    Args:
        client: Authenticated Gitea API client.
        owner: Repository owner.
        repo: Repository name.

    Returns:
        True if the webhook already exists or was created, False otherwise.
    """
    logger.info(f"Checking webhooks for {owner}/{repo}...")
    registered = False
    try:
        webhooks = await client.files.list_webhooks(owner, repo)
        for hook in webhooks:
            config = hook.get("config", {})
            if config.get("url") == RUNNER_WEBHOOK_URL:
                logger.info(f"Webhook already registered: {config['url']}")
                registered = True
    except Exception:
        logger.exception(f"Could not list webhooks for {owner}/{repo}")

    if not registered:
        logger.info(f"Registering webhook to {RUNNER_WEBHOOK_URL}...")
        try:
            await client.files.create_webhook(
                CreateWebhookParams(
                    owner=owner,
                    repo=repo,
                    url=RUNNER_WEBHOOK_URL,
                    secret=WEBHOOK_SECRET,
                    events=[
                        "issue_comment",
                        "issues",
                        "pull_request",
                        "pull_request_comment",
                        "push",
                    ],
                )
            )
            logger.info("Webhook registered successfully")
            registered = True
        except Exception:
            logger.exception("Failed to register webhook")
    return registered


async def create_test_issue(client: GiteaClient, owner: str, repo: str) -> int | None:
    """Create a test issue and return its number.

    Args:
        client: Authenticated Gitea API client.
        owner: Repository owner.
        repo: Repository name.

    Returns:
        The created issue number, or None if creation failed.
    """
    logger.info(f"Creating test issue in {owner}/{repo}...")
    issue_number: int | None = None
    try:
        issue = await client.issues.create_issue(
            CreateIssueParams(
                owner=owner,
                repo=repo,
                title=ISSUE_TITLE,
                body=ISSUE_BODY,
            )
        )
        issue_number = issue["number"]
        logger.info(f"Created issue #{issue_number}: {issue['html_url']}")
    except Exception:
        logger.exception("Failed to create issue")
    return issue_number


async def post_trigger_comment(
    client: GiteaClient, owner: str, repo: str, issue_number: int
) -> bool:
    """Post the trigger comment on the issue.

    Args:
        client: Authenticated Gitea API client.
        owner: Repository owner.
        repo: Repository name.
        issue_number: Issue to comment on.

    Returns:
        True if the comment was posted, False otherwise.
    """
    logger.info(f"Posting trigger comment on issue #{issue_number}...")
    posted = False
    try:
        await client.create_issue_comment(
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            body=TRIGGER_COMMENT,
        )
        logger.info("Trigger comment posted successfully")
        posted = True
    except Exception:
        logger.exception("Failed to post comment")
    return posted


async def poll_for_response(
    client: GiteaClient,
    owner: str,
    repo: str,
    issue_number: int,
    timeout: int = POLL_TIMEOUT,
) -> bool:
    """Poll for the AI Orchestra response comment.

    Args:
        client: Authenticated Gitea API client.
        owner: Repository owner.
        repo: Repository name.
        issue_number: Issue to poll for comments.
        timeout: Maximum seconds to wait for a response.

    Returns:
        True if an AI response comment was seen, False on timeout.
    """
    logger.info(f"Polling for AI response on issue #{issue_number} (timeout: {timeout}s)...")
    start = time.time()
    seen_comments: set[int] = set()
    responded = False

    while time.time() - start < timeout and not responded:
        try:
            comments = await client.list_issue_comments(owner, repo, issue_number)
            for comment in comments:
                comment_id = comment["id"]
                if comment_id in seen_comments:
                    continue
                seen_comments.add(comment_id)

                body = comment.get("body", "")
                user = comment.get("user", {}).get("login", "unknown")
                logger.info(f"New comment from {user}: {body[:100]}...")

                if user in BOT_USERS or "AI Orchestra" in body:
                    logger.info("AI Orchestra responded!")
                    logger.info(f"Response: {body}")
                    responded = True
        except Exception:
            logger.exception("Error polling comments")

        if not responded:
            await asyncio.sleep(POLL_INTERVAL)

    if not responded:
        logger.error(f"Timeout: No AI response received within {timeout}s")
    return responded


async def main() -> int:
    """Run the live OpenAI webhook integration test.

    Returns:
        Process exit code: 0 on success, 1 on failure.
    """
    logger.info("=" * 60)
    logger.info("Starting OpenAI Webhook Integration Test")
    logger.info("=" * 60)

    # Validate configuration
    if not settings.ANTHROPIC_API_KEY:
        logger.error("ANTHROPIC_API_KEY not configured")
        return 1

    if not settings.GITEA_RUNNER_TOKEN:
        logger.error("GITEA_RUNNER_TOKEN not configured")
        return 1

    if not WEBHOOK_SECRET:
        logger.error("GITEA_WEBHOOK_SECRET not configured")
        return 1

    # Wait for runner
    if not await wait_for_runner_ready():
        return 1

    success = False
    # Initialize Gitea client
    async with GiteaClient() as client:
        # Ensure webhook is registered
        if not await ensure_webhook_registered(client, ADMIN_USER, TEST_REPO):
            logger.warning("Webhook registration failed, continuing anyway...")

        # Create test issue, post the trigger comment, and poll for the response
        issue_number = await create_test_issue(client, ADMIN_USER, TEST_REPO)
        if issue_number is not None and await post_trigger_comment(
            client, ADMIN_USER, TEST_REPO, issue_number
        ):
            success = await poll_for_response(client, ADMIN_USER, TEST_REPO, issue_number)

    logger.info("=" * 60)
    if success:
        logger.info("INTEGRATION TEST PASSED")
    else:
        logger.info("INTEGRATION TEST FAILED")
    logger.info("=" * 60)

    return 0 if success else 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
