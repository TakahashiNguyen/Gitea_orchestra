"""Base Agent Class.

Abstract base class for all specialized agents.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from src.config import get_settings
from src.observability.logging import get_logger
from src.orchestra.models.claude_code import (
    ClaudeSDKOptions,
    messages_to_prompt,
    run_claude_cli,
    run_claude_sdk,
)
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.orchestra_state import ThinkingLogEntry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from src.orchestra.state.agent_role import AgentRole
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader
    from src.webhook.models import AnyPayload

logger = get_logger(__name__)


class BaseAgent(ABC):
    """Base class for all specialized agents.

    Attributes:
        role: The agent's role.
        skill_loader: Skill loader instance.
    """

    def __init__(self, role: AgentRole, skill_loader: SkillLoader) -> None:
        """Initialize the base agent.

        Args:
            role: Agent role.
            skill_loader: Skill loader instance.
        """
        self.role = role
        self.skill_loader = skill_loader
        self._loaded_skills: list[str] = []
        self._skill_context: str = ""

    async def _invoke_model(self, messages: list[BaseMessage]) -> str:
        """Invoke the Claude Code CLI and return response text (backward compatible).

        Args:
            messages: Conversation messages for the model.

        Returns:
            Model response text.
        """
        settings = get_settings()
        return await run_claude_cli(
            messages_to_prompt(messages),
            model=settings.ANTHROPIC_MODEL,
            anthropic_base_url=settings.ANTHROPIC_BASE_URL,
            api_key_helper=settings.ANTHROPIC_API_KEY_HELPER,
        )

    async def _invoke_model_stream(
        self,
        messages: list[BaseMessage],
        state: OrchestraState,
    ) -> AsyncIterator[dict[str, Any]]:
        """Invoke the Claude Code SDK with streaming and yield response chunks.

        Args:
            messages: Conversation messages for the model.
            state: Current orchestra state for logging.

        Yields:
            Streaming response dictionaries with type and content.
        """
        settings = get_settings()
        prompt = messages_to_prompt(messages)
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
            # Add thinking logs to state
            if chunk["type"] == "text":
                # Check if this looks like thinking (starts with "I need to", "Let me", etc.)
                text = chunk["content"].strip()
                prefixes = ["I need to", "Let me", "First,", "I'll", "Now I", "Next,", "Then"]
                if any(text.startswith(p) for p in prefixes):
                    state.thinking_logs.append(
                        ThinkingLogEntry(
                            agent_role=self.role,
                            phase="thinking",
                            content=text[:500],  # Limit length
                        )
                    )
            elif chunk["type"] == "tool_use":
                state.thinking_logs.append(
                    ThinkingLogEntry(
                        agent_role=self.role,
                        phase="tool_use",
                        content=f"Using {chunk['name']}: {chunk['input']}",
                    )
                )
            elif chunk["type"] == "tool_result":
                state.thinking_logs.append(
                    ThinkingLogEntry(
                        agent_role=self.role,
                        phase="tool_result",
                        content=f"{chunk['name']} result: {str(chunk['output'])[:200]}",
                    )
                )
            yield chunk

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string.
        """
        pass

    @property
    @abstractmethod
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        pass

    def load_skills(self, trigger: str | None, payload: AnyPayload) -> None:
        """Load relevant skills for the current task.

        Args:
            trigger: Trigger keyword.
            payload: Task payload.
        """
        self._loaded_skills = self.skill_loader.get_skills_for_agent(
            self.role.value,
            self.skill_categories,
            trigger,
            payload,
        )
        self._skill_context = self.skill_loader.format_skills_for_prompt(self._loaded_skills)
        logger.info(
            "Loaded skills for agent",
            role=self.role.value,
            skills=self._loaded_skills,
        )

    def _build_messages(self, state: OrchestraState) -> list[BaseMessage]:
        """Build messages for LLM invocation.

        Args:
            state: Current orchestra state.

        Returns:
            List of messages for LLM.
        """
        messages: list[BaseMessage] = [SystemMessage(content=self.system_prompt)]

        # Add skill context if available
        if self._skill_context:
            messages.append(SystemMessage(content=f"Available Skills:\n{self._skill_context}"))

        # Add context from previous agents
        if state.agent_outputs:
            context_parts = ["Previous Agent Analyses:"]
            for role, output in state.agent_outputs.items():
                context_parts.append(f"\n--- {role.value.upper()} ---")
                context_parts.append(output.analysis)
                if output.recommendations:
                    context_parts.append("Recommendations: " + "; ".join(output.recommendations))
                if output.risks:
                    context_parts.append("Risks: " + "; ".join(output.risks))
            messages.append(HumanMessage(content="\n".join(context_parts)))

        # Add current task
        task = self._build_task_prompt(state)
        messages.append(HumanMessage(content=task))

        return messages

    @abstractmethod
    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        pass

    async def run(self, state: OrchestraState) -> AgentOutput:
        """Run the agent and return output.

        Args:
            state: Current orchestra state.

        Returns:
            AgentOutput with analysis, recommendations, and risks.
        """
        logger.info("Agent starting", role=self.role.value)

        try:
            messages = self._build_messages(state)

            # Use streaming to collect thinking logs
            content_parts: list[str] = []
            async for chunk in self._invoke_model_stream(messages, state):
                if chunk["type"] == "text":
                    content_parts.append(chunk["content"])
                elif chunk["type"] == "result":
                    # Final result message - stop collecting
                    break

            content_str = "\n".join(content_parts) if content_parts else ""
            output = self._parse_response(content_str, state)

        except Exception as e:
            logger.exception("Agent failed", role=self.role.value, error=str(e))
            return AgentOutput(
                role=self.role,
                analysis=f"Agent failed: {e!s}",
                confidence=0.0,
                metadata={"error": str(e)},
            )
        else:
            logger.info("Agent completed", role=self.role.value, confidence=output.confidence)
            return output

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse LLM response into AgentOutput. Override for custom parsing.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused in base; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput.
        """
        # Default parsing - extract sections
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []

        # Simple section extraction
        lines = content.split("\n")
        current_section: str | None = None
        for line in lines:
            line_lower = line.lower().strip()
            if "recommendation" in line_lower or "proposal" in line_lower:
                current_section = "recommendations"
            elif "risk" in line_lower or "concern" in line_lower:
                current_section = "risks"
            elif line.strip() and current_section:
                if current_section == "recommendations":
                    recommendations.append(line.strip())
                elif current_section == "risks":
                    risks.append(line.strip())

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            confidence=0.8,
        )

    def get_skill_context(self) -> str:
        """Get formatted skill context for prompts.

        Returns:
            Formatted skill context string.
        """
        return self._skill_context
