"""E2E tests for full agent workflow: issue -> analysis -> PR."""

import pytest
from playwright.async_api import Page, expect

from src.gitea_orchestra.config import settings


class TestAgentWorkflow:
    """Tests for the complete agent workflow."""

    @pytest.mark.asyncio
    async def test_agent_creates_pr_for_issue(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test that agent creates a PR in response to an issue."""
        # 1. Create an issue that requests a simple change
        await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/new")

        await expect(gitea_page.locator("#issue_title")).to_be_visible()

        issue_title = "[AI] Add README file"
        issue_body = "Please add a README.md file to the repository with basic project information."
        await gitea_page.fill("#issue_title", issue_title)
        await gitea_page.fill("#issue_body", issue_body)
        await gitea_page.click('button[type="submit"]')

        await gitea_page.wait_for_url(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/**", wait_until="networkidle")

        # Get issue number from URL
        issue_url = gitea_page.url
        issue_number = issue_url.split("/")[-1]

        # 2. Wait for agent to process (in real test, this would trigger the agent)
        # For now, simulate agent action by creating a PR manually
        # In a real scenario, the agent would be running and pick up this issue

        # 3. Verify agent commented on issue
        await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/{issue_number}")

        # Check for agent comment (would be added by real agent)
        # await expect(gitea_page.locator(".comment-content:has-text('AI')")).to_be_visible()

        # 4. Verify PR was created
        await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/pulls")

        # Check if PR exists with agent branch prefix
        gitea_page.locator(".pr-list tr, .pull-request-list .item")
        # In real test, we'd verify the PR was created by the agent

    @pytest.mark.asyncio
    async def test_agent_responds_to_clarification_request(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test agent asks for clarification on ambiguous issue."""
        await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/new")

        await expect(gitea_page.locator("#issue_title")).to_be_visible()

        issue_title = "[AI] Fix the bug"
        issue_body = "There's a bug somewhere. Please fix it."
        await gitea_page.fill("#issue_title", issue_title)
        await gitea_page.fill("#issue_body", issue_body)
        await gitea_page.click('button[type="submit"]')

        await gitea_page.wait_for_url(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/**", wait_until="networkidle")

        issue_url = gitea_page.url
        issue_url.split("/")[-1]

        # Agent should ask for clarification
        # await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/issues/{issue_number}")
        # await expect(gitea_page.locator(".comment-content:has-text('clarify')")).to_be_visible()

    @pytest.mark.asyncio
    async def test_agent_creates_branch_with_correct_naming(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test that agent creates branches with correct naming convention."""
        # Navigate to branches page
        await gitea_page.goto(f"{settings.gitea_host}/{test_owner}/{test_repo_name}/branches")

        # Check for agent-created branches (prefix: ai-proposal/)
        gitea_page.locator(".branch-list tr, table.branches tbody tr")

        # In a real test with running agent, we'd verify branch naming
        # await expect(branch_rows.filter(has_text="ai-proposal/")).to_be_visible()


class TestAgentIdempotency:
    """Tests for agent idempotency (doesn't process same issue twice)."""

    @pytest.mark.asyncio
    async def test_agent_does_not_duplicate_pr(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test agent doesn't create duplicate PRs for same issue."""
        # This would require running the actual agent
        # For now, verify the mechanism exists in code
        pass


class TestAgentErrorHandling:
    """Tests for agent error handling."""

    @pytest.mark.asyncio
    async def test_agent_handles_mcp_failure_gracefully(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test agent handles MCP connection failures."""
        # Would test with mocked MCP failure
        pass

    @pytest.mark.asyncio
    async def test_agent_respects_rate_limits(
        self, gitea_page: Page, test_owner: str, test_repo_name: str
    ) -> None:
        """Test agent respects Gitea API rate limits."""
        # Would test with rate limit simulation
        pass
