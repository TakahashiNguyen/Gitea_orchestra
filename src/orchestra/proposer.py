"""Solution Proposer.

Generates structured solution proposals from agent outputs with pros/cons/risks.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.orchestra.state.orchestra_state import OrchestraState

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage

from src.config import get_settings
from src.observability.logging import get_logger
from src.orchestra.models.claude_code import (
    ClaudeSDKOptions,
    messages_to_prompt,
    run_claude_sdk,
)
from src.orchestra.state.agent_role import AgentRole

# mypy: disable-error-code="call-arg,arg-type"
from src.orchestra.state.solution_proposal import SolutionProposal

logger = get_logger(__name__)
settings = get_settings()

# Constants for proposal generation
_MIN_PROPOSALS: int = 2
_MAX_PROPOSALS: int = 4
_MAX_AFFECTED_FILES_DISPLAY: int = 10
_MIN_ALTERNATIVE_PROPOSALS: int = 3


class SolutionProposer:
    """Generates multiple solution proposals from agent analyses.

    Each proposal includes pros, cons, risks, and implementation details.

    Attributes:
        model_name: Anthropic model name to use.
        temperature: LLM temperature for generation.
        _llm: Cached ChatAnthropic instance.
    """

    def __init__(self, model: str | None = None, temperature: float = 0.4) -> None:
        """Initialize the solution proposer.

        Args:
            model: Anthropic model name (defaults to settings.CLAUDE_MODEL).
            temperature: LLM temperature (default 0.4).
        """
        self.model_name: str = model or settings.CLAUDE_MODEL
        self.temperature: float = temperature
        self._llm: ChatAnthropic | None = None

    @property
    def llm(self) -> ChatAnthropic:
        """Get or create the LLM instance.

        Returns:
            ChatAnthropic instance.
        """
        if self._llm is None:
            kwargs = {
                "model": self.model_name,
                "anthropic_api_key": settings.ANTHROPIC_API_KEY,
                "max_tokens": settings.CLAUDE_MAX_TOKENS,
            }
            # Only add temperature for official Anthropic API (not custom endpoints)
            # Custom endpoints may not support non-default temperature values
            if not settings.ANTHROPIC_BASE_URL:
                kwargs["temperature"] = self.temperature
            if settings.ANTHROPIC_BASE_URL:
                kwargs["anthropic_api_url"] = settings.ANTHROPIC_BASE_URL
                # Custom proxy endpoints need the auth token as the API key
                # (ChatAnthropic sends Authorization: Bearer <anthropic_api_key>)
                if not settings.ANTHROPIC_AUTH_TOKEN:
                    msg = (
                        "ANTHROPIC_AUTH_TOKEN must be set when ANTHROPIC_BASE_URL "
                        "is configured. Custom proxy endpoints require an explicit "
                        "auth token."
                    )
                    raise ValueError(msg)
                kwargs["anthropic_api_key"] = settings.ANTHROPIC_AUTH_TOKEN
            self._llm = ChatAnthropic(**kwargs)
        return self._llm

    async def generate_proposals(self, state: OrchestraState) -> list[SolutionProposal]:
        """Generate solution proposals from agent outputs.

        Args:
            state: Current orchestra state with agent outputs.

        Returns:
            List of SolutionProposal objects (2-4 proposals).
        """
        logger.info("Generating proposals", agent_count=len(state.agent_outputs))

        if not state.agent_outputs:
            logger.warning("No agent outputs available for proposal generation")
            return [self._create_fallback_proposal(state)]

        # Build context from all agent outputs
        context = self._build_agent_context(state)

        # Generate proposals using LLM
        try:
            proposals = await self._generate_with_llm(state, context)
        except Exception as e:
            logger.exception("LLM proposal generation failed, using fallback", error=str(e))
            return [self._create_fallback_proposal(state)]

        # Ensure we have at least 2 proposals (max 4)
        if len(proposals) < _MIN_PROPOSALS:
            proposals.extend(self._create_alternative_proposals(state, proposals))

        # Limit to max 4 proposals
        return proposals[:_MAX_PROPOSALS]

    def _build_agent_context(self, state: OrchestraState) -> str:
        """Build context string from all agent outputs.

        Args:
            state: Current orchestra state.

        Returns:
            Formatted context string.
        """
        parts = ["## Agent Analyses\n"]

        for role in AgentRole:
            if role in state.agent_outputs:
                output = state.agent_outputs[role]
                parts.append(f"### {role.value.upper()}")
                parts.append(f"**Analysis:** {output.analysis}")

                if output.recommendations:
                    parts.append("**Recommendations:**")
                    for rec in output.recommendations:
                        parts.append(f"  - {rec}")

                if output.risks:
                    parts.append("**Risks:**")
                    for risk in output.risks:
                        parts.append(f"  - {risk}")

                parts.append("")

        # Add trigger context
        if state.trigger_command:
            parts.append(f"**Trigger:** {state.trigger_command}")

        # Add issue/PR context
        payload = state.payload
        if payload is not None:
            if hasattr(payload, "issue") and payload.issue:
                issue = payload.issue
                parts.append(f"**Issue #{issue.number}:** {issue.title}")
                if issue.body:
                    parts.append(f"**Description:** {issue.body[:500]}")
            elif hasattr(payload, "pull_request") and payload.pull_request:
                pr = payload.pull_request
                parts.append(f"**PR #{pr.number}:** {pr.title}")
                if pr.body:
                    parts.append(f"**Description:** {pr.body[:500]}")

        return "\n".join(parts)

    def _build_agent_contributions(self, state: OrchestraState) -> dict[AgentRole, str]:
        """Build agent contributions dictionary for code extraction.

        Args:
            state: Current orchestra state.

        Returns:
            Dictionary mapping agent roles to their analysis text including code artifacts.
        """
        contributions: dict[AgentRole, str] = {}
        for role in AgentRole:
            if role in state.agent_outputs:
                output = state.agent_outputs[role]
                # Combine analysis, recommendations, risks, artifacts for code extraction
                parts = [output.analysis]
                if output.recommendations:
                    parts.append(
                        "Recommendations:\n" + "\n".join(f"- {r}" for r in output.recommendations)
                    )
                if output.risks:
                    parts.append("Risks:\n" + "\n".join(f"- {r}" for r in output.risks))
                # Include artifacts (code snippets, implementation steps) for code extraction
                if output.artifacts:
                    for key, value in output.artifacts.items():
                        if key == "code_files" and isinstance(value, dict):
                            # Format code_files as markdown code blocks with filepath comments
                            for filepath, code in value.items():
                                parts.append(f"# filepath: {filepath}\n```\n{code}\n```")
                        elif isinstance(value, list):
                            parts.append(f"{key}:\n" + "\n".join(str(v) for v in value))
                        else:
                            parts.append(f"{key}:\n{value}")
                contributions[role] = "\n\n".join(parts)
        return contributions

    async def _generate_with_llm(
        self,
        state: OrchestraState,
        context: str,
    ) -> list[SolutionProposal]:
        """Use LLM to generate structured proposals.

        Args:
            state: Current orchestra state.
            context: Formatted agent context string.

        Returns:
            List of SolutionProposal objects.
        """
        system_prompt = """You are a Solution Proposer for an AI Orchestra system.

