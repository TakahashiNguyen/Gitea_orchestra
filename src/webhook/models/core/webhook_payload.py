"""Base Webhook Payload Model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from src.webhook.models.core.commit import Commit
    from src.webhook.models.core.repository import Repository
    from src.webhook.models.core.user import User


class WebhookPayload(BaseModel):
    """Base webhook payload.

    Attributes:
        ref: Git ref (optional).
        before: Previous commit SHA (optional).
        after: New commit SHA (optional).
        commits: List of commits.
        compare_url: Compare URL (optional).
        repository: Repository information.
        sender: Event sender.
        organization: Organization (optional).
    """

    ref: str | None = None
    before: str | None = None
    after: str | None = None
    commits: list[Commit] = Field(default_factory=list)
    compare_url: str | None = None
    repository: Repository
    sender: User
    organization: User | None = None
