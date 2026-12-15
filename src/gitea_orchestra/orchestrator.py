"""Orchestrator for continuous issue monitoring and PR creation."""

import asyncio
import contextlib
import signal
from typing import cast

from gitea_orchestra.agent import GiteaOrchestraAgent  # type: ignore[import-untyped]  # local package missing py.typed
from gitea_orchestra.config import settings  # type: ignore[import-untyped]  # local package missing py.typed
from gitea_orchestra.mcp_client import GiteaMCPClient  # type: ignore[import-untyped]  # local package missing py.typed
from gitea_orchestra.models import AgentAction, Issue  # type: ignore[import-untyped]  # local package missing py.typed


class GiteaOrchestrator:
    """Main orchestrator that runs the agent loop."""

    def __init__(
        self,
        owner: str,
        repo: str,
        mcp_client: GiteaMCPClient | None = None,
    ) -> None:
        """Initialize the orchestrator.

        Args:
            owner: Repository owner.
            repo: Repository name.
            mcp_client: Optional MCP client (created if not provided).
        """
        self.owner = owner
        self.repo = repo
        self.mcp_client = mcp_client or GiteaMCPClient()
        self.agent: GiteaOrchestraAgent | None = None
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """Start the orchestrator loop."""
        self._running = True

        # Connect to MCP and create agent
        async with self.mcp_client.connect() as client:
            self.agent = GiteaOrchestraAgent(client)
            await self._run_loop()

    async def stop(self) -> None:
        """Stop the orchestrator loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run_loop(self) -> None:
        """Main polling loop."""
        while self._running:
            try:
                await self._poll_and_process()
            except Exception as e:
                # Add to agent state errors
                if self.agent:
                    self.agent.state.errors.append(str(e))

            # Wait before next poll
            await asyncio.sleep(settings.agent_poll_interval)

    async def _poll_and_process(self) -> None:
        """Poll for new issues and process them."""
        if not self.agent:
            return

        # List open issues
        result = await self.mcp_client.list_issues(
            owner=self.owner,
            repo=self.repo,
            state="open",
            limit=50,
        )

        if not result.success:
            return

        issues_data: list[dict[str, object]] = (
            (result.data or []) if isinstance(result.data, list) else []
        )
        issues = [self.mcp_client.parse_issue(issue_data) for issue_data in issues_data]

        for issue in issues:
            # Skip if already processed
            if self.agent.is_processed(issue.number):
                continue

            # Skip if it's a PR-related issue (already has PR)
            if any(
                "pr" in label.lower() or "pull request" in label.lower() for label in issue.labels
            ):
                continue

            try:
                # Process the issue with the agent
                actions = await self.agent.process_issue(issue)

                # Execute actions
                for action in actions:
                    await self._execute_action(action, issue)

                # Mark as processed
                self.agent.mark_processed(issue.number)

            except Exception as e:
                self.agent.state.errors.append(f"Issue #{issue.number}: {e}")

    async def _execute_action(self, action: AgentAction, issue: Issue) -> None:
        """Execute an agent action."""
        action_type = action.type

        if action_type == "comment":
            # Agent wants to comment on the issue
            comment = str(action.payload.get("comment", ""))
            if comment and self.agent:
                await self.agent.comment_on_issue(issue, comment)

        elif action_type == "create_pr":
            # Agent wants to create a PR
            branch_name = str(action.payload.get("branch", ""))
            pr_title = str(action.payload.get("title", ""))
            pr_body = str(action.payload.get("body", ""))

            if branch_name and pr_title and self.agent:
                # Create branch name with prefix
                full_branch_name = f"{settings.agent_branch_prefix}{issue.number}-{branch_name}"

                result = await self.agent.create_proposal_pr(
                    issue=issue,
                    branch_name=full_branch_name,
                    pr_title=pr_title,
                    pr_body=pr_body,
                )

                if result.success:
                    self.agent.state.created_prs.append(
                        cast("int", result.data.get("number", 0)) if result.data else 0
                    )

        elif action_type == "close_issue":
            # Agent wants to close the issue
            # This would require additional MCP tool
            pass


async def run_orchestrator(owner: str, repo: str) -> None:
    """Run the orchestrator with graceful shutdown."""
    orchestrator = GiteaOrchestrator(owner, repo)

    # Set up signal handlers
    loop = asyncio.get_event_loop()
    _shutdown_task: asyncio.Task[None] | None = None

    def signal_handler() -> None:
        nonlocal _shutdown_task
        _shutdown_task = asyncio.create_task(orchestrator.stop())

    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, signal_handler)

    try:
        await orchestrator.start()
    except asyncio.CancelledError:
        pass
    finally:
        await orchestrator.stop()


if __name__ == "__main__":
    import sys

    MIN_ARGS = 3

    if len(sys.argv) < MIN_ARGS:
        sys.exit(1)

    owner = sys.argv[1]
    repo = sys.argv[2]

    asyncio.run(run_orchestrator(owner, repo))
