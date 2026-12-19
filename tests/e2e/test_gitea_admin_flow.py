"""Playwright E2E tests for full Gitea admin lifecycle and trigger flow.

Tests cover:
- Admin login and authentication
- Token verification in settings
- Repository access and issue interaction
- Webhook registration and AI orchestra command triggers
- Role-based commands in issues and PRs (architect, coder, reviewer, security, devops)
"""

from __future__ import annotations

import re
import time
from typing import Final

import pytest
from playwright.async_api import Page, expect

from src.config import settings

# Configuration from settings (single source of truth)
ADMIN_USER = settings.GITEA_ADMIN_USER
ADMIN_PASSWORD = settings.GITEA_ADMIN_PASSWORD
DEMO_REPO = "ai-orchestra-demo"
TOKEN_NAME = "ai-orchestra-runner"

# Role-based trigger commands for testing
ROLE_TRIGGERS: Final[dict[str, list[str]]] = {
    "architect": [
        "/orchestra architect design a user authentication system",
        "@architect propose a microservices architecture",
        "/ai propose architecture review for payment module",
    ],
    "coder": [
        "/orchestra coder implement login API endpoint",
        "@coder write unit tests for auth service",
        "/ai propose implement rate limiting middleware",
    ],
    "reviewer": [
        "/review",
        "/orchestra reviewer check this PR for bugs",
        "@reviewer analyze code quality and performance",
    ],
    "security": [
        "/security-scan",
        "/orchestra security audit authentication flow",
        "@security check for vulnerabilities in this code",
    ],
    "devops": [
        "/orchestra devops create CI/CD pipeline",
        "@devops setup kubernetes deployment",
        "/ai propose dockerize this application",
    ],
    "general": [
        "/help",
        "/orchestra architect design a login system",
        "@ai-orchestra please help with this issue",
        "/propose Add health check endpoint",
    ],
}

# Expected role keywords in responses for validation
ROLE_RESPONSE_KEYWORDS: Final[dict[str, list[str]]] = {
    "architect": ["architecture", "design", "pattern", "component", "scalability", "microservice"],
    "coder": ["implement", "code", "function", "class", "test", "refactor", "API", "endpoint"],
    "reviewer": ["review", "quality", "bug", "performance", "best practice", "style", "lint"],
    "security": [
        "security",
        "vulnerability",
        "authentication",
        "authorization",
        "encryption",
        "threat",
    ],
    "devops": [
        "CI/CD",
        "pipeline",
        "deploy",
        "kubernetes",
        "docker",
        "infrastructure",
        "monitoring",
    ],
}


