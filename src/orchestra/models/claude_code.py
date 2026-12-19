"""Claude Code SDK backend for orchestra model calls.

Uses the claude-agent-sdk for headless Claude Code execution with
streaming support, thinking logs, and tool use visibility.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from src.config import get_settings
from src.observability.logging import get_logger

# Set True at runtime below when claude_agent_sdk imports successfully.
SDK_AVAILABLE: bool = False

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        CLINotFoundError,
        HookEventMessage,
        ProcessError,
        ResultError,
        ResultMessage,
        SystemMessage,
        TextBlock,
        ToolResultBlock,
        ToolUseBlock,
        query,
    )
    from langchain_core.messages import BaseMessage
else:
    # Runtime: the SDK is optional (CI tests run with LLM_MOCK, no SDK/CLI).
    try:
        from claude_agent_sdk import (
            AssistantMessage,
            ClaudeAgentOptions,
            CLINotFoundError,
            HookEventMessage,
            ProcessError,
            ResultError,
            ResultMessage,
            SystemMessage,
            TextBlock,
            ToolResultBlock,
            ToolUseBlock,
            query,
        )

        SDK_AVAILABLE = True
    except ImportError:
        # Runtime stubs when SDK is not available - use Any for flexible typing
        from typing import ClassVar

        class _AssistantMessage:
            content: ClassVar[list[Any]] = []

        class _TextBlock:
            text: ClassVar[str] = ""

        class _ToolUseBlock:
            name: ClassVar[str] = ""
            input: ClassVar[dict[str, Any]] = {}
            id: ClassVar[str] = ""

        class _ToolResultBlock:
            name: ClassVar[str] = ""
            content: ClassVar[Any] = None
            tool_use_id: ClassVar[str] = ""
            is_error: ClassVar[bool] = False

        class _SystemMessage:
            subtype: ClassVar[str] = ""
            data: ClassVar[Any] = None

        class _HookEventMessage:
            hook_event_name: str = ""
            subtype: str = ""
            data: Any = None
            session_id: str = ""
            uuid: str = ""

        class _ResultMessage:
            subtype: str = ""
            duration_ms: int = 0
            num_turns: int = 0
            total_cost_usd: float = 0.0
            is_error: bool = False

        class _CLINotFoundError(Exception): ...

        class _ProcessError(Exception): ...

        class _ResultError(Exception): ...

        # Type aliases for when SDK is not available (stubs differ from real SDK types)
        AssistantMessage = _AssistantMessage
        TextBlock = _TextBlock
        ToolUseBlock = _ToolUseBlock
        ToolResultBlock = _ToolResultBlock
        SystemMessage = _SystemMessage
        HookEventMessage = _HookEventMessage
        ResultMessage = _ResultMessage
        CLINotFoundError = _CLINotFoundError
        ProcessError = _ProcessError
        ResultError = _ResultError

logger = get_logger(__name__)


class ClaudeSDKError(RuntimeError):
    """Raised when the Claude Code SDK invocation fails."""

    def __init__(self, message: str = "Claude SDK error") -> None:
        """Initialize the error.

        Args:
            message: Error message.
        """
        super().__init__(message)


@dataclass(slots=True)
class ClaudeSDKOptions:
    """Options for running the Claude Code SDK."""

    model: str | None = None
    anthropic_base_url: str | None = None
    api_key_helper: str | None = None
    allowed_tools: list[str] | None = None
    permission_mode: Literal[
        "default", "acceptEdits", "plan", "bypassPermissions", "dontAsk", "auto"
    ] = "acceptEdits"
    system_prompt: str | None = None
    max_turns: int | None = None
    mcp_servers: dict[str, Any] | None = None
    hooks: list[Any] | None = None  # claude_agent_sdk HookMatcher dicts
    cwd: str | None = None


_MSG_CLAUDE_SDK_NOT_FOUND: str = "claude-agent-sdk not installed. Run: pip install claude-agent-sdk"
_MSG_CLAUDE_CLI_NOT_FOUND: str = "Claude Code CLI not found on PATH"
_ROLE_LABELS: dict[str, str] = {"system": "system", "human": "user"}
_ENV_ANTHROPIC_BASE_URL: str = "ANTHROPIC_BASE_URL"
_ENV_ANTHROPIC_MODEL: str = "ANTHROPIC_MODEL"
_MOCK_PROPOSER_MARKER: str = "Return ONLY valid JSON"
_MOCK_PROPOSALS_JSON: str = json.dumps(
    {
        "proposals": [
            {
                "title": "Conservative Implementation",
                "description": "Apply the requested change with the minimal, proven approach.",
                "pros": ["Low risk", "Follows existing patterns"],
                "cons": ["May not optimize for scale"],
                "risks": ["Technical debt if requirements evolve"],
                "implementation_plan": ["Add unit test", "Implement change", "Run quality gates"],
                "estimated_effort": "small",
                "required_skills": ["python", "fastapi"],
                "affected_files": ["src/orchestra/router/endpoints.py"],
                "confidence": 0.75,
            }
        ]
    }
)
_MOCK_AGENT_TEXT: str = """Analysis:
The change is feasible and low risk; it fits existing module boundaries.

