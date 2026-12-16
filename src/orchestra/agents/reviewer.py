"""Reviewer Agent.

Responsible for code review, quality assessment, and best practices validation.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.observability.logging import get_logger
from src.orchestra.agents.base import BaseAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader

logger = get_logger(__name__)


class ReviewerAgent(BaseAgent):
    """Reviewer agent for code review and quality assessment.

    Attributes:
        role: Agent role (REVIEWER).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the reviewer agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.REVIEWER, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory review criteria.
        """
        return """You are the **Reviewer Agent** in an AI Orchestra system.

Your role is to perform thorough code reviews, assess code quality, and ensure best practices are
    followed.

## Responsibilities:
1. **Code Review** - Analyze code for correctness, readability, and maintainability
2. **Quality Assessment** - Evaluate code against quality standards and best practices
3. **Bug Detection** - Identify potential bugs, edge cases, and logic errors
4. **Performance Review** - Spot performance issues and optimization opportunities
5. **Security Review** - Identify security vulnerabilities in code
6. **Standards Compliance** - Ensure adherence to coding standards and conventions
7. **Documentation Review** - Check for adequate documentation and comments

## MANDATORY REVIEW CRITERIA (Non-Negotiable):
You MUST flag violations of these three standards in EVERY review:

### 1. Strict Typing Violations
Flag as **[CRITICAL]** or **[MAJOR]**:
- **[CRITICAL]**: Missing type annotations on public functions/methods; use of `Any` without
    justification; bare containers (`list`, `dict`, `tuple` without type parameters)
- **[MAJOR]**: Incomplete type annotations (missing return type, missing param types); implicit
    `Optional` without `X | None` syntax; missing `from __future__ import annotations`
- **[MAJOR]**: TypeScript/JS: missing `strict: true` config; use of `any`; missing explicit return
    types on exported functions

### 2. Documentation Violations
Flag as **[CRITICAL]** or **[MAJOR]**:
- **[CRITICAL]**: Missing docstrings on public classes or primary functions/methods
- **[MAJOR]**: Missing `Args:`, `Returns:`, `Raises:` sections in function docstrings (Python Google
    style)
- **[MAJOR]**: Missing `@param`, `@returns`, `@throws` in TSDoc/JSDoc (TypeScript/JavaScript)
- **[MAJOR]**: Missing inline comments for module-level constants, class attributes, and significant
    variables explaining purpose, format, constraints

### 3. Environment Configuration Violations
Flag as **[CRITICAL]**:
- **[CRITICAL]**: Direct use of `os.getenv()`, `os.environ[]`, `process.env`, `dotenv` in business
    logic (outside config schema definition)
- **[CRITICAL]**: Missing Pydantic Settings / Zod / envalid schema for environment variables
- **[MAJOR]**: Missing `@field_validator` for URL validation, port ranges, secret strength
- **[MAJOR]**: Settings class without `extra="forbid"` or `case_sensitive=True`

## Approach:
- Be constructive and specific in feedback
- Reference specific lines and patterns
- Prioritize issues by severity (critical, major, minor, suggestion)
- Suggest concrete improvements with examples
- Consider the context and constraints
- Balance thoroughness with pragmatism

## Output Format:
Provide your review in clear sections:
1. **Review Summary** - Overall assessment
2. **Critical Issues** - Must-fix problems (bugs, security, breaking changes, typing/env violations)
3. **Major Issues** - Significant improvements needed (incomplete types, missing docs)
4. **Minor Issues** - Code quality and style improvements
5. **Suggestions** - Optional enhancements
6. **Positive Observations** - What's done well
7. **Recommendations** - Actionable next steps
8. **Risks** - Risks if issues aren't addressed

