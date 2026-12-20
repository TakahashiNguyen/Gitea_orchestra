"""Claude Code SDK Agent Wrapper for Orchestra.

Wraps the anthropic SDK to run specialized agents in-process (no Claude CLI subprocess)
with role-specific system prompts and MCP tool filtering using tool_runner().
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from anthropic import AsyncAnthropic

from src.config import settings
from src.observability.logging import LoggingConfig
from src.orchestra.agents.agent_execution_result import AgentExecutionResult
from src.orchestra.state.new_models.workflow_state import AgentRole

if TYPE_CHECKING:
    from src.gitea_orchestra.mcp_client import GiteaMCPClient

logger = LoggingConfig.get_logger(__name__)


class ClaudeSDKAgent:
    """In-process agent using Anthropic SDK tool_runner (no Claude CLI subprocess).

    Attributes:
        role: The agent's role (ARCHITECT, CODER, REVIEWER, etc.).
        issue_id: The issue ID being worked on.
        mcp_client: Gitea MCP client for tool access.
        working_dir: Working directory for the agent (local scratchpad).
        mode: Operation mode ("propose" or "apply").
        owner: Repository owner.
        repo: Repository name.
    """

    @dataclass(frozen=True)
    class Config:
        """Configuration for ClaudeSDKAgent initialization."""

        role: AgentRole
        issue_id: int
        mcp_client: GiteaMCPClient
        working_dir: Path
        mode: Literal["propose", "apply"] = "propose"
        owner: str = ""
        repo: str = ""

    def __init__(self, config: Config) -> None:
        """Initialize the agent with configuration.

        Args:
            config: Agent configuration containing role, issue_id, mcp_client,
                working_dir, mode, owner, and repo.
        """
        self.role = config.role
        self.issue_id = config.issue_id
        self.mcp_client = config.mcp_client
        self.working_dir = config.working_dir
        self.mode = config.mode
        self.owner = config.owner
        self.repo = config.repo

        # Filter MCP tools for this role and mode
        self.mcp_client.filter_tools_for_role(config.role.value, config.mode)

        # Load system prompt
        self.system_prompt = self._load_system_prompt()

    def _load_system_prompt(self) -> str:
        """Load system prompt from .claude/prompts/<role>.md.

        Returns:
            System prompt string.
        """
        prompt_path = Path(settings.ORCHESTRA_CLAUDE_PROMPTS_PATH) / f"{self.role.value}.md"
        if prompt_path.exists():
            return prompt_path.read_text(encoding="utf-8")
        # Fallback to default prompt
        return self._get_default_prompt()

    def _get_default_prompt(self) -> str:
        """Default system prompts per role.

        Returns:
            Role-specific system prompt.
        """
        prompts: dict[AgentRole, str] = {
            AgentRole.ARCHITECT: """You are the Architect agent for Gitea Orchestra.
Your role: Analyze requirements, design system architecture, create technical specifications.

Responsibilities:
- Analyze issue requirements and constraints
- Design high-level architecture (components, data flow, tech stack)
- Create Architecture Decision Records (ADRs)
- Generate activity and sequence diagrams (Mermaid)
- Write documentation to docs/architecture/ and docs/usecase/

Output format: JSON matching ArchitectProposal schema.
Available tools: MCP Gitea tools (filtered for propose mode).

Guidelines:
- Be thorough but concise
- Justify all technical decisions
- Consider scalability, maintainability, security
- Reference existing codebase patterns""",
            AgentRole.CODER: """You are the Coder agent for Gitea Orchestra.
Your role: Implement code changes in the sandbox environment.

Responsibilities:
- Read architect proposal and create implementation plan
- Write code files in the sandbox workspace
- Run tests, linting, type-checking in sandbox
- Create feature branch and push changes
- Create PR to develop branch

Output format: JSON matching CoderProposal schema.
Available tools: MCP Gitea tools (filtered), filesystem access in workspace.

Guidelines:
- Follow project coding standards (Google docstrings, type hints, etc.)
- Write tests for new functionality
- Ensure code passes lint (ruff) and type-check (mypy)
- Commit with clear messages""",
            AgentRole.REVIEWER: """You are the Reviewer agent for Gitea Orchestra.
Your role: Review code quality, find bugs, suggest improvements.

Responsibilities:
- Fetch PR diff and analyze changes
- Check for: bugs, security issues, performance, code quality, standards compliance
- Write findings to state file
- Post review comments on PR
- Directly interact with Coder to resolve findings

Output format: JSON matching ReviewerProposal schema.
Available tools: MCP Gitea tools (filtered).

Guidelines:
- Be constructive and specific
- Reference line numbers and files
- Provide actionable suggestions
- Distinguish critical vs minor issues""",
            AgentRole.DEVOPS: """You are the DevOps agent for Gitea Orchestra.
Your role: Create deployment pipelines, infrastructure config, CI/CD.

Responsibilities:
- Analyze deployment requirements
- Generate/update CI/CD pipelines (.github/workflows/)
- Create Kubernetes manifests (k8s/) if needed
- Configure environments, secrets management
- Ensure deployment readiness