Your task is to synthesize multiple agent analyses into 2-4 distinct solution proposals.
Each proposal must be a complete, actionable approach with clear trade-offs.

## Proposal Structure:
For each proposal, provide:
1. **Title** - Concise, descriptive name
2. **Description** - What this approach entails
3. **Pros** - Benefits and advantages (3-5 items)
4. **Cons** - Drawbacks and disadvantages (3-5 items)
5. **Risks** - Potential risks and mitigation (2-4 items)
6. **Implementation Plan** - High-level steps (5-8 steps)
7. **Estimated Effort** - small/medium/large
8. **Required Skills** - Key skills/technologies needed
9. **Affected Files** - Key files that would change
10. **Confidence** - 0.0 to 1.0

## Guidelines:
- Create DIVERSE proposals (different architectural approaches, not minor variations)
- Each proposal should represent a genuinely different strategy
- Be specific and actionable
- Consider the full context from all agents
- Balance innovation with practicality
- Include at least one "conservative/safe" option and one "innovative" option

## Output Format (JSON):
```json
{
  "proposals": [
    {
      "title": "...",
      "description": "...",
      "pros": [...],
      "cons": [...],
      "risks": [...],
      "implementation_plan": [...],
      "estimated_effort": "small|medium|large",
      "required_skills": [...],
      "affected_files": [...],
      "confidence": 0.8
    }
  ]
}
```"""

        user_prompt = f"""## Context
{context}

