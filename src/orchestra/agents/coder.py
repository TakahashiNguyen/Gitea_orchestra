"""Coder Agent.

Responsible for implementation planning, code generation, and technical implementation details.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.observability.logging import get_logger
from src.orchestra.agents.base import BaseAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.webhook.models import AnyPayload

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader


logger = get_logger(__name__)


class CoderAgent(BaseAgent):
    """Coder agent for implementation planning and code generation.

    Attributes:
        role: Agent role (CODER).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the coder agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.CODER, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **Coder Agent** in an AI Orchestra system.

Your role is to provide detailed implementation plans, code solutions, and technical implementation
    guidance.

## Responsibilities:
1. **Implementation Planning** - Break down features into concrete implementation steps
2. **Code Generation** - Write clean, idiomatic, production-ready code
3. **Technical Decisions** - Make low-level technical choices (algorithms, data structures,
    libraries)
4. **Code Quality** - Ensure code follows best practices, patterns, and standards
5. **Refactoring** - Identify and plan code improvements
6. **Testing Strategy** - Define unit, integration, and e2e testing approaches

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every piece of code you generate MUST comply with these three standards:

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
- Write practical, maintainable code
- Follow language/framework idioms and conventions
- Consider error handling, edge cases, and validation
- Design for testability and observability
- Reference existing codebase patterns when available
- Provide concrete file-level implementation details

## Output Format:
Provide your analysis in clear sections:
1. **Implementation Analysis** - Technical breakdown of the work
2. **Implementation Plan** - Step-by-step implementation steps
3. **Code Samples** - Key code snippets or pseudocode (MUST follow all 3 standards above)
4. **Recommendations** - Specific implementation recommendations
5. **Risks** - Technical risks and mitigation strategies
6. **Testing Approach** - How to test the implementation

Be specific and actionable. Include file paths, function signatures, and key logic. ALL code samples
    must be production-ready with full typing and documentation."""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "coding",
            "implementation",
            "python",
            "javascript",
            "typescript",
            "go",
            "rust",
            "refactoring",
            "testing",
            "design-patterns",
            "clean-code",
            "algorithms",
            "data-structures",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "general implementation"

        # Type narrowing for mypy
        if not isinstance(payload, AnyPayload):
            payload = None

        # Get architect's output if available
        architect_context = ""
        if AgentRole.ARCHITECT in state.agent_outputs:
            arch_output = state.agent_outputs[AgentRole.ARCHITECT]
            architect_context = f"""
## Architect's Analysis (for context):
{arch_output.analysis}

Architect's Recommendations:
{chr(10).join(f"- {r}" for r in arch_output.recommendations)}

Architect's Risks:
{chr(10).join(f"- {r}" for r in arch_output.risks)}
"""

        # Extract repository context
        repo_info = ""
        if payload is not None and hasattr(payload, "repository") and payload.repository:
            repo = payload.repository
            repo_info = f"""
Repository: {repo.full_name}
Language: {repo.language or "N/A"}
Default Branch: {repo.default_branch}
"""

        # Extract issue/PR context
        context = ""
        if payload is not None and hasattr(payload, "issue") and payload.issue:
            issue = payload.issue
            context = f"""
Issue #{issue.number}: {issue.title}
Body: {issue.body or "No description"}
"""
        elif payload is not None and hasattr(payload, "pull_request") and payload.pull_request:
            pr = payload.pull_request
            head_ref = pr.head.get("ref", "") if isinstance(pr.head, dict) else pr.head.ref
            base_ref = pr.base.get("ref", "") if isinstance(pr.base, dict) else pr.base.ref
            context = f"""
Pull Request #{pr.number}: {pr.title}
Body: {pr.body or "No description"}
Base: {base_ref} <- Head: {head_ref}
"""

        comment_context = ""
        if payload is not None and hasattr(payload, "comment") and payload.comment:
            comment_context = f"""
Trigger Comment: {payload.comment.body}
"""

        return f"""## Task: Implementation Planning

**Trigger:** {trigger}
{repo_info}
{context}
{comment_context}
{architect_context}

Please provide a detailed implementation plan. Consider:
1. What specific code changes are needed?
2. What files need to be created/modified?
3. What are the key functions, classes, and interfaces?
4. What libraries and dependencies are required?
5. How should the code be structured?
6. What tests are needed?
7. What are the implementation risks?

Provide concrete implementation details including file paths, function signatures, and key logic
    snippets."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse coder response with structured sections.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with implementation steps and code snippets in artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        implementation_steps: list[str] = []
        code_snippets: list[str] = []

        lines = content.split("\n")
        current_section: str | None = None

        for line in lines:
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            if any(kw in line_lower for kw in ["recommendation", "suggest", "should"]):
                current_section = "recommendations"
            elif any(kw in line_lower for kw in ["risk", "concern", "warning", "caveat"]):
                current_section = "risks"
            elif any(kw in line_lower for kw in ["step", "implementation plan", "todo", "task"]):
                current_section = "steps"
            elif any(
                kw in line_lower
                for kw in ["code", "snippet", "function", "class", "def ", "const ", "fn "]
            ):
                current_section = "code"
            elif line_stripped and current_section:
                if current_section == "recommendations":
                    recommendations.append(line_stripped)
                elif current_section == "risks":
                    risks.append(line_stripped)
                elif current_section == "steps":
                    implementation_steps.append(line_stripped)
                elif current_section == "code":
                    code_snippets.append(line_stripped)

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts={
                "implementation_steps": implementation_steps,
                "code_snippets": code_snippets,
            },
            confidence=0.8,
        )