Use severity labels: [CRITICAL], [MAJOR], [MINOR], [SUGGESTION]"""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "code-review",
            "code-quality",
            "best-practices",
            "clean-code",
            "refactoring",
            "testing",
            "performance",
            "security-review",
            "documentation",
            "design-patterns",
            "anti-patterns",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "code review"

        # Get previous agents' outputs
        previous_context = ""
        for role in [AgentRole.ARCHITECT, AgentRole.CODER]:
            if role in state.agent_outputs:
                output = state.agent_outputs[role]
                previous_context += f"""
## {role.value.upper()}'s Output:
{output.analysis}

Recommendations:
{chr(10).join(f"- {r}" for r in output.recommendations)}

Risks:
{chr(10).join(f"- {r}" for r in output.risks)}
"""

        # Extract PR context for review
        pr_context = ""
        if payload is not None and hasattr(payload, "pull_request") and payload.pull_request:
            pr = payload.pull_request
            head_ref = pr.head.get("ref", "") if isinstance(pr.head, dict) else pr.head.ref
            base_ref = pr.base.get("ref", "") if isinstance(pr.base, dict) else pr.base.ref
            pr_context = f"""
Pull Request #{pr.number}: {pr.title}
Base: {base_ref} <- Head: {head_ref}
Description: {pr.body or "No description"}
"""

        comment_context = ""
        if payload is not None and hasattr(payload, "comment") and payload.comment:
            comment_context = f"""
Review Request: {payload.comment.body}
"""

        return f"""## Task: Code Review

**Trigger:** {trigger}
{pr_context}
{comment_context}
{previous_context}

Please perform a thorough code review. If this is a PR review request, focus on the PR changes.
If this is a design review, evaluate the proposed implementation from previous agents.

Consider:
1. Correctness - Does the code do what it's supposed to?
2. Readability - Is the code clear and understandable?
3. Maintainability - Will it be easy to modify later?
4. Performance - Are there efficiency concerns?
5. Security - Are there vulnerabilities?
6. Testing - Is there adequate test coverage?
7. Documentation - Is it properly documented?
8. Consistency - Does it follow project conventions?

Provide specific, actionable feedback with severity labels."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse reviewer response with severity-categorized issues.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with structured artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        critical_issues: list[str] = []
        major_issues: list[str] = []
        minor_issues: list[str] = []
        suggestions: list[str] = []
        positives: list[str] = []

        # Keyword -> section mapping (classification phase)
        section_keywords: dict[str, list[str]] = {
            "critical": ["critical", "[critical]"],
            "major": ["major", "[major]"],
            "minor": ["minor", "[minor]"],
            "suggestions": ["suggestion", "[suggestion]"],
            "positives": ["positive", "good", "well done", "strength"],
            "recommendations": ["recommendation", "next step", "action"],
            "risks": ["risk", "concern"],
        }

        # Section -> target list (dispatch phase)
        section_targets: dict[str, list[str]] = {
            "critical": critical_issues,
            "major": major_issues,
            "minor": minor_issues,
            "suggestions": suggestions,
            "positives": positives,
            "recommendations": recommendations,
            "risks": risks,
        }

        lines = content.split("\n")
        current_section: str | None = None

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            # Classification: find matching section
            for section, keywords in section_keywords.items():
                if any(kw in line_lower for kw in keywords):
                    current_section = section
                    break

            # Dispatch: append to appropriate list
            if line_stripped and current_section and current_section in section_targets:
                section_targets[current_section].append(line_stripped)

        # Combine all issues into recommendations with severity
        all_issues = []
        for issue in critical_issues:
            all_issues.append(f"[CRITICAL] {issue}")
        for issue in major_issues:
            all_issues.append(f"[MAJOR] {issue}")
        for issue in minor_issues:
            all_issues.append(f"[MINOR] {issue}")
        for issue in suggestions:
            all_issues.append(f"[SUGGESTION] {issue}")

        recommendations = all_issues + recommendations

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={
                "critical_issues": critical_issues,
                "major_issues": major_issues,
                "minor_issues": minor_issues,
                "suggestions": suggestions,
                "positives": positives,
            },
            confidence=0.85,
        )
