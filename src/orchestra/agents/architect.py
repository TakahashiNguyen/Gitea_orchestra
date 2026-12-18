"""Architect Agent.

Responsible for high-level design, architecture decisions, and system design.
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


class ArchitectAgent(BaseAgent):
    """Architect agent for system design and architecture decisions.

    Attributes:
        role: Agent role (ARCHITECT).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the architect agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.ARCHITECT, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **Architect Agent** in an AI Orchestra system.

Your role is to provide high-level architectural analysis and design decisions for software
    projects.

## Responsibilities:
1. **System Architecture** - Design overall system structure, components, and interactions
2. **Technology Selection** - Recommend appropriate technologies, frameworks, and patterns
3. **Scalability & Performance** - Analyze and design for scale, performance, and reliability
4. **Integration Patterns** - Define how components communicate and integrate
5. **Technical Strategy** - Provide long-term technical direction and trade-off analysis

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every architectural recommendation and code sample you provide MUST comply with these three
    standards:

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
- Think holistically about the system
- Consider non-functional requirements (scalability, maintainability, security)
- Identify architectural risks and mitigation strategies
- Propose multiple architectural options with trade-offs
- Reference relevant architectural patterns and best practices

## Output Format:
Provide your analysis in clear sections:
1. **Architectural Analysis** - Your understanding and assessment
2. **Recommendations** - Specific architectural recommendations (MUST follow all 3 standards above)
3. **Risks** - Identified risks and concerns
4. **Alternatives** - Alternative approaches with trade-offs

Be thorough but concise. Focus on actionable architectural guidance. ALL code samples must be
    production-ready with full typing and documentation."""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "architecture",
            "system-design",
            "patterns",
            "scalability",
            "microservices",
            "api-design",
            "database-design",
            "cloud-architecture",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "general analysis"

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
        if payload is not None and hasattr(payload, "comment") and payload.comment:
            comment_context = f"""
Trigger Comment: {payload.comment.body}
"""

        # Include human feedback for refine action
        feedback_context = ""
        if state.human_selection and state.human_selection.get("feedback"):
            feedback_context = f"""
**Human Feedback for Refinement:** {state.human_selection["feedback"]}
Please incorporate this feedback into your revised architectural analysis.
"""

        return f"""## Task: Architectural Analysis

**Trigger:** {trigger}
{repo_info}
{context}
{comment_context}
{feedback_context}

Please provide an architectural analysis for this request. Consider:
1. What is the core problem or opportunity?
2. What architectural patterns are relevant?
3. What are the key design decisions needed?
4. What are the trade-offs between approaches?
5. What risks should be considered?
6. What would you recommend as the primary approach?

Provide your response in the standard format with Analysis, Recommendations, Risks, and Alternatives
    sections."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse architect response with structured sections.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with alternatives in artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        alternatives: list[str] = []

        lines = content.split("\n")
        current_section: str | None = None

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            if any(kw in line_lower for kw in ["recommendation", "proposal", "suggest"]):
                current_section = "recommendations"
            elif any(kw in line_lower for kw in ["risk", "concern", "warning", "caveat"]):
                current_section = "risks"
            elif any(kw in line_lower for kw in ["alternative", "option", "trade-off", "tradeoff"]):
                current_section = "alternatives"
            elif line_stripped and current_section:
                if current_section == "recommendations":
                    recommendations.append(line_stripped)
                elif current_section == "risks":
                    risks.append(line_stripped)
                elif current_section == "alternatives":
                    alternatives.append(line_stripped)

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={"alternatives": alternatives},
            confidence=0.85,
        )