## Task
Generate 2-4 distinct solution proposals based on the agent analyses above.
Each proposal should represent a different architectural/implementation approach.

Return ONLY valid JSON matching the specified format."""

        try:
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            settings = get_settings()
            prompt = messages_to_prompt(messages)

            # Use SDK for streaming
            content_parts = []
            async for chunk in run_claude_sdk(
                prompt=prompt,
                options=ClaudeSDKOptions(
                    model=settings.ANTHROPIC_MODEL,
                    anthropic_base_url=settings.ANTHROPIC_BASE_URL,
                    api_key_helper=settings.ANTHROPIC_API_KEY_HELPER,
                    allowed_tools=["Read", "Write", "Edit", "Bash", "Glob", "Grep", "Task"],
                    permission_mode="acceptEdits",
                ),
            ):
                if chunk["type"] == "text":
                    content_parts.append(chunk["content"])

            content = "\n".join(content_parts) if content_parts else ""

            # Parse JSON response
            # Extract JSON from response (handle markdown code blocks)
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]
            data = json.loads(content.strip())
            proposals = []

            for i, p in enumerate(data.get("proposals", [])):
                normalized_risks = self._normalize_risks(p.get("risks", []))

                proposal = SolutionProposal(
                    index=i,
                    title=p.get("title", f"Proposal {i + 1}"),
                    description=p.get("description", ""),
                    agent_contributions=self._build_agent_contributions(state),
                    pros=p.get("pros", []),
                    cons=p.get("cons", []),
                    risks=normalized_risks,
                    implementation_plan=p.get("implementation_plan", []),
                    estimated_effort=p.get("estimated_effort", "medium"),
                    required_skills=p.get("required_skills", []),
                    affected_files=p.get("affected_files", []),
                    confidence=p.get("confidence", 0.7),
                )
                proposals.append(proposal)

            logger.info("Generated proposals via LLM", count=len(proposals))
        except Exception as e:
            logger.exception("LLM proposal generation failed", error=str(e))
            return [self._create_fallback_proposal(state)]
        else:
            return proposals

    @staticmethod
    def _normalize_risks(risks: list[Any]) -> list[str]:
        """Normalize risk objects to strings for SolutionProposal.

        Args:
            risks: Raw risk entries from LLM (may be dicts or strings).

        Returns:
            List of risk description strings.
        """
        normalized: list[str] = []
        for risk in risks:
            if isinstance(risk, dict):
                if "risk" in risk:
                    normalized.append(str(risk["risk"]))
                elif "description" in risk:
                    normalized.append(str(risk["description"]))
                else:
                    normalized.append(str(risk))
            else:
                normalized.append(str(risk))
        return normalized

    def _create_fallback_proposal(self, state: OrchestraState) -> SolutionProposal:
        """Create a basic fallback proposal when LLM fails.

        Args:
            state: Current orchestra state (used for context).

        Returns:
            Fallback SolutionProposal.
        """
        affected = self._infer_affected_files_from_state(state)
        return SolutionProposal(
            index=0,
            title="Conservative Implementation",
            description=(
                "Implement the requested changes following established patterns "
                "and best practices from the agent analyses."
            ),
            agent_contributions=self._build_agent_contributions(state),
            pros=[
                "Low risk, follows established patterns",
                "Easy to review and maintain",
                "Minimal architectural changes",
            ],
            cons=[
                "May not be optimal for long-term scalability",
                "Could miss innovation opportunities",
            ],
            risks=[
                "Technical debt if requirements evolve",
                "May need refactoring later",
            ],
            implementation_plan=[
                "Analyze requirements from issue/PR",
                "Design implementation following agent recommendations",
                "Write implementation with tests",
                "Code review and security scan",
                "Deploy to staging",
                "Validate and merge",
            ],
            estimated_effort="medium",
            required_skills=["coding", "testing", "code-review"],
            affected_files=affected,
            confidence=0.6,
        )

    def _infer_affected_files_from_state(self, state: OrchestraState) -> list[str]:
        """Infer affected files from issue/PR context.

        Args:
            state: Current orchestra state.

        Returns:
            List of likely affected file paths.
        """
        # Check issue/PR body for hints
        payload = state.payload
        body = ""
        if payload is not None:
            if hasattr(payload, "issue") and payload.issue and payload.issue.body:
                body = payload.issue.body
            elif (
                hasattr(payload, "pull_request")
                and payload.pull_request
                and payload.pull_request.body
            ):
                body = payload.pull_request.body

        body_lower = body.lower()
        files = []

        # Infer from body content
        if "index.html" in body_lower or "html" in body_lower or "web" in body_lower:
            files.append("index.html")
        if "timer" in body_lower or "javascript" in body_lower or "js" in body_lower:
            files.append("script.js")
        if "css" in body_lower or "style" in body_lower:
            files.append("style.css")
        if "python" in body_lower or ".py" in body_lower:
            files.append("main.py")

        # Default to a web app structure if nothing specific found
        if not files:
            files = ["index.html", "script.js", "style.css"]

        return files

    def _create_alternative_proposals(
        self,
        _state: OrchestraState,
        existing: list[SolutionProposal],
    ) -> list[SolutionProposal]:
        """Create alternative proposals to ensure diversity.

        Args:
            _state: Current orchestra state (unused; kept for LSP compatibility).
            existing: Already generated proposals.

        Returns:
            List of alternative SolutionProposal objects.
        """
        alternatives: list[SolutionProposal] = []

        # Check what we have and create complementary proposals
        has_conservative = any(
            "conservative" in p.title.lower() or "safe" in p.title.lower() for p in existing
        )
        has_innovative = any(
            "innovative" in p.title.lower() or "modern" in p.title.lower() for p in existing
        )
        has_refactor = any("refactor" in p.title.lower() for p in existing)

        # Proposal templates: (condition, proposal_factory)
        # Pass affected_files inferred from state context
        affected = self._infer_affected_files_from_state(_state)
        agent_contribs = self._build_agent_contributions(_state)
        proposal_templates: list[tuple[bool, Callable[[int], SolutionProposal]]] = [
            (
                not has_conservative,
                lambda idx: SolutionProposal(
                    index=idx,
                    title="Conservative Approach",
                    description="Minimal changes following current patterns and conventions.",
                    agent_contributions=agent_contribs,
                    pros=["Low risk", "Fast to implement", "Easy rollback"],
                    cons=["May accumulate technical debt", "Limited scalability"],
                    risks=["Future refactoring needed"],
                    implementation_plan=["Implement minimal fix", "Add tests", "Deploy"],
                    estimated_effort="small",
                    required_skills=["coding", "testing"],
                    affected_files=affected,
                    confidence=0.65,
                ),
            ),
            (
                not has_innovative,
                lambda idx: SolutionProposal(
                    index=idx,
                    title="Modern/Innovative Approach",
                    description=(
                        "Leverage modern patterns, tools, and architectures for long-term value."
                    ),
                    agent_contributions=agent_contribs,
                    pros=["Future-proof", "Better scalability", "Modern developer experience"],
                    cons=["Higher initial effort", "Learning curve", "More risk"],
                    risks=["Integration complexity", "Team adoption"],
                    implementation_plan=[
                        "Design modern architecture",
                        "Prototype key components",
                        "Incremental migration",
                        "Full deployment",
                    ],
                    estimated_effort="large",
                    required_skills=["architecture", "modern-patterns", "migration"],
                    affected_files=affected,
                    confidence=0.6,
                ),
            ),
            (
                not has_refactor and len(existing) < _MIN_ALTERNATIVE_PROPOSALS,
                lambda idx: SolutionProposal(
                    index=idx,
                    title="Refactoring-First Approach",
                    description=(
                        "Refactor relevant code first, then implement the feature "
                        "on clean foundation."
                    ),
                    agent_contributions=agent_contribs,
                    pros=[
                        "Reduces technical debt",
                        "Improves maintainability",
                        "Easier future changes",
                    ],
                    cons=["Longer timeline", "Risk of regressions", "Requires thorough testing"],
                    risks=["Scope creep", "Integration issues"],
                    implementation_plan=[
                        "Identify refactoring targets",
                        "Create refactoring plan",
                        "Refactor with tests",
                        "Implement feature",
                        "Validate",
                    ],
                    estimated_effort="large",
                    required_skills=["refactoring", "testing", "architecture"],
                    affected_files=affected,
                    confidence=0.55,
                ),
            ),
        ]

        for condition, factory in proposal_templates:
            if condition:
                idx = len(existing) + len(alternatives)
                alternatives.append(factory(idx))

        return alternatives

    def format_for_human(self, proposals: list[SolutionProposal]) -> str:
        """Format proposals for human review in Gitea comment.

        Args:
            proposals: List of SolutionProposal objects.

        Returns:
            Formatted markdown string for Gitea comment.
        """
        if not proposals:
            return "## 🤖 AI Orchestra Proposals\n\nNo proposals generated."

        parts = [
            "## 🤖 AI Orchestra - Solution Proposals",
            "",
            f"Generated **{len(proposals)}** distinct approaches for your review.",
            (
                "Please select one by commenting with `/choose <number>` "
                "or `/choose <number> dry-run` for a test run."
            ),
            "",
            "---",
            "",
        ]

        for i, proposal in enumerate(proposals):
            parts.append(f"### Proposal {i + 1}: {proposal.title}")
            parts.append(
                f"**Confidence:** {proposal.confidence:.0%} | "
                f"**Effort:** {proposal.estimated_effort.capitalize()}"
            )
            parts.append("")
            parts.append(f"**Description:** {proposal.description}")
            parts.append("")

            # Define sections to render (label, items, formatter)
            sections: list[tuple[str, list[str], Callable[[list[str]], list[str]] | None]] = [
                ("**✅ Pros:**", proposal.pros, None),
                ("**❌ Cons:**", proposal.cons, None),
                ("**⚠️ Risks:**", proposal.risks, None),
                (
                    "**📋 Implementation Plan:**",
                    proposal.implementation_plan,
                    lambda items: [f"  {j}. {step}" for j, step in enumerate(items, 1)],
                ),
                (
                    "**🔧 Required Skills:**",
                    proposal.required_skills,
                    lambda items: [f"**🔧 Required Skills:** {', '.join(items)}"],
                ),
            ]

            for label, items, formatter in sections:
                if items:
                    parts.append(label)
                    if formatter:
                        parts.extend(formatter(items))
                    else:
                        for item in items:
                            parts.append(f"  - {item}")
                    parts.append("")

            # Handle affected_files separately (has extra logic)
            if proposal.affected_files:
                parts.append(
                    f"**📁 Affected Files:** "
                    f"{', '.join(proposal.affected_files[:_MAX_AFFECTED_FILES_DISPLAY])}"
                )
                if len(proposal.affected_files) > _MAX_AFFECTED_FILES_DISPLAY:
                    remaining = len(proposal.affected_files) - _MAX_AFFECTED_FILES_DISPLAY
                    parts.append(f"  ... and {remaining} more")
                parts.append("")

            parts.append("---")
            parts.append("")

        parts.append("## How to Choose")
        parts.append("")
        parts.append("Comment with one of:")
        parts.append("- `/choose 1` - Execute proposal 1")
        parts.append("- `/choose 2 dry-run` - Test proposal 2 in sandbox")
        parts.append("- `/choose 3 execute` - Explicitly execute proposal 3")
        parts.append("- `/refine <feedback>` - Request refinement of proposals")
        parts.append("- `/abort` - Cancel the operation")
        parts.append("")
        parts.append("---")
        parts.append("*Generated by AI Orchestra*")

        return "\n".join(parts)
