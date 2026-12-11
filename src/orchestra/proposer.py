"""Solution Proposer.

Generates structured solution proposals from agent outputs with pros/cons/risks.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic.v1 import SecretStr as V1SecretStr

from src.config import settings
from src.observability.logging import get_logger
from src.orchestra.state.agent_role import AgentRole
from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.state.solution_proposal import SolutionProposal

logger = get_logger(__name__)


class SolutionProposer:
    """Generates multiple solution proposals from agent analyses.

    Each proposal includes pros, cons, risks, and implementation details.

    Attributes:
        model_name: OpenAI model name to use.
        temperature: LLM temperature for generation.
        _llm: Cached ChatOpenAI instance.
    """

    def __init__(self, model: str | None = None, temperature: float = 0.4) -> None:
        """Initialize the solution proposer.

        Args:
            model: OpenAI model name (defaults to settings.OPENAI_MODEL).
            temperature: LLM temperature (default 0.4).
        """
        self.model_name: str = model or settings.OPENAI_MODEL
        self.temperature: float = temperature
        self._llm: ChatOpenAI | None = None

    @property
    def llm(self) -> ChatOpenAI:
        """Get or create the LLM instance.

        Returns:
            ChatOpenAI instance.
        """
        if self._llm is None:
            self._llm = ChatOpenAI(
                model=self.model_name,
                temperature=self.temperature,
                api_key=V1SecretStr(settings.OPENAI_API_KEY),
                max_tokens=4000,
            )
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
        if len(proposals) < 2:
            proposals.extend(self._create_alternative_proposals(state, proposals))

        # Limit to max 4 proposals
        return proposals[:4]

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

            response = await self.llm.ainvoke(messages)
            content = response.content

            # Parse JSON response
            # Extract JSON from response (handle markdown code blocks)
            if isinstance(content, str):
                if "```json" in content:
                    content = content.split("```json")[1].split("```")[0]
                elif "```" in content:
                    content = content.split("```")[1].split("```")[0]
                data = json.loads(content.strip())
            else:
                data = {"proposals": []}
            proposals = []

            for i, p in enumerate(data.get("proposals", [])):
                proposal = SolutionProposal(
                    index=i,
                    title=p.get("title", f"Proposal {i+1}"),
                    description=p.get("description", ""),
                    pros=p.get("pros", []),
                    cons=p.get("cons", []),
                    risks=p.get("risks", []),
                    implementation_plan=p.get("implementation_plan", []),
                    estimated_effort=p.get("estimated_effort", "medium"),
                    required_skills=p.get("required_skills", []),
                    affected_files=p.get("affected_files", []),
                    confidence=p.get("confidence", 0.7),
                )
                proposals.append(proposal)

            logger.info("Generated proposals via LLM", count=len(proposals))
            return proposals

        except Exception as e:
            logger.exception("LLM proposal generation failed", error=str(e))
            return [self._create_fallback_proposal(state)]

    def _create_fallback_proposal(self, state: OrchestraState) -> SolutionProposal:
        """Create a basic fallback proposal when LLM fails.

        Args:
            state: Current orchestra state.

        Returns:
            Fallback SolutionProposal.
        """
        return SolutionProposal(
            index=0,
            title="Conservative Implementation",
            description="Implement the requested changes following established patterns and best practices from the agent analyses.",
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
            affected_files=["TBD based on implementation"],
            confidence=0.6,
        )

    def _create_alternative_proposals(
        self,
        state: OrchestraState,
        existing: list[SolutionProposal],
    ) -> list[SolutionProposal]:
        """Create alternative proposals to ensure diversity.

        Args:
            state: Current orchestra state.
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

        if not has_conservative:
            alternatives.append(SolutionProposal(
                index=len(existing) + len(alternatives),
                title="Conservative Approach",
                description="Minimal changes following current patterns and conventions.",
                pros=["Low risk", "Fast to implement", "Easy rollback"],
                cons=["May accumulate technical debt", "Limited scalability"],
                risks=["Future refactoring needed"],
                implementation_plan=["Implement minimal fix", "Add tests", "Deploy"],
                estimated_effort="small",
                required_skills=["coding", "testing"],
                confidence=0.65,
            ))

        if not has_innovative:
            alternatives.append(SolutionProposal(
                index=len(existing) + len(alternatives),
                title="Modern/Innovative Approach",
                description="Leverage modern patterns, tools, and architectures for long-term value.",
                pros=["Future-proof", "Better scalability", "Modern developer experience"],
                cons=["Higher initial effort", "Learning curve", "More risk"],
                risks=["Integration complexity", "Team adoption"],
                implementation_plan=["Design modern architecture", "Prototype key components", "Incremental migration", "Full deployment"],
                estimated_effort="large",
                required_skills=["architecture", "modern-patterns", "migration"],
                confidence=0.6,
            ))

        if not has_refactor and len(existing) < 3:
            alternatives.append(SolutionProposal(
                index=len(existing) + len(alternatives),
                title="Refactoring-First Approach",
                description="Refactor relevant code first, then implement the feature on clean foundation.",
                pros=["Reduces technical debt", "Improves maintainability", "Easier future changes"],
                cons=["Longer timeline", "Risk of regressions", "Requires thorough testing"],
                risks=["Scope creep", "Integration issues"],
                implementation_plan=["Identify refactoring targets", "Create refactoring plan", "Refactor with tests", "Implement feature", "Validate"],
                estimated_effort="large",
                required_skills=["refactoring", "testing", "architecture"],
                confidence=0.55,
            ))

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
            "Please select one by commenting with `/choose <number>` or `/choose <number> dry-run` for a test run.",
            "",
            "---",
            "",
        ]

        for i, proposal in enumerate(proposals):
            parts.append(f"### Proposal {i+1}: {proposal.title}")
            parts.append(f"**Confidence:** {proposal.confidence:.0%} | **Effort:** {proposal.estimated_effort.capitalize()}")
            parts.append("")
            parts.append(f"**Description:** {proposal.description}")
            parts.append("")

            if proposal.pros:
                parts.append("**✅ Pros:**")
                for pro in proposal.pros:
                    parts.append(f"  - {pro}")
                parts.append("")

            if proposal.cons:
                parts.append("**❌ Cons:**")
                for con in proposal.cons:
                    parts.append(f"  - {con}")
                parts.append("")

            if proposal.risks:
                parts.append("**⚠️ Risks:**")
                for risk in proposal.risks:
                    parts.append(f"  - {risk}")
                parts.append("")

            if proposal.implementation_plan:
                parts.append("**📋 Implementation Plan:**")
                for j, step in enumerate(proposal.implementation_plan, 1):
                    parts.append(f"  {j}. {step}")
                parts.append("")

            if proposal.required_skills:
                parts.append(f"**🔧 Required Skills:** {', '.join(proposal.required_skills)}")
                parts.append("")

            if proposal.affected_files:
                parts.append(f"**📁 Affected Files:** {', '.join(proposal.affected_files[:10])}")
                if len(proposal.affected_files) > 10:
                    parts.append(f"  ... and {len(proposal.affected_files) - 10} more")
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