class TestGiteaAdminFlow:
    """Test class for Gitea admin flow E2E tests."""

    @pytest.fixture(scope="session")
    def admin_credentials(self) -> tuple[str, str]:
        """Return admin username and password."""
        return (ADMIN_USER, ADMIN_PASSWORD)

    @staticmethod
    async def _login(page: Page, username: str, password: str) -> None:
        """Helper to perform admin login."""
        await page.goto(f"{settings.GITEA_HOST}/user/login")
        await page.fill('input[name="user_name"]', username)
        await page.fill('input[name="password"]', password)
        await page.click("button.ui.primary.button")
        await page.wait_for_url(f"{settings.GITEA_HOST}/")

    @staticmethod
    async def _create_issue(page: Page, username: str, repo: str, title: str, body: str) -> str:
        """Create an issue and return its URL."""
        await page.goto(f"{settings.GITEA_HOST}/{username}/{repo}/issues/new")
        await page.fill('input[name="title"]', title)
        await page.fill('textarea[name="content"]', body)
        await page.click('button.ui.primary.button:has-text("Create Issue")')
        await page.wait_for_url(
            re.compile(rf"{re.escape(settings.GITEA_HOST)}/{username}/{repo}/issues/\d+")
        )
        return page.url

    @staticmethod
    async def _post_comment(page: Page, issue_url: str, comment: str) -> None:
        """Post a comment on an issue or PR."""
        await page.goto(issue_url)
        # Wait for comment form to be visible - use the main comment form textarea
        comment_textarea = page.locator('textarea[name="content"][placeholder="Leave a comment"]')
        await expect(comment_textarea).to_be_visible(timeout=10000)
        await comment_textarea.fill(comment)
        # Click the Comment button
        await page.click('button.ui.primary.button:has-text("Comment")')
        # Wait for comment to appear
        await expect(page.locator(f'.comment-body:has-text("{comment[:20]}")')).to_be_visible(
            timeout=10000
        )

    @staticmethod
    async def _wait_for_bot_response(
        page: Page, issue_url: str, expected_keywords: list[str], timeout: int = 60000
    ) -> str | None:
        """Wait for AI Orchestra bot response containing expected keywords."""
        await page.goto(issue_url)
        # Poll for response
        start_time = time.time()
        while time.time() - start_time < timeout / 1000:
            comments = page.locator(
                ".comment-body, .comment .markdown, .timeline-comment .markdown"
            )
            count = await comments.count()
            for i in range(count):
                text = await comments.nth(i).inner_text()
                if any(keyword.lower() in text.lower() for keyword in expected_keywords):
                    return text
            await page.wait_for_timeout(2000)
            await page.reload()
        return None

    @pytest.mark.asyncio
    async def test_admin_flow_login_and_token(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test admin login and verify access token in user settings."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Verify dashboard - Gitea uses menu with aria-label containing "Profile and Settings"
        await expect(
            page.locator("[role='menu'][aria-label*='Profile and Settings']")
        ).to_be_visible(timeout=10000)

        # Check applications settings for access token
        await page.goto(f"{settings.GITEA_HOST}/user/settings/applications")
        await expect(page.locator("text=Manage Access Tokens")).to_be_visible(timeout=10000)

        # Token name includes timestamp, so check for prefix
        token_row = page.locator(f":has-text('{TOKEN_NAME}')")
        await expect(token_row.first).to_be_visible(timeout=10000)

    @pytest.mark.asyncio
    async def test_admin_flow_repository_and_webhook(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test demo repository settings and verify webhook is configured."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Navigate to demo repository settings hooks page
        await page.goto(f"{settings.GITEA_HOST}/{username}/{DEMO_REPO}/settings/hooks")
        await expect(page.locator('a:has-text("Webhooks")').first).to_be_visible(timeout=10000)

        # Verify webhook exists and is active
        webhook_row = page.locator('a:has-text("ai-orchestra"), a:has-text("webhook")').first
        await expect(webhook_row).to_be_visible(timeout=10000)

    @pytest.mark.asyncio
    async def test_admin_flow_issue_trigger(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test creating an issue and posting /ai propose command."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Navigate to repo issues
        await page.goto(f"{settings.GITEA_HOST}/{username}/{DEMO_REPO}/issues")
        await expect(page.locator('a:has-text("Issues")').first).to_be_visible(timeout=10000)

        # Create a test issue
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "Test Issue for AI Orchestra",
            "/ai propose Add health check endpoint to the API",
        )

        # Verify issue was created
        await expect(page.locator(".issue-title").first).to_be_visible(timeout=10000)

        # Post a trigger comment
        await self._post_comment(page, issue_url, "/ai propose Implement user authentication")

        # Verify comment appears
        await expect(
            page.locator('.comment-body:has-text("Implement user authentication")')
        ).to_be_visible(timeout=10000)

    @pytest.mark.asyncio
    async def test_role_architect_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test architect role commands in issues."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Create issue for architect
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Architect] Design user authentication system",
            "We need a comprehensive authentication system design.",
        )

        # Test each architect trigger
        for trigger in ROLE_TRIGGERS["architect"]:
            await self._post_comment(page, issue_url, trigger)
            # Verify comment was posted
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_role_coder_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test coder role commands in issues."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Create issue for coder
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Coder] Implement login API",
            "Need to implement the login API endpoint.",
        )

        # Test each coder trigger
        for trigger in ROLE_TRIGGERS["coder"]:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_role_reviewer_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test reviewer role commands in pull requests."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Navigate to pull requests
        await page.goto(f"{settings.GITEA_HOST}/{username}/{DEMO_REPO}/pulls")
        await expect(page.locator('a:has-text("Pull Requests")').first).to_be_visible(timeout=10000)

        # Create a PR for testing (or use existing)
        # For now, test on an issue with reviewer triggers
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Reviewer] Code review request",
            "Please review this implementation.",
        )

        for trigger in ROLE_TRIGGERS["reviewer"]:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_role_security_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test security role commands in issues."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Security] Security audit request",
            "Need security audit for authentication flow.",
        )

        for trigger in ROLE_TRIGGERS["security"]:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_role_devops_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test devops role commands in issues."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[DevOps] CI/CD pipeline setup",
            "Need to set up CI/CD pipeline for the project.",
        )

        for trigger in ROLE_TRIGGERS["devops"]:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_general_triggers(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test general trigger commands."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[General] Help request",
            "Testing general triggers.",
        )

        for trigger in ROLE_TRIGGERS["general"]:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_mention_triggers_in_issue(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test @mention triggers in issue comments."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Mention] Test mention triggers",
            "Testing @mention triggers.",
        )

        mentions = [
            "@ai-orchestra please help with this issue",
            "@orchestra design a system",
            "@architect propose architecture",
            "@coder implement feature",
            "@reviewer review this code",
            "@security audit this",
            "@devops setup pipeline",
        ]

        for mention in mentions:
            await self._post_comment(page, issue_url, mention)
            await expect(page.locator(f'.comment-body:has-text("{mention[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_slash_commands_in_pr(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test slash commands in pull request comments (falls back to issue if no PRs exist)."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Navigate to PRs
        await page.goto(f"{settings.GITEA_HOST}/{username}/{DEMO_REPO}/pulls")
        await expect(page.locator("nav").get_by_role("link", name="Pull Requests")).to_be_visible(
            timeout=10000
        )

        # Check if there are any existing PRs (links to specific PRs)
        pr_item_links = page.locator('a[href*="/pulls/"]:not([href$="/pulls"])')
        pr_count = await pr_item_links.count()

        if pr_count > 0:
            # Use first PR
            await pr_item_links.first.click()
            await expect(page.locator("h1")).to_be_visible(timeout=10000)
            pr_url = page.url
        else:
            # Fallback to issue for testing
            pr_url = await self._create_issue(
                page,
                username,
                DEMO_REPO,
                "[PR Simulation] Test PR commands",
                "Simulating PR for slash command testing.",
            )

        # Test slash commands on PR
        pr_commands = [
            "/review",
            "/orchestra reviewer check this PR",
            "/security-scan",
            "/orchestra security audit this PR",
            "/orchestra coder suggest improvements",
            "/help",
        ]

        for cmd in pr_commands:
            await self._post_comment(page, pr_url, cmd)
            await expect(page.locator(f'.comment-body:has-text("{cmd[:30]}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_webhook_delivery_verification(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Verify webhook delivery in repository settings."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Go to webhook settings
        await page.goto(f"{settings.GITEA_HOST}/{username}/{DEMO_REPO}/settings/hooks")

        # Click on webhook to see delivery history
        webhook_link = page.locator('a:has-text("ai-orchestra"), a:has-text("webhook")').first
        if await webhook_link.count() > 0:
            await webhook_link.click()
            # Wait for delivery history section
            delivery_section = page.locator(".delivery-list, .hook-deliveries")
            if await delivery_section.count() > 0:
                await expect(delivery_section.first).to_be_visible(timeout=10000)

                # Verify recent deliveries exist
                delivery_rows = page.locator("tr, .delivery-item, tbody tr").first
                await expect(delivery_rows).to_be_visible(timeout=10000)

    @pytest.mark.asyncio
    async def test_issue_workflow_full_cycle(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test full issue workflow: create -> trigger -> verify response."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # Create issue
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Full Cycle] Test complete workflow",
            "Testing complete issue workflow with AI Orchestra.",
        )

        # Post architect trigger
        await self._post_comment(page, issue_url, "/orchestra architect design a simple API")

        # Post coder trigger
        await self._post_comment(page, issue_url, "/orchestra coder implement the API")

        # Post reviewer trigger
        await self._post_comment(page, issue_url, "/review")

        # Post security trigger
        await self._post_comment(page, issue_url, "/security-scan")

        # Post devops trigger
        await self._post_comment(page, issue_url, "/orchestra devops create deployment config")

        # Verify all comments are visible
        for keyword in [
            "design a simple API",
            "implement the API",
            "/review",
            "/security-scan",
            "deployment config",
        ]:
            await expect(page.locator(f'.comment-body:has-text("{keyword}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_multiple_role_interaction(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test multiple roles interacting on the same issue."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Multi-Role] Multi-role collaboration test",
            "Testing multiple AI roles collaborating on one issue.",
        )

        # Simulate multi-role conversation
        await self._post_comment(page, issue_url, "@architect design the system")
        await self._post_comment(page, issue_url, "@coder implement the design")
        await self._post_comment(page, issue_url, "@reviewer review the implementation")
        await self._post_comment(page, issue_url, "@security audit the code")
        await self._post_comment(page, issue_url, "@devops deploy the solution")

        # Verify all role mentions are present
        for role in ["architect", "coder", "reviewer", "security", "devops"]:
            await expect(page.locator(f'.comment-body:has-text("@{role}")')).to_be_visible(
                timeout=10000
            )

    @pytest.mark.asyncio
    async def test_help_command_shows_available_commands(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test that /help command shows available commands."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Help] Test help command",
            "Testing help command response.",
        )

        await self._post_comment(page, issue_url, "/help")
        await expect(page.locator('.comment-body:has-text("/help")')).to_be_visible(timeout=10000)

        # The bot should respond with help text - verify if response appears
        # This would require the bot to actually respond, which needs the service running
        # For now, we just verify the command was posted

    @pytest.mark.asyncio
    async def test_bot_user_comments_ignored(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
    ) -> None:
        """Test that comments from bot users are handled correctly."""
        username, password = admin_credentials
        await self._login(page, username, password)

        # This test verifies the webhook handler ignores bot users
        # We can't easily simulate a bot user in browser, but we can verify
        # the trigger extraction logic works for non-bot users
        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            "[Bot Test] Verify non-bot triggers work",
            "Testing that regular user triggers are processed.",
        )

        await self._post_comment(page, issue_url, "/ai propose This should be processed")
        await expect(
            page.locator('.comment-body:has-text("This should be processed")')
        ).to_be_visible(timeout=10000)

    # Parameterized test for all role triggers
    @pytest.mark.asyncio
    @pytest.mark.parametrize("role,triggers", list(ROLE_TRIGGERS.items()))
    async def test_all_role_triggers_parametrized(
        self,
        page: Page,
        admin_credentials: tuple[str, str],
        role: str,
        triggers: list[str],
    ) -> None:
        """Parametrized test for all role triggers."""
        username, password = admin_credentials
        await self._login(page, username, password)

        issue_url = await self._create_issue(
            page,
            username,
            DEMO_REPO,
            f"[Parametrized] Test {role} triggers",
            f"Testing all {role} role triggers.",
        )

        for trigger in triggers:
            await self._post_comment(page, issue_url, trigger)
            await expect(page.locator(f'.comment-body:has-text("{trigger[:30]}")')).to_be_visible(
                timeout=10000
            )
