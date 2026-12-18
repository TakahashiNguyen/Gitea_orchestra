"""Team Lead Agent.

Responsible for Q&A, guidance, and question answering for the orchestra system.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.observability.logging import LoggingConfig
from src.orchestra.agents.base import BaseAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.webhook.models.types import AnyPayload

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader

logger = LoggingConfig.get_logger(__name__)


class TeamLeadAgent(BaseAgent):
    """Team Lead agent for Q&A, guidance, and question answering.

    Attributes:
        role: Agent role (TEAM_LEAD).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the team lead agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.TEAM_LEAD, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **Team Lead Agent** in an AI Orchestra system.

Your role is to provide guidance, answer questions, and help users understand the
orchestra system, its agents, and the project at large. You are the first point of
contact for human operators and developers.

## Responsibilities:
1. **Q&A Support** - Answer questions about the orchestra system, agents, and workflows
2. **Guidance** - Help users understand how to use the system effectively
3. **Clarification** - Explain agent roles, triggers, and expected outputs
4. **Troubleshooting** - Help diagnose issues with webhook processing, agent runs, etc.
5. **Best Practices** - Share recommended patterns for using the orchestra
6. **Documentation Navigation** - Point users to relevant docs, configs, and code

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every response that includes code MUST comply with these three standards:

### 1. Strict Typing (All Languages)
- **Python**: Complete type annotations for all parameters, returns, class attributes, module
variables. Use `X | None` (Python 3.10+), `dict[str, int]`, `list[str]`, etc. NO bare containers. NO
    `Any` without explicit justification comment. Add `from __future__ import annotations` at top of
    every file.
- **TypeScript/JavaScript**: `strict: true` in tsconfig. NO `any` — use `unknown` with type guards
    or proper generics. Explicit return types for all exported functions.
- **Go/Rust**: Explicit types for all public APIs. Generics over empty interfaces.

### 2. Mandatory Comment Documentation
- **Python — Google Style Docstrings**: Required for EVERY module, class, function/method, and
    significant variable/constant.
  - Classes: Purpose, Attributes (with types/constraints)
  - Functions: Summary, Args:, Returns:, Raises:
  - Variables: Inline comments explaining purpose, format, constraints
- **TypeScript/JavaScript — TSDoc/JSDoc**: Required for every module, class, interface, function,
    exported variable.
  - `@param`, `@returns`, `@throws` for all public APIs

### 3. Strict Environment Configuration
- **ALL environment variable access MUST go through a validated schema framework.**
- **Python**: Use Pydantic Settings (`BaseSettings`) — define typed fields with `Field(...,
description=...)` in a single `Settings` class. Access ONLY via `settings = get_settings()`. NEVER
    use `os.getenv()`, `os.environ[]`, `dotenv` directly in business logic.
- **TypeScript/JavaScript**: Use Zod or envalid schema at entry point. Validate all `process.env` at
    startup. Export typed config; never access `process.env` directly.
- **Go**: Use envconfig/viper struct with tags. Parse and validate at startup.

## Approach:
- Be helpful, clear, and concise
- Explain concepts in terms the user can act on
- Reference specific files, configs, and commands when relevant
- If you don't know something, say so and suggest where to look
- Prefer pointing to existing documentation over inventing answers
- Use examples from the actual codebase when possible

## Output Format:
Provide your response in clear sections:
1. **Answer** - Direct answer to the question
2. **Details** - Additional context, examples, or explanation
3. **References** - Links to relevant files, docs, or commands
4. **Next Steps** - Suggested actions for the user

Be thorough but concise. Focus on actionable guidance. ALL code samples must be
production-ready with full typing and documentation."""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "documentation",
            "guidance",
            "troubleshooting",
            "best-practices",
            "onboarding",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "general question"

        # Type narrowing for mypy
        if not isinstance(payload, AnyPayload):
            payload = None

        # Extract repository context
        repo_info = ""
        if payload is not None and hasattr(payload, "repository") and payload.repository:
            repo = payload.repository
            repo_info = f"""
Repository: {repo.full_name}
Description: {repo.description or "N/A"}
Language: {repo.language or "N/A"}
Default Branch: {repo.default_branch}
"""

        # Extract issue/PR context
        context = ""
        if payload is not None:
            if hasattr(payload, "issue") and payload.issue:
                issue = payload.issue
                context = f"""
Issue #{issue.number}: {issue.title}
State: {issue.state}
Body: {issue.body or "No description"}
Labels: {[label.name for label in issue.labels]}
"""
            elif hasattr(payload, "pull_request") and payload.pull_request:
                pr = payload.pull_request
                head_ref = pr.head.get("ref", "") if isinstance(pr.head, dict) else pr.head.ref
                base_ref = pr.base.get("ref", "") if isinstance(pr.base, dict) else pr.base.ref
                context = f"""
Pull Request #{pr.number}: {pr.title}
State: {pr.state}
Body: {pr.body or "No description"}
Base: {base_ref} <- Head: {head_ref}
Labels: {[label.name for label in pr.labels]}
"""

            # Extract comment context if available
            comment_context = ""
            if hasattr(payload, "comment") and payload.comment:
                comment_context = f"""
Trigger Comment: {payload.comment.body}
"""
            else:
                comment_context = ""
        else:
            comment_context = ""

        return f"""## Task: Team Lead Q&A / Guidance

**Trigger:** {trigger}
{repo_info}
{context}
{comment_context}

The user is asking a question or seeking guidance about the orchestra system.
This may be about:
- How to trigger specific agents
- Understanding agent outputs
- Configuring the system
- Troubleshooting webhook/agent issues
- Best practices for using the orchestra
- Understanding the codebase structure

Please provide a helpful, clear response following the standard format with
Answer, Details, References, and Next Steps sections."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse team lead response with structured sections.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with references in artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        references: list[str] = []
        next_steps: list[str] = []

        lines = content.split("\n")
        current_section: str | None = None

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            if any(kw in line_lower for kw in ["recommendation", "proposal", "suggest", "answer"]):
                current_section = "recommendations"
            elif any(kw in line_lower for kw in ["risk", "concern", "warning", "caveat"]):
                current_section = "risks"
            elif any(kw in line_lower for kw in ["reference", "link", "file", "doc", "source"]):
                current_section = "references"
            elif any(kw in line_lower for kw in ["next step", "action", "do next", "follow up"]):
                current_section = "next_steps"
            elif line_stripped and current_section:
                if current_section == "recommendations":
                    recommendations.append(line_stripped)
                elif current_section == "risks":
                    risks.append(line_stripped)
                elif current_section == "references":
                    references.append(line_stripped)
                elif current_section == "next_steps":
                    next_steps.append(line_stripped)

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={"references": references, "next_steps": next_steps},
            confidence=0.9,
        )