Recommendations:
- Implement the change in the shared module and update all callers.
- Add a focused unit test covering the new behavior.
- Run mypy and ruff before committing.

Risks:
- Callers not updated could regress; grep every caller first."""


def _canned_mock_response(prompt: str) -> str:
    """Return canned LLM text for the mock tier.

    Args:
        prompt: The serialized prompt sent to the model.

    Returns:
        JSON proposals for the proposer, section text for agents.
    """
    if _MOCK_PROPOSER_MARKER in prompt:
        return _MOCK_PROPOSALS_JSON
    return _MOCK_AGENT_TEXT


def messages_to_prompt(messages: list[BaseMessage]) -> str:
    """Serialize LangChain messages into one headless prompt.

    Args:
        messages: Ordered conversation messages (system + human/ai).

    Returns:
        Prompt text with each message labeled by role.
    """
    parts: list[str] = []
    for msg in messages:
        text = msg.content if isinstance(msg.content, str) else str(msg.content)
        parts.append(f"[{_ROLE_LABELS.get(msg.type, 'assistant')}]\n{text}")
    return "\n\n".join(parts)


async def _process_sdk_message(
    message: object,
) -> AsyncIterator[dict[str, Any]]:
    """Process a single SDK message and yield structured output."""
    if isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, TextBlock):
                if block.text.strip():
                    yield {"type": "text", "content": block.text}
            elif isinstance(block, ToolUseBlock):
                yield {
                    "type": "tool_use",
                    "name": block.name,
                    "input": block.input,
                    "id": block.id,
                }
            elif isinstance(block, ToolResultBlock):
                yield {
                    "type": "tool_result",
                    "name": getattr(block, "name", ""),
                    "output": block.content,
                    "id": block.tool_use_id,
                    "is_error": block.is_error,
                }
    elif isinstance(message, HookEventMessage):
        # Hook event from CLI (PreToolUse, PostToolUse, Stop, etc.)
        yield {
            "type": "hook_event",
            "hook_event_name": message.hook_event_name,
            "subtype": message.subtype,
            "data": message.data,
            "session_id": message.session_id,
            "uuid": message.uuid,
        }
    elif isinstance(message, SystemMessage):
        # System messages have subtype and data, not content
        yield {
            "type": "system",
            "subtype": message.subtype,
            "data": message.data,
        }
    elif isinstance(message, ResultMessage):
        yield {
            "type": "result",
            "success": message.subtype == "success",
            "duration_ms": message.duration_ms,
            "num_turns": message.num_turns,
            "cost_usd": message.total_cost_usd,
            "is_error": message.is_error,
            "subtype": message.subtype,
        }


async def run_claude_sdk(
    prompt: str,
    *,
    options: ClaudeSDKOptions | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run the Claude Code SDK and yield streaming response messages.

    Args:
        prompt: Full prompt text to send to the CLI.
        options: Optional ClaudeSDKOptions for configuration.

    Yields:
        Dictionary with message type and content:
        - {"type": "thinking", "content": str} - Agent thinking
        - {"type": "tool_use", "name": str, "input": dict} - Tool invocation
        - {"type": "tool_result", "name": str, "output": str} - Tool result
        - {"type": "text", "content": str} - Final text output
        - {"type": "result", "success": bool, "duration_ms": int, "num_turns": int} - Final result

    Raises:
        ClaudeSDKError: If the SDK is not available or CLI fails.
    """
    # Mock tier: when enabled, serve canned responses instead of spawning the
    # CLI, so the whole graph/proposer/hook runs instantly with no API key.
    # This must run before SDK_AVAILABLE check so mock works without SDK installed.
    if get_settings().LLM_MOCK:
        yield {"type": "text", "content": _canned_mock_response(prompt)}
        yield {
            "type": "result",
            "success": True,
            "duration_ms": 0,
            "num_turns": 1,
            "cost_usd": 0.0,
            "is_error": False,
            "subtype": "success",
        }
        return

    if not SDK_AVAILABLE:
        raise ClaudeSDKError(_MSG_CLAUDE_SDK_NOT_FOUND)

    opts = options or ClaudeSDKOptions()

    # Prepare environment with optional Anthropic config
    env = os.environ.copy()
    if opts.anthropic_base_url:
        env[_ENV_ANTHROPIC_BASE_URL] = opts.anthropic_base_url
    if opts.model:
        env[_ENV_ANTHROPIC_MODEL] = opts.model

    # Auth via the apiKeyHelper settings hook: the CLI runs this shell command
    # to obtain the API key, so the key itself never lives in process env.
    settings_json: str | None = None
    if opts.api_key_helper:
        settings_json = json.dumps({"apiKeyHelper": opts.api_key_helper})

    # Build options
    default_tools = ["Read", "Write", "Edit", "Bash", "Glob", "Grep", "Task"]
    claude_options = ClaudeAgentOptions(
        allowed_tools=opts.allowed_tools or default_tools,
        permission_mode=opts.permission_mode,
        max_turns=opts.max_turns,
        system_prompt=opts.system_prompt,
        env=env,
        settings=settings_json,
        mcp_servers=opts.mcp_servers or {},
        cwd=opts.cwd,
    )
    if opts.hooks and SDK_AVAILABLE:
        # HookMatcher lives in the SDK (optional dep); import lazily beside its use.
        import claude_agent_sdk  # noqa: PLC0415

        claude_options.hooks = {
            "PreToolUse": [
                claude_agent_sdk.HookMatcher(
                    matcher=spec.get("matcher"), hooks=list(spec.get("hooks", []))
                )
                for spec in opts.hooks
            ]
        }

    logger.debug(
        "Claude SDK start",
        prompt_len=len(prompt),
        model=opts.model,
        allowed_tools=opts.allowed_tools,
    )

    try:
        async for message in query(prompt=prompt, options=claude_options):
            async for msg in _process_sdk_message(message):
                yield msg
    except CLINotFoundError as exc:
        logger.exception("Claude CLI not found", error=str(exc))
        raise ClaudeSDKError(f"Claude CLI not found: {exc}") from exc  # noqa: TRY003
    except ProcessError as exc:
        logger.exception("Claude process error", exit_code=exc.exit_code, error=str(exc))
        raise ClaudeSDKError(f"Claude process error (exit {exc.exit_code}): {exc}") from exc  # noqa: TRY003
    except ResultError as exc:
        logger.exception(
            "Claude result error",
            subtype=exc.subtype,
            terminal_reason=exc.terminal_reason,
        )
        raise ClaudeSDKError(f"Claude result error ({exc.subtype}): {exc}") from exc  # noqa: TRY003
    except Exception as exc:
        logger.exception("Claude SDK unexpected error", error=str(exc))
        raise ClaudeSDKError(f"Claude SDK error: {exc}") from exc  # noqa: TRY003


async def run_claude_cli(
    prompt: str,
    model: str | None = None,
    anthropic_base_url: str | None = None,
    api_key_helper: str | None = None,
) -> str:
    """Backward-compatible wrapper that runs SDK and returns final text.

    Args:
        prompt: Full prompt text to send to the CLI.
        model: Optional Claude model override.
        anthropic_base_url: Optional custom Anthropic API base URL.
        api_key_helper: Optional shell command the CLI runs to fetch the API key.

    Returns:
        Final response text from the CLI.

    Raises:
        ClaudeSDKError: If the SDK call fails.
    """
    # Collect all text output from the stream
    text_parts: list[str] = []
    try:
        async for message in run_claude_sdk(
            prompt=prompt,
            options=ClaudeSDKOptions(
                model=model,
                anthropic_base_url=anthropic_base_url,
                api_key_helper=api_key_helper,
            ),
        ):
            if message["type"] == "text":
                text_parts.append(message["content"])
    except Exception as exc:
        raise ClaudeSDKError(f"Claude CLI failed: {exc}") from exc  # noqa: TRY003

    return "\n".join(text_parts) if text_parts else ""
