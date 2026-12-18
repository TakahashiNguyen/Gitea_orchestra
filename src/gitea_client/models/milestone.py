"""Gitea Milestone Model.

Pydantic model for Gitea milestone data.
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003

from pydantic import BaseModel


class GiteaMilestone(BaseModel):
    """Gitea milestone model.

    Attributes:
        id: Unique milestone ID.
        title: Milestone title.
        description: Milestone description (optional).
        state: Milestone state (open, closed).
        due_date: Due date (optional).
        closed_at: Close timestamp (optional).
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
    """

    id: int
    title: str
    description: str | None = None
    state: str
    due_date: datetime | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
