"""Tests for webhook processor choose parsing."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.webhook_processor import process_webhook_event
from src.webhook.models import ActionType, Comment, Issue, IssueCommentPayload, Repository, User


@pytest.mark.asyncio
@patch("src.orchestra.webhook_processor._find_state_from_comments")
async def test_choose_index_parsing(mock_find_state):
    """Test that /choose 1 parses to index 0 and dry_run=False."""
    # Use real OrchestraState for state, mock the serialization
    payload = IssueCommentPayload(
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
            body="/choose 1",
            user=User(id=1, login="owner"),
            created_at=datetime.now(),
            updated_at=datetime.now(),
        ),
        repository=Repository(
            id=1, name="test", owner=User(id=1, login="owner"), full_name="owner/test"
        ),
        sender=User(id=1, login="owner"),
    )

    mock_state_obj = OrchestraState(delivery_id="test", event_type="test", payload=payload)
    mock_state_proxy = MagicMock()
    mock_state_proxy.to_orchestra_state.return_value = mock_state_obj
    mock_find_state.return_value = mock_state_proxy

    with patch("src.orchestra.webhook_processor.get_supervisor") as mock_get_sup:
        sup = mock_get_sup.return_value
        sup._graph.ainvoke = AsyncMock(return_value={"status": "completed"})

        await process_webhook_event("issue_comment", payload, "/choose 1", "delivery-123")

        # Verify human selection set index = 0 (1-based "1" -> 0-based index 0)
        assert mock_state_obj.human_selection == {
            "action": "execute",
            "index": 0,
            "dry_run": False,
        }
