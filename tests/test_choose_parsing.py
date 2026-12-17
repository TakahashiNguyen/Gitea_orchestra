"""Tests for webhook processor choose parsing."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.orchestra.state.orchestra_state import OrchestraState
from src.orchestra.webhook_processor import process_webhook_event
from src.webhook.models import ActionType, Comment, Issue, IssueCommentPayload, Repository, User


@pytest.mark.asyncio
async def test_choose_index_parsing():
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

    # The fix branch's webhook_processor doesn't use _find_state_from_comments
    # The handler handles the selection directly via _handle_selection_command
    # This test verifies the choose command parsing in the handler
    from src.webhook.handler import _parse_selection_command

    selection = _parse_selection_command("/choose 1")
    assert selection is not None
    assert selection["action"] == "choose"
    assert selection["index"] == 0  # 1-based "1" -> 0-based index 0
    assert selection["dry_run"] is False

    # Also test with dry-run option
    selection_dry = _parse_selection_command("/choose 2 dry-run")
    assert selection_dry is not None
    assert selection_dry["action"] == "choose"
    assert selection_dry["index"] == 1  # 1-based "2" -> 0-based index 1
    assert selection_dry["dry_run"] is True

    # Test with execute option
    selection_exec = _parse_selection_command("/choose 3 execute")
    assert selection_exec is not None
    assert selection_exec["action"] == "choose"
    assert selection_exec["index"] == 2  # 1-based "3" -> 0-based index 2
    assert selection_exec["dry_run"] is False
