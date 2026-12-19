#!/usr/bin/env python3
"""End-to-end test script for Gitea Orchestra timer application creation.

This script automates the complete flow:
1. Creates a Gitea issue requesting a timer application
2. Triggers the orchestra pipeline via /orchestra comment
3. Waits for all 5 agents to complete and proposals to be generated
4. Sends /choose 1 to select the first proposal
5. Waits for sandbox execution to complete
6. Verifies the timer application files (index.html, script.js, style.css) are created and pushed
"""

import argparse
import asyncio
import base64
import logging
import os
import sys
import time
import traceback
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin

import httpx
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# Static default ports; override via CLI flags --gitea-port / --runner-port
DEFAULT_GITEA_PORT = 32950
DEFAULT_RUNNER_PORT = 32975
# HTTP status code for a successful health check
HTTP_OK = 200


@dataclass
class Config:
    """Configuration loaded from environment."""

    gitea_url: str
    gitea_token: str
    gitea_owner: str
    gitea_repo: str
    runner_webhook_url: str
    runner_health_url: str
    timeout_seconds: int = 900  # 15 minutes for full pipeline
    poll_interval: int = 10


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI params; static ports default to the standard values."""
    parser = argparse.ArgumentParser(description="Run the timer-application e2e flow")
    parser.add_argument(
        "--gitea-port",
        type=int,
        default=int(os.getenv("GITEA_HTTP_PORT", DEFAULT_GITEA_PORT)),
        help="Gitea HTTP host port (static, default 32950)",
    )
    parser.add_argument(
        "--runner-port",
        type=int,
        default=int(os.getenv("RUNNER_PORT", DEFAULT_RUNNER_PORT)),
        help="Runner HTTP host port (static, default 32975)",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=900,
        help="Per-phase timeout for pipeline waits (default 900s)",
    )
    return parser.parse_args(argv)


def load_config(args: argparse.Namespace) -> Config:
    """Load configuration from CLI args with environment fallbacks."""
    gitea_url = f"http://localhost:{args.gitea_port}"
    runner_port = args.runner_port
    return Config(
        gitea_url=gitea_url,
        gitea_token=os.getenv("GITEA_RUNNER_TOKEN", ""),
        gitea_owner=os.getenv("GITEA_OWNER", "gitea_admin"),
        gitea_repo=os.getenv("GITEA_REPO", "ai-orchestra-demo"),
        runner_webhook_url=f"http://localhost:{runner_port}/webhook",
        runner_health_url=f"http://localhost:{runner_port}/healthz",
        timeout_seconds=args.timeout_seconds,
    )


class GiteaClient:
    """Client for interacting with Gitea API."""

    def __init__(self, config: Config) -> None:
        """Store config and create the HTTP client."""
        self.config = config
        self.headers = {
            "Authorization": f"token {config.gitea_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self.client = httpx.AsyncClient(timeout=30.0, headers=self.headers)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self.client.aclose()

    async def create_issue(self, title: str, body: str) -> dict[str, Any]:
        """Create a new issue."""
        url = urljoin(
            self.config.gitea_url,
            f"/api/v1/repos/{self.config.gitea_owner}/{self.config.gitea_repo}/issues",
        )
        response = await self.client.post(url, json={"title": title, "body": body})
        response.raise_for_status()
        logger.info(f"Created issue: #{response.json()['number']}")
        return response.json()

    async def comment_on_issue(self, issue_number: int, body: str) -> dict[str, Any]:
        """Add a comment to an issue."""
        url = urljoin(
            self.config.gitea_url,
            f"/api/v1/repos/{self.config.gitea_owner}/{self.config.gitea_repo}/issues/{issue_number}/comments",
        )
        response = await self.client.post(url, json={"body": body})
        response.raise_for_status()
        logger.info(f"Commented on issue #{issue_number}: {body[:50]}...")
        return response.json()

    async def get_issue_comments(self, issue_number: int) -> list[dict[str, Any]]:
        """Get all comments on an issue."""
        url = urljoin(
            self.config.gitea_url,
            f"/api/v1/repos/{self.config.gitea_owner}/{self.config.gitea_repo}/issues/{issue_number}/comments",
        )
        response = await self.client.get(url)
        response.raise_for_status()
        return response.json()

    async def get_file_content(self, file_path: str, ref: str = "main") -> str:
        """Get file content from repository."""
        url = urljoin(
            self.config.gitea_url,
            f"/api/v1/repos/{self.config.gitea_owner}/{self.config.gitea_repo}/contents/{file_path}?ref={ref}",
        )
        response = await self.client.get(url)
        response.raise_for_status()
        data = response.json()
        content = base64.b64decode(data["content"]).decode("utf-8")
        return content

    async def list_open_pulls(self) -> list[dict[str, Any]]:
        """List open pull requests in the repository."""
        url = urljoin(
            self.config.gitea_url,
            f"/api/v1/repos/{self.config.gitea_owner}/{self.config.gitea_repo}/pulls",
        )
        response = await self.client.get(url, params={"state": "open"})
        response.raise_for_status()
        return response.json()


class RunnerClient:
    """Client for interacting with the AI Orchestra Runner."""

    def __init__(self, config: Config) -> None:
        """Store config and create the HTTP client."""
        self.config = config
        self.client = httpx.AsyncClient(timeout=30.0)

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self.client.aclose()

    async def health_check(self) -> bool:
        """Check if runner is healthy."""
        try:
            response = await self.client.get(self.config.runner_health_url)
        except Exception:
            return False
        else:
            return response.status_code == HTTP_OK

    async def wait_for_health(self, timeout: int = 60) -> None:
        """Wait for runner to become healthy."""
        start = time.time()
        while time.time() - start < timeout:
            if await self.health_check():
                logger.info("Runner is healthy")
                return
            await asyncio.sleep(2)
        raise TimeoutError


class E2ETest:
    """End-to-end test for web application creation."""

    def __init__(self, config: Config) -> None:
        """Store config and create API clients."""
        self.config = config
        self.gitea = GiteaClient(config)
        self.runner = RunnerClient(config)
        self.issue_number: int | None = None

    async def run(self) -> bool:
        """Run the complete e2e test."""
        logger.info("=" * 60)
        logger.info("Starting E2E test: Web Application Creation")
        logger.info("=" * 60)

        try:
            # Step 1: Verify runner is healthy
            logger.info("Step 1: Checking runner health...")
            await self.runner.wait_for_health()

            # Step 2: Create issue requesting test application
            logger.info("Step 2: Creating issue for test application...")
            self.issue_number = await self._create_test_issue()

            # Step 3: Trigger orchestra pipeline
            logger.info("Step 3: Triggering orchestra pipeline...")
            await self._trigger_orchestra()

            # Step 4: Wait for proposals to be generated
            logger.info("Step 4: Waiting for proposals...")
            await self._wait_for_proposals()

            # Step 5: Send /choose 1
            logger.info("Step 5: Selecting proposal 1...")
            await self._choose_proposal(1)

            # Only consider comments posted after the /choose command, so we
            # wait for the real execution result (not a stale dry-run result
            # produced by the auto-select before /choose was sent).
            comments_after_choose = await self.gitea.get_issue_comments(self.issue_number)

            # Step 6: Wait for sandbox execution to complete
            logger.info("Step 6: Waiting for sandbox execution...")
            await self._wait_for_execution_result(last_comment_count=len(comments_after_choose))

            # Step 7: Verify files were created and pushed
            logger.info("Step 7: Verifying timer application files...")
            await self._verify_files()

            logger.info("=" * 60)
            logger.info("E2E TEST PASSED!")
            logger.info("=" * 60)
        except Exception:
            logger.exception("E2E TEST FAILED")
            traceback.print_exc()
            return False
        else:
            return True
        finally:
            await self.gitea.close()
            await self.runner.close()

    async def _create_test_issue(self) -> int:
        """Create issue requesting a test application."""
        title = "Build a simple web application"
        body = """Please create a simple web application with the following requirements:

