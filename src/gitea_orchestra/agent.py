"""AI Agent core using Claude SDK with MCP tools."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from anthropic import AsyncAnthropic
from anthropic.types.beta import BetaUserMessageParam

from src.gitea_orchestra.config import settings
from src.gitea_orchestra.mcp_params import CreatePullRequestParams
from src.gitea_orchestra.models import AgentAction, AgentState, Issue, MCPToolResult

if TYPE_CHECKING:
    from src.gitea_orchestra.mcp_client import GiteaMCPClient


class GiteaOrchestraAgent:
    """AI Agent that monitors Gitea issues and creates PR proposals."""

    def __init__(self, mcp_client: GiteaMCPClient) -> None:
        """Initialize the agent with an MCP client.

        Args:
            mcp_client: Connected GiteaMCPClient instance.
        """
        self.mcp_client = mcp_client
        self.anthropic = AsyncAnthropic(api_key=settings.anthropic_api_key)
        self.state = AgentState()
        self._system_prompt = self._build_system_prompt()

    def _build_system_prompt(self) -> str:
        """Build the system prompt for the agent."""
        return f"""You are an AI assistant that helps manage a Gitea repository by:
1. Monitoring issues for requests that need code changes
2. Analyzing issues and proposing solutions
3. Creating pull requests with changes on separate branches
4. Communicating with users through issue comments

Your available tools let you:
- Read issues and pull requests
- Create comments on issues
- Create new branches and pull requests
- List repository contents

Guidelines:
- Always create a new branch for each proposal (prefix: {settings.agent_branch_prefix})
- Make focused, minimal changes that address the issue
- Explain your reasoning in PR descriptions and issue comments
- Ask for clarification if the issue is ambiguous
- Never push directly to main/master branch

When you create a PR:
1. Create a branch with a descriptive name
2. Make the necessary changes
3. Create a PR with a clear description of what was changed and why
4. Link the PR in the original issue comment

Branch naming: {settings.agent_branch_prefix}<issue-number>-<short-description>
Example: {settings.agent_branch_prefix}42-fix-login-bug"""

    async def process_issue(self, issue: Issue) -> list[AgentAction]:
        """Process an issue and determine actions to take."""
        # Add issue context to conversation
        messages: list[BetaUserMessageParam] = [
            BetaUserMessageParam(
                role="user",
                content=f"""Issue #{issue.number}: {issue.title}

Repository: {issue.repository}
Author: {issue.author}
State: {issue.state.value}
Labels: {", ".join(issue.labels) if issue.labels else "none"}

Description:
{issue.body or "No description provided"}

Please analyze this issue and determine what action to take. You can:
1. Ask for clarification (comment on issue)
2. Create a PR with a fix (create branch + PR)
3. Close the issue if it's invalid/duplicate
4. Provide guidance without code changes

Respond with your analysis and proposed action.""",
            )
        ]

        # Run the agent with tool_runner
        tools = self.mcp_client.get_tools()

        runner = self.anthropic.beta.messages.tool_runner(
            model=settings.claude_model,
            max_tokens=settings.claude_max_tokens,
            system=self._system_prompt,
            messages=messages,
            tools=tools,
        )

        actions: list[AgentAction] = []

        async for message in runner:
            # Process tool calls and results
            if hasattr(message, "tool_calls"):
                for tool_call in message.tool_calls:
                    action = await self._handle_tool_call(tool_call, issue)
                    if action:
                        actions.append(action)

        return actions

    async def _handle_tool_call(self, tool_call: object, _issue: Issue) -> AgentAction | None:
        """Handle a tool call from the agent.

        Args:
            tool_call: Tool call object from Claude agent.
            _issue: Current issue being processed (unused here).

        Returns:
            AgentAction representing the tool call.
        """
        # This is called during tool_runner execution
        # The tool_runner handles the actual execution
        # We just track what was done
        name = getattr(tool_call, "name", "unknown")
        arguments = getattr(tool_call, "arguments", {})

        return AgentAction(
            type="tool_call",
            payload={"tool": str(name), "arguments": arguments},
            reasoning=f"Agent invoked {name}",
        )

    async def create_proposal_pr(
        self,
        issue: Issue,
        branch_name: str,
        pr_title: str,
        pr_body: str,
        base_branch: str = "main",
    ) -> MCPToolResult:
        """Create a PR with the proposed changes."""
        # First create the branch (via draft PR or direct branch creation)
        # Then create the actual PR
        owner, repo = self._parse_repository(issue.repository)

        params = CreatePullRequestParams(
            owner=owner,
            repo=repo,
            title=pr_title,
            body=pr_body,
            head=branch_name,
            base=base_branch,
            draft=False,
        )
        result = await self.mcp_client.create_pull_request(params)
        return result

    async def comment_on_issue(self, issue: Issue, comment: str) -> MCPToolResult:
        """Add a comment to an issue."""
        owner, repo = self._parse_repository(issue.repository)

        return await self.mcp_client.comment_issue(
            owner=owner,
            repo=repo,
            number=issue.number,
            body=comment,
        )

    def _parse_repository(self, repository: str) -> tuple[str, str]:
        """Parse repository string into (owner, repo).

        Gitea provides repository as 'owner/name' (full_name).
        Raises ValueError if the format is invalid.
        """
        if not repository or "/" not in repository:
            msg = "Invalid repository format: '{repository}', expected 'owner/name'"
            raise ValueError(msg.format(repository=repository))

        parts = repository.split("/", 1)
        if not parts[0] or not parts[1]:
            msg = "Invalid repository format: '{repository}', owner and repo must be non-empty"
            raise ValueError(msg.format(repository=repository))

        return parts[0], parts[1]

    def mark_processed(self, issue_number: int) -> None:
        """Mark an issue as processed."""
        self.state.processed_issues.add(issue_number)
        self.state.last_poll = datetime.now()

    def is_processed(self, issue_number: int) -> bool:
        """Check if an issue was already processed."""
        return issue_number in self.state.processed_issues
