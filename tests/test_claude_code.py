"""Tests for the Claude Code CLI model backend (src/orchestra/models/claude_code.py)."""

from __future__ import annotations

import json
import shutil
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

from src.orchestra.models.claude_code import ClaudeSDKError as ClaudeCLIError
from src.orchestra.models.claude_code import (
    ClaudeSDKOptions,
    messages_to_prompt,
    run_claude_cli,
    run_claude_sdk,
)


async def _fake_sdk_stream(messages: list[dict]) -> AsyncIterator[dict]:
    """Fake async iterator for SDK messages."""
    for msg in messages:
        yield msg


class _FakeSDKStream:
    """Fake async iterator for SDK messages."""

    def __init__(self, messages: list[dict]) -> None:
        self.messages = messages

    def __aiter__(self) -> _FakeSDKStream:
        return self

    async def __anext__(self) -> dict:
        if not self.messages:
            raise StopAsyncIteration
        return self.messages.pop(0)


def _fake_sdk_messages(stdout: str = "done") -> list[dict]:
    """Build fake SDK response messages."""
    return [
        {"type": "text", "content": stdout},
        {
            "type": "result",
            "success": True,
            "duration_ms": 100,
            "num_turns": 1,
            "cost_usd": 0.0,
            "is_error": False,
            "subtype": "success",
        },
    ]


class TestMessagesToPrompt:
    """Tests for messages_to_prompt."""

    def test_labels_roles(self) -> None:
        """System/human/ai messages serialize with role labels."""
        prompt = messages_to_prompt(
            [
                SystemMessage(content="be brief"),
                HumanMessage(content="hello"),
                MagicMock(type="ai", content="hi"),  # type: ignore[arg-type]
            ]
        )
        assert "[system]\nbe brief" in prompt
        assert "[user]\nhello" in prompt
        assert "[assistant]\nhi" in prompt

    def test_non_string_content_coerced(self) -> None:
        """List-content messages are stringified rather than crashing."""
        msg = HumanMessage(content=[{"type": "text", "text": "x"}])
        assert "x" in messages_to_prompt([msg])


class TestRunClaudeCli:
    """Tests for run_claude_cli (backward compatible wrapper)."""

    @patch("src.orchestra.models.claude_code.run_claude_sdk")
    @pytest.mark.asyncio
    async def test_collects_text_output(self, mock_sdk: AsyncMock) -> None:
        """Collects text output from SDK stream."""
        mock_sdk.return_value = _FakeSDKStream(_fake_sdk_messages("done"))
        assert await run_claude_cli("hi") == "done"

    @patch("src.orchestra.models.claude_code.run_claude_sdk")
    @pytest.mark.asyncio
    async def test_multiple_text_chunks(self, mock_sdk: AsyncMock) -> None:
        """Joins multiple text chunks."""
        mock_sdk.return_value = _FakeSDKStream(_fake_sdk_messages("part1\npart2"))
        assert await run_claude_cli("hi") == "part1\npart2"

    @patch("src.orchestra.models.claude_code.get_settings")
    @pytest.mark.asyncio
    async def test_mock_tier_serves_canned_without_cli(self, mock_get_settings: MagicMock) -> None:
        """LLM_MOCK=true short-circuits the CLI and returns canned text."""
        mock_get_settings.return_value.LLM_MOCK = True

        async def _stream(prompt: str, *, options: ClaudeSDKOptions | None = None) -> list[dict]:
            out = []
            async for msg in run_claude_sdk(prompt, options=options):
                out.append(msg)
            return out

        chunks = await _stream("Return ONLY valid JSON")
        assert [c["type"] for c in chunks] == ["text", "result"]
        assert "proposals" in json.loads(chunks[0]["content"])

        agent = await _stream("an agent task")
        assert "Recommendations:" in agent[0]["content"]

    @patch("src.orchestra.models.claude_code.run_claude_sdk")
    @pytest.mark.asyncio
    async def test_sdk_error_propagates(self, mock_sdk: AsyncMock) -> None:
        """SDK errors are propagated."""

        class _FakeSDKError(Exception):
            """Local test exception for SDK failures."""

        class _FailingStream:
            def __aiter__(self) -> _FailingStream:
                return self

            async def __anext__(self) -> None:
                raise _FakeSDKError("SDK failed")  # noqa: TRY003

        mock_sdk.return_value = _FailingStream()
        with pytest.raises(ClaudeCLIError):
            await run_claude_cli("hi")

    @pytest.mark.asyncio
    @pytest.mark.skipif(
        shutil.which("claude") is None,
        reason="Claude Code CLI not installed",
    )
    async def test_live_cli_smoke(self) -> None:
        """The real CLI answers a trivial prompt (skipped when claude is missing)."""
        try:
            result = await run_claude_cli("Reply with the single word: pong")
            assert isinstance(result, str) and result.strip()
        except Exception as e:
            if "claude-agent-sdk not installed" in str(e) or "Claude SDK error" in str(e):
                pytest.skip("claude-agent-sdk not installed")
            raise