- Clean, modern UI with vanilla HTML/CSS/JS
- Interactive functionality (buttons, forms, or dynamic content)
- Single file structure: index.html, script.js, style.css
- Must be functional and not just stubs

This is a test of the AI Orchestra pipeline."""

        issue = await self.gitea.create_issue(title, body)
        return issue["number"]

    async def _trigger_orchestra(self) -> None:
        """Trigger the orchestra pipeline via comment."""
        await self.gitea.comment_on_issue(
            self.issue_number, "/orchestra architect design and implement a web application"
        )

    async def _wait_for_proposals(self) -> dict[str, Any]:
        """Wait for proposals comment to appear."""
        start = time.time()
        last_comment_count = 0

        while time.time() - start < self.config.timeout_seconds:
            comments = await self.gitea.get_issue_comments(self.issue_number)

            # Check for new comments
            if len(comments) > last_comment_count:
                for comment in comments[last_comment_count:]:
                    body = comment.get("body", "")
                    if "Solution Proposals" in body and "AI Orchestra" in body:
                        logger.info(f"Found proposals comment (ID: {comment['id']})")
                        return comment
                last_comment_count = len(comments)

            await asyncio.sleep(self.config.poll_interval)

        raise TimeoutError

    async def _choose_proposal(self, proposal_number: int) -> None:
        """Send /choose command."""
        await self.gitea.comment_on_issue(self.issue_number, f"/choose {proposal_number}")

    async def _wait_for_execution_result(self, last_comment_count: int = 0) -> dict[str, Any]:
        """Wait for execution result comment."""
        start = time.time()

        while time.time() - start < self.config.timeout_seconds:
            comments = await self.gitea.get_issue_comments(self.issue_number)

            if len(comments) > last_comment_count:
                for comment in comments[last_comment_count:]:
                    body = comment.get("body", "")
                    if "Execution Result" in body and "AI Orchestra" in body:
                        logger.info(f"Found execution result comment (ID: {comment['id']})")
                        # Check if success
                        if "Success" in body or "✅" in body or "success" in body.lower():
                            logger.info("Execution completed successfully!")
                            return comment
                        else:
                            logger.warning(f"Execution may have failed: {body[:200]}")
                            return comment
                last_comment_count = len(comments)

            await asyncio.sleep(self.config.poll_interval)

        raise TimeoutError

    async def _verify_files(self) -> None:
        """Verify application files exist and have reasonable content on the PR branch.

        Note: Exact implementation varies by LLM proposal. We verify
        structural markers and minimum sizes to ensure files aren't stubs.
        """
        required_files: dict[str, dict[str, Any]] = {
            "index.html": {
                "min_size": 500,
                # HTML references an external script or contains an inline one
                "required_any": [".js", "<script"],
            },
            "script.js": {
                "min_size": 500,
                # Has JS code structure (any one of these tokens)
                "required_any": ["function", "const", "let", "var"],
            },
            "style.css": {
                "min_size": 300,
                "required": [".", "{", "}"],  # Has CSS rules structure
            },
        }

        # Find the latest PR from orchestra (head ref starts with "ai-orchestra/")
        prs = await self.gitea.list_open_pulls()
        orchestra_pr = None
        for pr in prs:
            head_ref = pr.get("head", {}).get("ref", "")
            if head_ref.startswith("ai-orchestra/"):
                orchestra_pr = pr
                break

        if not orchestra_pr:
            raise AssertionError("No AI Orchestra PR found to verify files on")

        pr_ref = orchestra_pr["head"]["ref"]
        logger.info(f"Verifying files on PR branch: {pr_ref}")

        for file_path, spec in required_files.items():
            try:
                content = await self.gitea.get_file_content(file_path, ref=pr_ref)
                size = len(content)
                logger.info(f"✓ {file_path} exists ({size} bytes)")

                if size < spec["min_size"]:
                    msg = (
                        f"{file_path} too small ({size} < {spec['min_size']} bytes) — likely a stub"
                    )
                    logger.error(msg)
                    raise AssertionError(msg)

                # LLM output can inject arbitrary whitespace inside tokens,
                # so match against whitespace-stripped content.
                normalized = "".join(content.split())
                required_any: list[str] | None = spec.get("required_any")
                if required_any is not None:
                    # Any one token proves the structure exists.
                    found = [s for s in required_any if "".join(s.split()) in normalized]
                    if not found:
                        msg = f"Missing expected content in {file_path}: {required_any}"
                        logger.error(msg)
                        raise AssertionError(msg)
                else:
                    missing = [
                        s for s in spec.get("required", []) if "".join(s.split()) not in normalized
                    ]
                    if missing:
                        msg = f"Missing expected content in {file_path}: {missing}"
                        logger.error(msg)
                        raise AssertionError(msg)

                logger.info(f"  ✓ All required content found in {file_path}")

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:  # noqa: PLR2004  # Gitea returns 404 for missing file
                    msg = f"File not found on {pr_ref}: {file_path}"
                    raise AssertionError(msg) from e
                raise


async def main() -> int:
    """Main entry point."""
    config = load_config(parse_args())

    if not config.gitea_token:
        logger.error("GITEA_RUNNER_TOKEN not set in environment")
        return 1

    test = E2ETest(config)
    success = await test.run()
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
