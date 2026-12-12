"""Trigger Type Enum.

Types of trigger commands that can initiate the orchestra workflow.
"""

from __future__ import annotations

from enum import StrEnum


class TriggerType(StrEnum):
    """Types of trigger commands.

    - MENTION: Triggered by @mention in issue/PR comments
    - SLASH_COMMAND: Triggered by slash command (e.g., /orchestra)
    - LABEL: Triggered by label addition/removal
    - WEBHOOK_EVENT: Triggered by raw webhook event
    """

    MENTION = "mention"
    SLASH_COMMAND = "slash_command"
    LABEL = "label"
    WEBHOOK_EVENT = "webhook_event"