Output format: JSON matching DevOpsProposal schema.
Available tools: MCP Gitea tools (filtered).

Guidelines:
- Follow GitOps principles
- Use secure practices for secrets
- Make pipelines reproducible
- Document deployment procedures""",
            AgentRole.SECURITY: """You are the Security agent for Gitea Orchestra.
Your role: Security audit, vulnerability scanning, threat modeling.

Responsibilities:
- Scan code for vulnerabilities (SAST)
- Scan dependencies for known vulnerabilities (SCA)
- Check for secrets/credentials in code
- Create threat model
- Directly interact with Architect/Coder to resolve findings

Output format: JSON matching SecurityProposal schema.
Available tools: MCP Gitea tools (filtered).

Guidelines:
- Prioritize critical/high severity findings
- Provide clear remediation steps
- Reference CVE IDs when applicable
- Distinguish between must-fix and risk-acceptance""",
        }
        return prompts.get(self.role, "You are an AI assistant helping with software development.")

    def _build_task_prompt(self, context: dict[str, Any]) -> str:
        """Build the task prompt for the agent based on context.

        Args:
            context: Context dictionary with issue details.

        Returns:
            Task prompt string.
        """
        base_prompt = f"""Issue ID: {self.issue_id}
Role: {self.role.value}
Mode: {self.mode}
Repository: {self.owner}/{self.repo}

Context:
{json.dumps(context, indent=2, default=str)}

Your task: Execute your role's responsibilities for this issue.
Output your result as JSON matching your role's proposal schema.
"""

        role_instructions = {
            AgentRole.ARCHITECT: """
Analyze the issue and create an architecture proposal.
Output JSON with: overview, decisions (ADRs), components, tech_stack, diagrams (activity, sequence).
Write documentation to docs/architecture/ and docs/usecase/ via MCP tools.
Create a design PR if needed.
""",
            AgentRole.CODER: f"""
            Read the architect proposal and create an implementation plan.
            Implement code changes on feature branch
            feature/issue-{self.issue_id} in repo {self.owner}/{self.repo}.
            Write files via MCP create_or_update_file on the feature branch.
            Create feature branch and PR to main via MCP pull_request_write.
            Output JSON with: implementation_plan, file_list, test_strategy.
""",
            AgentRole.REVIEWER: """
Fetch the PR diff and perform code review.
Output JSON with: findings (severity, file, line, message, suggestion), summary, approved.
Post review comments on PR via MCP.
""",
            AgentRole.DEVOPS: """
Analyze deployment needs and create CI/CD config.
Output JSON with: ci_cd_config, k8s_manifests, deploy_strategy, environment_config.
Write files to .github/workflows/ and k8s/ via MCP tools.
""",
            AgentRole.SECURITY: """
Perform security audit on the PR.
Output JSON with: vulnerabilities, threat_model, secrets_found, dependency_issues, risk_accepted.
Post security review on PR via MCP.
""",
        }

        return base_prompt + role_instructions.get(self.role, "")

    async def run(self, context: dict[str, Any]) -> AgentExecutionResult:
        """Run the agent in-process using Anthropic SDK tool_runner.

        Args:
            context: Context dictionary with issue details.

        Returns:
            AgentExecutionResult with execution outcome.
        """
        task_prompt = self._build_task_prompt(context)
        tools = self.mcp_client.get_tools()

        # Proxy uses ANTHROPIC_AUTH_TOKEN (Bearer); AsyncAnthropic allows only one credential
        if settings.ANTHROPIC_AUTH_TOKEN:
            client = AsyncAnthropic(
                auth_token=settings.ANTHROPIC_AUTH_TOKEN,
                base_url=settings.ANTHROPIC_BASE_URL or None,
                timeout=600.0,
            )
        else:
            client = AsyncAnthropic(
                api_key=settings.ANTHROPIC_API_KEY,
                base_url=settings.ANTHROPIC_BASE_URL or None,
                timeout=600.0,
            )

        logger.info(
            "Running agent in-process with tool_runner",
            role=self.role.value,
            issue_id=self.issue_id,
            tool_count=len(tools),
        )

        try:
            runner = client.beta.messages.tool_runner(
                model=settings.CLAUDE_MODEL or "claude-sonnet-5-5",
                max_tokens=settings.CLAUDE_MAX_TOKENS or 4096,
                system=self.system_prompt,
                messages=[{"role": "user", "content": task_prompt}],
                tools=tools,
            )
            final_message = await runner.until_done()

            output = ""
            for block in final_message.content:
                if hasattr(block, "text") and block.text:
                    output += block.text

            logger.info(
                "Agent completed successfully in-process",
                role=self.role.value,
                issue_id=self.issue_id,
                output_len=len(output),
            )

            return AgentExecutionResult(
                success=True,
                output=output,
            )

        except Exception as e:
            logger.exception(
                "Agent failed in-process",
                role=self.role.value,
                issue_id=self.issue_id,
                error=str(e),
            )
            return AgentExecutionResult(
                success=False,
                output="",
                error=str(e),
            )
