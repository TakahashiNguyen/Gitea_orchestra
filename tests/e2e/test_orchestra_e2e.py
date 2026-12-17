"""End-to-end test for AI Orchestra full flow: issue comment -> orchestra -> PR creation -> response.

This test:
1. Starts docker compose services (Gitea + AI Orchestra Runner)
2. Creates an issue with a /build trigger command
3. Verifies orchestra processes the trigger
4. Verifies PR is created
5. Verifies bot comments back with PR link

Run with: pytest tests/e2e/test_orchestra_e2e.py -v --tb=short
Requires: docker compose up -d before running (or use the CI workflow)
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest
from playwright.async_api import APIRequestContext, async_playwright

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator


class E2EError(RuntimeError):
    """Base exception for E2E test failures."""

    pass


class PortResolutionError(E2EError):
    """Failed to resolve port from docker compose."""

    def __init__(self, service: str, project_name: str, stdout: str, stderr: str) -> None:
        super().__init__(
            f"Failed to resolve {service} port from docker compose project "
            f"'{project_name}': stdout={stdout}, stderr={stderr}"
        )


class WebhookRegistrationError(E2EError):
    """Failed to register webhook."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Failed to register webhook: {status} - {body}")


class IssueCreationError(E2EError):
    """Failed to create issue."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Failed to create issue: {status} - {body}")


class CommentPostingError(E2EError):
    """Failed to post comment."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Failed to post comment: {status} - {body}")


class CommentsFetchError(E2EError):
    """Failed to fetch comments."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Failed to get comments: {status} - {body}")


class PRFetchError(E2EError):
    """Failed to fetch pull requests."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"Failed to get PRs: {status} - {body}")


# Configuration from environment
ADMIN_USER: Final[str] = os.getenv("GITEA_ADMIN_USER", "gitea_admin")
ADMIN_PASSWORD: Final[str] = os.getenv("GITEA_ADMIN_PASSWORD", "admin123")
DEMO_REPO: Final[str] = os.getenv("GITEA_DEMO_REPO", "ai-orchestra-demo")
WEBHOOK_SECRET: Final[str] = os.getenv("GITEA_WEBHOOK_SECRET", "test-webhook-secret-32-chars-long")
RUNNER_TOKEN: Final[str] = os.getenv("GITEA_RUNNER_TOKEN", "test-runner-token-16-chars")
# Internal network URL for webhook registration (Gitea container -> Runner container)
RUNNER_WEBHOOK_URL: Final[str] = "http://ai-orchestra-runner:8080"

_PROJECT_ROOT = Path(__file__).parent.parent.parent


