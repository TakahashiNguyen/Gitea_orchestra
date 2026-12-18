"""Tests for webhook processor choose parsing."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.state.serialization import MinimalOrchestraState
from src.orchestra.webhook_processor import _handle_resume_command
from src.webhook.models.core.comment import Comment
from src.webhook.models.core.issue import Issue
from src.webhook.models.core.repository import Repository
from src.webhook.models.core.user import User
from src.webhook.models.enums.action_type import ActionType
from src.webhook.models.payloads.issue_comment_payload import IssueCommentPayload


def _payload(body: str) -> IssueCommentPayload:
    """Build an issue-comment payload with the given comment body."""
    return IssueCommentPayload(
        action=ActionType.CREATED,
        issue=Issue(
            id=1,
            number=1,
            title="test",
            state="open",
            html_url="",
            user=User(id=1, login="owner"),
            created_at=datetime.now(),
            updated_at=datetime.now(),
            repository=Repository(
                id=1, name="test", owner=User(id=1, login="owner"), full_name="owner/test"
            ),
        ),
        comment=Comment(
            id=1,
            body=body,
            user=User(id=1, login="owner"),
            created_at=datetime.now(),
            updated_at=datetime.now(),
        ),
        repository=Repository(
            id=1, name="test", owner=User(id=1, login="owner"), full_name="owner/test"
        ),
        sender=User(id=1, login="owner"),
    )


@pytest.mark.asyncio
async def test_choose_index_parsing() -> None:
    """Test that /choose 1 parses to index 0 and dry_run=False, then runs the graph."""
    mock_graph = AsyncMock()
    mock_graph.ainvoke.return_value = {"status": "executing"}
    mock_supervisor = MagicMock()
    mock_supervisor._graph = mock_graph

    saved = MinimalOrchestraState(
        delivery_id="owner/test/issue/1",
        event_type="issue_comment",
        trigger_command="/orchestra implement timer",
        status="waiting_human",
        proposals=[
            {"index": 0, "title": "T0", "description": "D0"},
            {"index": 1, "title": "T1", "description": "D1"},
        ],
    )

    with patch(
        "src.orchestra.webhook_processor._find_state_from_comments",
        return_value=saved,
    ):
        await _handle_resume_command(
            mock_supervisor, "issue_comment", _payload("/choose 1"), "/choose 1", "d1"
        )

    mock_graph.ainvoke.assert_awaited_once()
    restored = mock_graph.ainvoke.call_args.args[0]
    assert restored.human_selection == {"action": "choose", "index": 0, "dry_run": False}


@pytest.mark.asyncio
async def test_choose_dry_run_parsing() -> None:
    """Test that /choose 2 dry-run parses to index 1 with dry_run=True."""
    mock_graph = AsyncMock()
    mock_graph.ainvoke.return_value = {"status": "executing"}
    mock_supervisor = MagicMock()
    mock_supervisor._graph = mock_graph

    saved = MinimalOrchestraState(
        delivery_id="owner/test/issue/1",
        event_type="issue_comment",
        trigger_command="/orchestra implement timer",
        status="waiting_human",
        proposals=[
            {"index": 0, "title": "T0", "description": "D0"},
            {"index": 1, "title": "T1", "description": "D1"},
        ],
    )

    with patch(
        "src.orchestra.webhook_processor._find_state_from_comments",
        return_value=saved,
    ):
        await _handle_resume_command(
            mock_supervisor,
            "issue_comment",
            _payload("/choose 2 dry-run"),
            "/choose 2 dry-run",
            "d2",
        )

    restored = mock_graph.ainvoke.call_args.args[0]
    assert restored.human_selection == {"action": "choose", "index": 1, "dry_run": True}
