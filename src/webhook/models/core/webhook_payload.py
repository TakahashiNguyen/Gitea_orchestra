"""Base Webhook Payload Model."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.webhook.models.core.commit import (  # noqa: TC001  # required at runtime by Pydantic v2
    Commit,
)
from src.webhook.models.core.repository import (  # noqa: TC001  # required at runtime by Pydantic v2
    Repository,
)
from src.webhook.models.core.user import User  # noqa: TC001  # required at runtime by Pydantic v2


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
