"""Base Agent Class.

Abstract base class for all specialized agents.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import asyncio
import random
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from src.config import get_settings
from src.observability.logging import get_logger
from src.orchestra.models.claude_code import _canned_mock_response
from src.orchestra.state.agent_output import AgentOutput

# mypy: disable-error-code="call-arg,arg-type"

if TYPE_CHECKING:
    from src.orchestra.state.agent_role import AgentRole
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.webhook.models.types import AnyPayload

logger = get_logger(__name__)
settings = get_settings()

# Retry configuration (similar to Claude CLI)
_MAX_RETRIES: int = 5
_BASE_DELAY: float = 1.0
_MAX_DELAY: float = 60.0
_RETRY_JITTER: float = 0.1


class BaseAgent(ABC):
    """Base class for all specialized agents.

    Attributes:
        role: The agent's role.
        skill_loader: Skill loader instance.
    """

    def __init__(
        self,
        role: AgentRole,
        skill_loader: Any = None,
        model: str | None = None,
        temperature: float | None = None,
    ) -> None:
        """Initialize the base agent.

        Args:
            role: Agent role.
            skill_loader: Skill loader instance.
            model: LLM model name. Defaults to settings.CLAUDE_MODEL.
            temperature: LLM temperature.
        """
        self.role = role
        self.skill_loader = skill_loader
        self.model_name = model or settings.CLAUDE_MODEL
        self.temperature = temperature or 0.0
        self._llm: ChatAnthropic | None = None
        self._loaded_skills: list[str] = []
        self._skill_context: str = ""

    @property
    def llm(self) -> ChatAnthropic:
        """Lazy initialization of LLM.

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

    def load_skills(self, trigger: str | None, payload: Any) -> None:
        """Load relevant skills for the current task.

        Args:
            trigger: Trigger keyword.
            payload: Task payload.
        """
        if self.skill_loader is None:
            self._loaded_skills = []
            self._skill_context = ""
            return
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

    async def _invoke_model_stream(
        self, messages: list[BaseMessage], _state: OrchestraState
    ) -> AsyncGenerator[dict[str, Any], None]:
        """Stream LLM response chunks.

        Args:
            messages: Messages to send to LLM.
            state: Current orchestra state.

        Yields:
            Dict with 'type' (text/result) and 'content'.
        """
        # LLM_MOCK short-circuit: return canned response without calling the LLM
        if settings.LLM_MOCK:
            prompt = "\n".join(
                msg.content if isinstance(msg.content, str) else str(msg.content)
                for msg in messages
            )
            yield {"type": "text", "content": _canned_mock_response(prompt)}
            yield {"type": "result", "content": ""}
            return

        async for chunk in self.llm.astream(messages):
            if chunk.content:
                yield {"type": "text", "content": chunk.content}
        yield {"type": "result", "content": ""}

    @abstractmethod
    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        pass

    async def _invoke_with_retry(self, messages: list[BaseMessage], state: OrchestraState) -> str:
        """Invoke LLM with exponential backoff retry (like Claude CLI).

        Args:
            messages: Messages to send to LLM.
            state: Current orchestra state.

        Returns:
            LLM response content string.

        Raises:
            Exception: If all retries exhausted.
        """
        last_exception: Exception | None = None

        for attempt in range(_MAX_RETRIES + 1):
            try:
                content_parts: list[str] = []
                async for chunk in self._invoke_model_stream(messages, state):
                    if chunk["type"] == "text":
                        content = chunk["content"]
                        # LangChain may return content as a list of blocks
                        # (text/tool_use/thinking); flatten to text only.
                        if isinstance(content, list):
                            content = "\n".join(
                                block.get("text", "")
                                for block in content
                                if isinstance(block, dict) and block.get("type") == "text"
                            )
                        content_parts.append(content)
                    elif chunk["type"] == "result":
                        break
                return "\n".join(content_parts) if content_parts else ""
            except Exception as e:
                last_exception = e
                is_retryable = self._is_retryable_error(e)

                if attempt < _MAX_RETRIES and is_retryable:
                    delay = min(
                        _BASE_DELAY * (2**attempt) + random.uniform(0, _RETRY_JITTER),
                        _MAX_DELAY,
                    )
                    logger.warning(
                        "LLM call failed, retrying",
                        role=self.role.value,
                        attempt=attempt + 1,
                        max_retries=_MAX_RETRIES,
                        delay=delay,
                        error=str(e),
                    )
                    await asyncio.sleep(delay)
                else:
                    break

        raise last_exception or RuntimeError("LLM invocation failed after retries")

    def _is_retryable_error(self, error: Exception) -> bool:
        """Determine if an error is retryable (connection/timeout errors).

        Args:
            error: The exception to check.

        Returns:
            True if the error should trigger a retry.
        """
        error_str = str(error).lower()
        retryable_patterns = [
            "connection",
            "timeout",
            "disconnected",
            "reset",
            "broken pipe",
            "eof",
            "network",
            "unreachable",
            "refused",
            "503",
            "504",
            "502",
            "interrupted",  # proxy mid-stream abort: "stream interrupted (type: api_error)"
        ]
        return any(pattern in error_str for pattern in retryable_patterns)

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

            # Use retry logic for LLM invocation
            content_str = await self._invoke_with_retry(messages, state)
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