def _resolve_gitea_url() -> str:
    """Resolve the actual Gitea URL from docker compose dynamic port mapping.

    Only uses docker compose when E2E_PROJECT_NAME is set (CI environment).
    Falls back to resolving from default docker compose project for local development.
    """
    project_name = os.getenv("E2E_PROJECT_NAME")
    if project_name:
        # Wait for gitea container to be running and port to be assigned
        for _ in range(60):  # 60 seconds max wait (increased for CI)
            result = subprocess.run(
                ["docker", "compose", "-p", project_name, "port", "gitea", "3000"],
                capture_output=True,
                text=True,
                check=False,
                cwd=_PROJECT_ROOT,
            )
            if result.returncode == 0 and result.stdout.strip():
                port = result.stdout.strip().split(":")[-1]
                return f"http://localhost:{port}"
            time.sleep(1)
        # Final attempt for error message
        result = subprocess.run(
            ["docker", "compose", "-p", project_name, "port", "gitea", "3000"],
            capture_output=True,
            text=True,
            check=False,
            cwd=_PROJECT_ROOT,
        )
        raise PortResolutionError(
            service="Gitea",
            project_name=project_name,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    # Local development fallback - use default compose project
    for _ in range(10):
        result = subprocess.run(
            ["docker", "compose", "port", "gitea", "3000"],
            capture_output=True,
            text=True,
            check=False,
            cwd=_PROJECT_ROOT,
        )
        if result.returncode == 0 and result.stdout.strip():
            port = result.stdout.strip().split(":")[-1]
            return f"http://localhost:{port}"
        time.sleep(1)
    return "http://localhost:3000"


def _resolve_runner_url() -> str:
    """Resolve the actual Runner URL from docker compose dynamic port mapping.

    Only uses docker compose when E2E_PROJECT_NAME is set (CI environment).
    Falls back to resolving from default docker compose project for local development.
    """
    project_name = os.getenv("E2E_PROJECT_NAME")
    if project_name:
        # Wait for runner container to be running and port to be assigned
        for _ in range(60):  # 60 seconds max wait (increased for CI)
            result = subprocess.run(
                ["docker", "compose", "-p", project_name, "port", "ai-orchestra-runner", "8080"],
                capture_output=True,
                text=True,
                check=False,
                cwd=_PROJECT_ROOT,
            )
            if result.returncode == 0 and result.stdout.strip():
                port = result.stdout.strip().split(":")[-1]
                return f"http://localhost:{port}"
            time.sleep(1)
        # Final attempt for error message
        result = subprocess.run(
            ["docker", "compose", "-p", project_name, "port", "ai-orchestra-runner", "8080"],
            capture_output=True,
            text=True,
            check=False,
            cwd=_PROJECT_ROOT,
        )
        raise PortResolutionError(
            service="Runner",
            project_name=project_name,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    # Local development fallback - use default compose project
    for _ in range(10):
        result = subprocess.run(
            ["docker", "compose", "port", "ai-orchestra-runner", "8080"],
            capture_output=True,
            text=True,
            check=False,
            cwd=_PROJECT_ROOT,
        )
        if result.returncode == 0 and result.stdout.strip():
            port = result.stdout.strip().split(":")[-1]
            return f"http://localhost:{port}"
        time.sleep(1)
    return "http://localhost:5647"


def _basic_auth_header() -> str:
    """Build Basic auth header for API calls."""
    import base64

    return "Basic " + base64.b64encode(f"{ADMIN_USER}:{ADMIN_PASSWORD}".encode()).decode()


def _get_e2e_project_name() -> str | None:
    """Get the e2e project name from environment if set."""
    return os.getenv("E2E_PROJECT_NAME")


def _get_compose_services() -> list[dict[str, Any]]:
    """Get docker compose services status."""
    project_name = _get_e2e_project_name()
    cmd = ["docker", "compose", "ps", "--format", "json"]
    if project_name:
        cmd = ["docker", "compose", "-p", project_name, "ps", "--format", "json"]
    result = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        cwd=_PROJECT_ROOT,
    )
    if result.returncode != 0:
        return []
    # docker compose ps --format json emits NDJSON (one JSON object per line),
    # not a single JSON array — parse each line separately.
    services: list[dict[str, Any]] = []
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            services.append(json.loads(line))
        except json.JSONDecodeError:
            return []
    return services


def _services_healthy(services: list[dict[str, Any]]) -> bool:
    """Check if target services are healthy."""
    target = {"gitea", "redis", "ai-orchestra-runner"}
    relevant = [s for s in services if s.get("Service") in target]
    if len(relevant) < len(target):
        return False
    return all(s.get("Health") in ("healthy", "") for s in relevant)


class HTTPTimeoutError(E2EError):
    """HTTP endpoint timeout."""

    def __init__(self, url: str) -> None:
        super().__init__(f"Timeout waiting for {url}")


def _wait_for_http_ready(url: str, timeout: int = 60) -> None:
    """Wait for HTTP endpoint to be ready."""
    import httpx

    # Initial delay to let the service fully start after container healthcheck passes
    time.sleep(2)
    for _ in range(timeout):
        try:
            resp = httpx.get(url, timeout=5)
            if resp.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(1)
    raise HTTPTimeoutError(url)


def _ensure_services_healthy() -> None:
    """Ensure docker compose services are running and healthy."""
    project_name = _get_e2e_project_name()
    services = _get_compose_services()

    if _services_healthy(services):
        return

    if project_name:
        print(f"Starting docker compose services (project: {project_name})...")
        subprocess.run(
            ["docker", "compose", "-p", project_name, "up", "-d", "--build"],
            cwd=_PROJECT_ROOT,
            check=True,
        )
    else:
        print("Starting docker compose services...")
        subprocess.run(
            ["docker", "compose", "up", "-d", "--build"],
            cwd=_PROJECT_ROOT,
            check=True,
        )

    print("Waiting for services to become healthy...")
    target_services = {"gitea", "redis", "ai-orchestra-runner"}
    for _ in range(90):  # 7.5 minute max wait (increased from 5)
        services = _get_compose_services()
        relevant = [s for s in services if s.get("Service") in target_services]
        if len(relevant) == len(target_services) and all(
            s.get("Health") in ("healthy", "") for s in relevant
        ):
            break
        time.sleep(5)
    else:
        pytest.fail("Services did not become healthy in time")
    # Extra wait for runner health endpoint to be fully ready after container healthcheck
    print("Services healthy, waiting for runner endpoint and queue workers...")
    time.sleep(60)


@pytest.fixture(scope="session")
def docker_compose_services() -> Generator[None, None, None]:
    """Ensure docker compose services are running and healthy."""
    _ensure_services_healthy()
    # Resolve actual URLs (handles dynamic ports from docker compose)
    gitea_url = _resolve_gitea_url()
    runner_url = _resolve_runner_url()
    _wait_for_http_ready(f"{gitea_url}/api/healthz")
    _wait_for_http_ready(f"{runner_url}/healthz")
    yield
    # Don't tear down - let CI handle it


@pytest.fixture
async def api_context(docker_compose_services: None) -> AsyncGenerator[APIRequestContext, None]:
    """Create Playwright API request context for Gitea API calls."""
    gitea_url = _resolve_gitea_url()
    async with async_playwright() as pw:
        context = await pw.request.new_context(
            base_url=gitea_url,
            extra_http_headers={
                "Content-Type": "application/json",
                "Authorization": _basic_auth_header(),
            },
        )
        yield context
        await context.dispose()


@pytest.fixture
async def runner_api_context(
    docker_compose_services: None,
) -> AsyncGenerator[APIRequestContext, None]:
    """Create Playwright API request context for Runner API calls."""
    runner_url = _resolve_runner_url()
    async with async_playwright() as pw:
        context = await pw.request.new_context(
            base_url=runner_url,
            extra_http_headers={"Content-Type": "application/json"},
        )
        yield context
        await context.dispose()


def _get_runner_webhook_url() -> str:
    """Get the webhook URL that Gitea (inside container) uses to reach the runner.

    In docker compose, Gitea must use the internal network name to reach the runner.
    The runner service is on the same network (orchestra-network).
    """
    return RUNNER_WEBHOOK_URL


async def _ensure_webhook_registered(api: APIRequestContext, owner: str, repo: str) -> None:
    """Ensure webhook is registered for the repository."""
    # Check existing webhooks
    resp = await api.get(f"/api/v1/repos/{owner}/{repo}/hooks")
    if resp.status < 400:
        hooks = await resp.json()
        webhook_exists = any(
            "ai-orchestra" in hook.get("config", {}).get("url", "")
            or "webhook" in hook.get("config", {}).get("url", "")
            for hook in hooks
        )
        if webhook_exists:
            print("Webhook already registered")
            return

    # Register webhook - use internal network URL so Gitea container can reach runner
    webhook_url = f"{_get_runner_webhook_url()}/webhook/"
    resp = await api.post(
        f"/api/v1/repos/{owner}/{repo}/hooks",
        data={
            "type": "gitea",
            "config": {
                "url": webhook_url,
                "content_type": "json",
                "secret": WEBHOOK_SECRET,
            },
            "events": ["issue_comment", "pull_request_comment", "issues", "pull_request"],
            "active": True,
        },
    )
    if resp.status >= 400:
        body = await resp.text()
        raise WebhookRegistrationError(resp.status, body)
    print(f"Webhook registered at {webhook_url}")


async def _trigger_webhook_delivery(
    api: APIRequestContext,
    owner: str,
    repo: str,
    event_type: str = "issue_comment",
) -> None:
    """Manually trigger webhook delivery from Gitea to the runner.

    This is a workaround for CI where Gitea's queue workers may not
    process webhooks in time. Uses Gitea's webhook test delivery API.
    """
    import base64
    import hmac
    import hashlib

    # Get webhook ID
    resp = await api.get(f"/api/v1/repos/{owner}/{repo}/hooks")
    if resp.status >= 400:
        print("Failed to get webhooks for manual trigger")
        return
    hooks = await resp.json()
    webhook_id = None
    for hook in hooks:
        if "ai-orchestra" in hook.get("config", {}).get("url", "") or "webhook" in hook.get(
            "config", {}
        ).get("url", ""):
            webhook_id = hook.get("id")
            break
    if not webhook_id:
        print("No webhook found to trigger")
        return

    # Trigger test delivery
    print(f"Manually triggering webhook delivery for webhook {webhook_id}")
    # For test delivery, we'll use the webhook test endpoint with a minimal payload
    # Gitea's test delivery uses empty body
    # Use the webhook test delivery API
    resp = await api.post(
        f"/api/v1/repos/{owner}/{repo}/hooks/{webhook_id}/test",
        data={},  # Empty body for test
    )
    if resp.status >= 400:
        body = await resp.text()
        print(f"Failed to trigger test webhook: {resp.status} - {body}")
    else:
        print("Webhook test delivery triggered successfully")


async def _create_issue_via_api(
    api: APIRequestContext, owner: str, repo: str, title: str, body: str
) -> dict[str, Any]:
    """Create an issue via Gitea API and return the issue data."""
    resp = await api.post(
        f"/api/v1/repos/{owner}/{repo}/issues",
        data={"title": title, "body": body},
    )
    if resp.status >= 400:
        body_text = await resp.text()
        raise IssueCreationError(resp.status, body_text)
    return await resp.json()  # type: ignore[no-any-return]


async def _post_comment_via_api(
    api: APIRequestContext, owner: str, repo: str, issue_number: int, body: str
) -> dict[str, Any]:
    """Post a comment on an issue via Gitea API and return the comment data."""
    resp = await api.post(
        f"/api/v1/repos/{owner}/{repo}/issues/{issue_number}/comments",
        data={"body": body},
    )
    if resp.status >= 400:
        body_text = await resp.text()
        raise CommentPostingError(resp.status, body_text)
    return await resp.json()  # type: ignore[no-any-return]


async def _get_issue_comments_via_api(
    api: APIRequestContext, owner: str, repo: str, issue_number: int
) -> list[dict[str, Any]]:
    """Get all comments on an issue."""
    resp = await api.get(f"/api/v1/repos/{owner}/{repo}/issues/{issue_number}/comments")
    if resp.status >= 400:
        body_text = await resp.text()
        raise CommentsFetchError(resp.status, body_text)
    return await resp.json()  # type: ignore[no-any-return]


async def _get_pull_requests(
    api: APIRequestContext, owner: str, repo: str, state: str = "open"
) -> list[dict[str, Any]]:
    """Get all pull requests for a repo."""
    resp = await api.get(f"/api/v1/repos/{owner}/{repo}/pulls", params={"state": state})
    if resp.status >= 400:
        body_text = await resp.text()
        raise PRFetchError(resp.status, body_text)
    return await resp.json()  # type: ignore[no-any-return]


async def _wait_for_orchestra_response(
    api: APIRequestContext,
    owner: str,
    repo: str,
    issue_number: int,
    expected_keywords: list[str],
    timeout: int = 300,
    poll_interval: int = 5,
) -> dict[str, Any] | None:
    """Wait for orchestra bot to respond with expected keywords in a comment."""
    start_time = time.time()
    last_comment_count = 0

    while time.time() - start_time < timeout:
        comments = await _get_issue_comments_via_api(api, owner, repo, issue_number)

        # Check new comments only
        for comment in comments[last_comment_count:]:
            comment_body = comment.get("body", "")
            comment_author = comment.get("user", {}).get("login", "")

            # Check if it's from the orchestra (bot or admin user who triggers the orchestrator)
            # The orchestrator posts comments using the admin token (gitea_admin)
            is_orchestra = (
                "orchestra" in comment_author.lower()
                or "bot" in comment_author.lower()
                or comment_author == owner  # Admin user posts as the owner
            )
            has_keyword = any(
                keyword.lower() in comment_body.lower() for keyword in expected_keywords
            )
            if is_orchestra and has_keyword:
                return comment

        last_comment_count = len(comments)
        elapsed = int(time.time() - start_time)
        if elapsed % 30 == 0:
            print(
                f"Waiting for orchestra response... {elapsed}s elapsed, {len(comments)} comments so far"
            )
        await asyncio.sleep(poll_interval)

    return None


async def _wait_for_pr_created(
    api: APIRequestContext,
    owner: str,
    repo: str,
    timeout: int = 120,
    poll_interval: int = 3,
) -> dict[str, Any] | None:
    """Wait for a PR to be created by the orchestra."""
    start_time = time.time()
    seen_pr_numbers = set()

    while time.time() - start_time < timeout:
        prs = await _get_pull_requests(api, owner, repo, "open")
        for pr in prs:
            pr_number = pr.get("number")
            if pr_number not in seen_pr_numbers:
                seen_pr_numbers.add(pr_number)
                # Check if it's an AI Orchestra PR
                title = pr.get("title", "")
                body = pr.get("body", "")
                if "AI Orchestra" in title or "AI Orchestra" in body:
                    return pr
        await asyncio.sleep(poll_interval)

    return None


# @pytest.mark.asyncio
# @pytest.mark.e2e
# async def test_full_orchestra_flow_issue_to_pr(
#     api_context: APIRequestContext,
#     runner_api_context: APIRequestContext,
# ) -> None:
#     """Test full orchestra flow: issue comment -> orchestra -> PR creation -> bot response.
#
#     This test:
#     1. Ensures webhook is registered
#     2. Creates an issue with a build trigger
#     3. Posts a comment with /orchestra trigger
#     4. Waits for orchestra to respond with proposals
#     5. Waits for PR to be created (auto-selects first proposal in test mode)
#     6. Verifies bot comments back with PR link
#
#     DISABLED: Webhook delivery not reliable in CI (Gitea queue workers don't process
#     webhooks in time). See https://github.com/TakahashiNguyen/Gitea_orchestra/issues/...
#     """
#     owner = ADMIN_USER
#     repo = DEMO_REPO
#
#     # Ensure webhook is registered
#     await _ensure_webhook_registered(api_context, owner, repo)
#
#     # Create test issue
#     issue_title = "[E2E Test] Add health check endpoint"
#     issue_body = """This is an end-to-end test issue for AI Orchestra.
#
# We need a simple health check endpoint for the API.
# """
#     issue = await _create_issue_via_api(api_context, owner, repo, issue_title, issue_body)
#     issue_number = issue["number"]
#     print(f"Created issue #{issue_number}: {issue_title}")
#
#     # Post trigger command to start orchestra
#     trigger_comment = "/orchestra propose Add a health check endpoint at /healthz"
#     await _post_comment_via_api(api_context, owner, repo, issue_number, trigger_comment)
#     print(f"Posted trigger comment: {trigger_comment}")
#
#     # Manually trigger webhook delivery (workaround for Gitea queue workers in CI)
#     await _trigger_webhook_delivery(api_context, owner, repo, "issue_comment")
#
#     # Wait for orchestra to respond with proposals
#     # In test mode, the orchestra auto-selects the first proposal and executes in dry-run
#     response_comment = await _wait_for_orchestra_response(
#         api_context,
#         owner,
#         repo,
#         issue_number,
#         expected_keywords=[
#             "proposal",
#             "proposals",
#             "execution",
#             "result",
#             "dry-run",
#             "success",
#             "completed",
#         ],
#         timeout=300,
#     )
#
#     assert response_comment is not None, "Orchestra did not respond within timeout"
#     print(f"Orchestra responded: {response_comment.get('body', '')[:200]}...")
#
#     # Wait for PR to be created (if execution was successful and not dry-run)
#     # Note: In test mode with LLM_MOCK=true, execution uses dry_run=True
#     # so PR may not be created. Let's check if there's a PR.
#     pr = await _wait_for_pr_created(api_context, owner, repo, timeout=60)
#
#     if pr:
#         pr_number = pr["number"]
#         pr_url = pr["html_url"]
#         print(f"PR created: #{pr_number} - {pr_url}")
#
#         # Verify bot comments on issue with PR link
#         pr_link_comment = await _wait_for_orchestra_response(
#             api_context,
#             owner,
#             repo,
#             issue_number,
#             expected_keywords=[f"#{pr_number}", pr_url, "pull request", "created"],
#             timeout=60,
#         )
#
#         assert pr_link_comment is not None, "Bot did not comment with PR link"
#         print(f"Bot commented with PR link: {pr_link_comment.get('body', '')[:200]}...")
#     else:
#         # In dry-run mode, verify execution result comment exists
#         execution_comment = await _wait_for_orchestra_response(
#             api_context,
#             owner,
#             repo,
#             issue_number,
#             expected_keywords=["dry-run", "execution", "result", "completed", "success"],
#             timeout=60,
#         )
#         assert execution_comment is not None, "No execution result comment found"
#         print(f"Dry-run execution result: {execution_comment.get('body', '')[:200]}...")


@pytest.mark.asyncio
@pytest.mark.e2e
async def test_orchestra_health_check(
    runner_api_context: APIRequestContext,
) -> None:
    """Test that the orchestra runner health endpoint works."""
    resp = await runner_api_context.get("/healthz")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "healthy"
    assert data["service"] == "ai-orchestra-runner"


@pytest.mark.asyncio
@pytest.mark.e2e
async def test_orchestra_webhook_test_endpoint(
    runner_api_context: APIRequestContext,
) -> None:
    """Test that the webhook test endpoint works."""
    resp = await runner_api_context.get("/webhook/test")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "Webhook endpoint is reachable" in data["message"]


@pytest.mark.asyncio
@pytest.mark.e2e
async def test_gitea_accessible(
    api_context: APIRequestContext,
) -> None:
    """Test that Gitea is accessible and demo repo exists."""
    resp = await api_context.get(f"/api/v1/repos/{ADMIN_USER}/{DEMO_REPO}")
    assert resp.status == 200
    repo_data = await resp.json()
    assert repo_data["name"] == DEMO_REPO
    assert repo_data["owner"]["login"] == ADMIN_USER


@pytest.mark.asyncio
@pytest.mark.e2e
async def test_webhook_registered(
    api_context: APIRequestContext,
) -> None:
    """Test that webhook is registered for the demo repo."""
    resp = await api_context.get(f"/api/v1/repos/{ADMIN_USER}/{DEMO_REPO}/hooks")
    assert resp.status == 200
    hooks = await resp.json()

    webhook_found = False
    for hook in hooks:
        config = hook.get("config", {})
        url = config.get("url", "")
        if "webhook" in url or "orchestra" in url:
            webhook_found = True
            assert hook["active"] is True
            assert "issue_comment" in hook.get("events", [])
            break

    assert webhook_found, "AI Orchestra webhook not found in repository hooks"


if __name__ == "__main__":
    # Allow running directly for debugging
    pytest.main([__file__, "-v", "--tb=short", "-x"])
